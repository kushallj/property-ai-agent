"""Who owes money, who to remind today, and which bank credits pay which invoice.

It never moves money and never sends anything. The owner sends each reminder from their own WhatsApp and confirms each
payment. Reminders stop for disputes, promises and opt-outs. Amounts are kept in paise.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import date, datetime, timedelta
from typing import Optional
from urllib.parse import quote

from src import campaigns, compliance
from src.tenancy import Tenant
from src.util import db
from src.util.india import indian_grouping, now_ist

GAP_DAYS = 3  # at most one contact per customer in this many days
CALL_AFTER = 30  # days late when a call works better than another message
MOST = 100_000_000_00  # ₹10 crore: larger is more likely a typing mistake
STAGES = ((-3, "Coming up"), (0, "Due today"), (3, "First reminder"), (7, "Second reminder"), (15, "Firm reminder"))
_THREAT = re.compile(
    r"\b(neighbou?rs?|relatives?|your (family|employer|boss|wife|husband|parents)|shame|defaulter|blacklist\w*|police|arrest\w*|jail|goons?|"
    r"expose|viral|seize|last warning|cheat(er)?|thie(f|ves)|fraud(ster)?|liar|court|legal (action|notice)|cibil|padosi)\b|"
    r"\b(send|come|coming)\b.{0,25}\b(people|men|boys|your (house|home|office))|ghar aa|पुलिस|पड़ोसी|जेल|घर आ", re.I)
_WHERE_TO_PAY = (re.compile(r"(?:https?://|www\.)\S+", re.I), re.compile(r"\b[\w.-]{2,}@[a-z]{2,}[a-z0-9]*\b(?!\.)", re.I),
                 re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", re.I), re.compile(r"(?<![\dA-Za-z-])\d(?:[ -]?\d){8,17}(?![\d-])"))
_RUPEES = re.compile(r"(?:₹|\brs\.?|\binr)\s*([\d,]+(?:\.\d{1,2})?)", re.I)


def rupees(paise: int) -> str:
    whole, part = divmod(abs(paise), 100)
    return "₹" + indian_grouping(whole) + (f".{part:02d}" if part else "")


def nice(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


# ---------- reading files ----------
_INVOICE = {"number": "invoice number|invoice no|invoice no.|invoice|bill no|bill no.|bill number|voucher no|voucher no.|number",
            "customer": "customer|customer name|party|party name|name|client|client name|particulars",
            "phone": "phone|mobile|mobile number|mobile no|phone number|whatsapp", "issued": "date|invoice date|bill date|issued",
            "due": "due|due date|due on", "amount": "amount|total|invoice amount|bill amount|gross total|invoice value",
            "paid": "paid|amount paid|received|paid amount"}
_BANK = {"day": "date|txn date|transaction date|value date|tran date|posting date",
         "text": "narration|description|particulars|transaction remarks|remarks|details|transaction details",
         "credit": "credit|deposit|deposits|deposit amt.|deposit amt|credit amount|cr|deposit amount|amount credited"}


def money(value: str) -> int:
    text = re.sub(r"(?i)₹|\brs\.?|\binr\b|,|\s", "", value or "")
    if text in ("", "-"):
        return 0
    if not re.fullmatch(r"\d{1,12}(\.\d{1,2})?", text):
        raise ValueError(f"“{str(value).strip()[:20]}” isn't an amount")
    whole, _, part = text.partition(".")
    return int(whole) * 100 + int((part + "00")[:2])


def day_of(value: str) -> date:
    """Day first, as in India. A date that can't be read is an error, never a guess."""
    text = re.sub(r"\s+\d{1,2}:\d{2}.*$", "", (value or "").strip())
    for form in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y", "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(text, form).date()
        except ValueError:
            continue
    raise ValueError(f"“{text[:20]}” isn't a date like 24/12/2026")


def _table(text: str, names: dict, needed: set) -> list[tuple[int, dict]]:
    """(row number, values). The header may sit under a few lines of bank or company details."""
    text = text.lstrip("\ufeff")
    mark = max(",;\t|", key=lambda x: text[:3000].count(x))
    rows = list(csv.reader(io.StringIO(text), delimiter=mark))
    known = {alias: key for key, aliases in names.items() for alias in aliases.split("|")}
    for i, row in enumerate(rows[:40]):
        found: dict[str, int] = {}
        for at, cell in enumerate(row):
            key = known.get(" ".join(cell.split()).casefold())
            if key:
                found.setdefault(key, at)
        if needed <= set(found):
            return [(n, {k: r[at].strip() if at < len(r) else "" for k, at in found.items()})
                    for n, r in enumerate(rows[i + 1:], i + 2) if any(x.strip() for x in r)]
    raise ValueError("Columns not recognised. Needed: " + ", ".join(sorted(needed)) + ". Save the sheet as CSV first.")


# ---------- the ledger ----------
def add_invoice(tenant_id: str, number: str, customer: str, phone: str, issued: date, due: date, amount: int, conn=None) -> bool:
    """False when this customer's invoice number is already there."""
    number, customer = number.strip()[:40], " ".join(customer.split())[:120]
    if not number or not customer:
        raise ValueError("Enter the invoice number and the customer's name")
    if not 0 < amount <= MOST:
        raise ValueError("Enter an amount between ₹1 and ₹10 crore")
    if due < issued:
        raise ValueError("The due date is before the invoice date")
    mobile = ""
    if phone.strip():
        mobile = campaigns.normalize_phone(phone)
        if not mobile:
            raise ValueError(f"“{phone.strip()[:20]}” isn't a valid mobile number")
    args = (tenant_id, number, customer, mobile, issued.isoformat(), due.isoformat(), amount)
    sql = "INSERT OR IGNORE INTO invoices (tenant_id, number, customer, phone, issued, due, amount) VALUES (?,?,?,?,?,?,?)"
    if conn is not None:
        return conn.execute(sql, args).rowcount == 1
    with db.connect() as own:
        return own.execute(sql, args).rowcount == 1


def import_invoices(tenant_id: str, text: str, today: Optional[date] = None) -> dict:
    """All good rows are added; each bad row is reported with its number."""
    today = today or now_ist().date()
    added, already, problems = 0, 0, []
    with db.connect() as conn:
        for n, r in _table(text, _INVOICE, {"number", "customer", "due", "amount"}):
            try:
                due = day_of(r["due"])
                issued = day_of(r["issued"]) if r.get("issued") else min(due, today)
                amount, paid = money(r["amount"]), money(r.get("paid", ""))
                if paid > amount:
                    raise ValueError("more was paid than the invoice amount")
                if not add_invoice(tenant_id, r["number"], r["customer"], r.get("phone", ""), issued, due, amount, conn):
                    already += 1
                    continue
                added += 1
                if paid:
                    iid = conn.execute("SELECT id FROM invoices WHERE tenant_id = ? AND number = ? AND customer = ?",
                                       (tenant_id, r["number"].strip()[:40], " ".join(r["customer"].split())[:120])).fetchone()[0]
                    _record(conn, tenant_id, iid, paid, today, "from the file")
            except ValueError as exc:
                problems.append(f"Row {n}: {exc}")
    return {"added": added, "already_there": already, "problems": problems[:20], "problem_count": len(problems)}


def _load(conn, tenant_id: str) -> list[dict]:
    paid: dict[int, list] = {}
    for p in conn.execute("SELECT * FROM invoice_payments WHERE tenant_id = ? AND undone = 0", (tenant_id,)):
        paid.setdefault(p["invoice"], []).append((date.fromisoformat(p["day"]), p["amount"]))
    out = []
    for r in conn.execute("SELECT * FROM invoices WHERE tenant_id = ? AND state != 'cancelled' ORDER BY due, id", (tenant_id,)):
        x = dict(r, issued=date.fromisoformat(r["issued"]), due=date.fromisoformat(r["due"]), paid=paid.get(r["id"], []),
                 promised=date.fromisoformat(r["promised"]) if r["promised"] else None)
        x["left"] = x["amount"] - sum(a for _, a in x["paid"])
        x["key"] = x["phone"] or "name:" + x["customer"].casefold()
        out.append(x)
    return out


def _record(conn, tenant_id: str, invoice: int, amount: int, day: date, reference: str) -> int:
    row = conn.execute("SELECT amount, state FROM invoices WHERE id = ? AND tenant_id = ?", (invoice, tenant_id)).fetchone()
    if not row or row["state"] == "cancelled":
        raise ValueError("That invoice doesn't exist or was cancelled")
    left = row["amount"] - conn.execute("SELECT coalesce(sum(amount),0) FROM invoice_payments WHERE invoice = ? AND undone = 0", (invoice,)).fetchone()[0]
    if not 0 < amount <= left:
        raise ValueError(f"Only {rupees(left)} is still owed on this invoice")
    return conn.execute("INSERT INTO invoice_payments (tenant_id, invoice, amount, day, reference) VALUES (?,?,?,?,?)",
                        (tenant_id, invoice, amount, day.isoformat(), reference[:80])).lastrowid


def record_payment(tenant_id: str, invoice: int, amount: int, day: date, reference: str = "") -> int:
    if day > now_ist().date():
        raise ValueError("The payment date is in the future")
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        return _record(conn, tenant_id, invoice, amount, day, reference)


def undo_payment(tenant_id: str, payment: int) -> None:
    with db.connect() as conn:
        if not conn.execute("UPDATE invoice_payments SET undone = 1 WHERE id = ? AND tenant_id = ? AND undone = 0", (payment, tenant_id)).rowcount:
            raise ValueError("That payment was already undone")


def change(tenant_id: str, invoice: int, action: str, day: Optional[date] = None) -> None:
    state = {"dispute": "disputed", "hold": "hold", "reopen": "open", "cancel": "cancelled", "promise": "open"}.get(action)
    if not state:
        raise ValueError("Choose dispute, hold, reopen, promise or cancel")
    if action == "promise" and (not day or day < now_ist().date()):
        raise ValueError("Enter the date they promised to pay, today or later")
    with db.connect() as conn:
        if not conn.execute("UPDATE invoices SET state = ?, promised = ? WHERE id = ? AND tenant_id = ? AND state != 'cancelled'",
                            (state, day.isoformat() if action == "promise" else None, invoice, tenant_id)).rowcount:
            raise ValueError("That invoice doesn't exist or was cancelled")


# ---------- who to remind ----------
def _ref(tenant_id: str, key: str) -> str:
    return hashlib.sha256(f"{tenant_id}|{key}".encode()).hexdigest()[:24]  # the contact log keeps no phone number


def _stage(late: int) -> str:
    return "Call them" if late >= CALL_AFTER else [label for start, label in STAGES if late >= start][-1]


def customers(tenant_id: str, today: Optional[date] = None) -> list[dict]:
    """One entry per customer who owes money: what to do next, and why."""
    today = today or now_ist().date()
    with db.connect() as conn:
        invoices = _load(conn, tenant_id)
        contacts = {r["customer"]: (date.fromisoformat(r["day"]), r["stage"]) for r in conn.execute(
            "SELECT * FROM payment_contacts WHERE tenant_id = ? ORDER BY id", (tenant_id,))}
        stopped = {r["phone"] for r in conn.execute("SELECT phone FROM tenant_opt_outs WHERE tenant_id = ?", (tenant_id,))}
    groups: dict[str, list[dict]] = {}
    for x in invoices:
        if x["left"] > 0:
            groups.setdefault(x["key"], []).append(x)
    out = []
    for key, mine in groups.items():
        chase = [x for x in mine if x["state"] == "open" and not (x["promised"] and x["promised"] >= today)]
        promises = [x["promised"] for x in mine if x["promised"] and x["state"] == "open"]
        due = [x for x in chase if x["due"] <= today + timedelta(days=3)]
        last = contacts.get(_ref(tenant_id, key))
        broken = [p for p in promises if p < today]
        stage, act = "", False
        if not due:
            coming = [p for p in promises if p >= today]
            why = f"Promised for {nice(min(coming))}" if coming else "Disputed or on hold" if not chase else "Nothing due yet"
        else:
            late = max((today - x["due"]).days for x in due)
            stage = "Call them" if broken else _stage(late)
            if not last and stage in ("Second reminder", "Firm reminder"):
                stage = "First reminder"  # never claim we wrote before when we didn't
            since = (today - last[0]).days if last else None
            if since is not None and since < GAP_DAYS:
                why = "Contacted today" if not since else f"Contacted {since} day{'s' if since > 1 else ''} ago"
            elif last and last[1] == stage and stage != "Call them" and since < 7:
                why = f"Already had the {stage.lower()}"
            else:
                act = True
                why = (f"Promised to pay by {nice(max(broken))}, and it hasn't arrived" if broken else
                       f"Due in {-late} day{'s' if late < -1 else ''}" if late < 0 else "Due today" if not late else
                       f"{late} day{'s' if late > 1 else ''} late")
        phone = mine[0]["phone"]
        out.append({"id": mine[0]["id"], "key": key, "customer": mine[0]["customer"], "phone": phone, "owed": sum(x["left"] for x in mine),
                    "overdue": sum(x["left"] for x in mine if x["due"] < today), "stage": stage, "why": why, "act": act,
                    "blocked": "They asked you to stop messaging them. Call instead." if phone in stopped else "" if phone else "No phone number saved.",
                    "due": due, "invoices": mine})
    out.sort(key=lambda c: (not c["act"], -c["overdue"], -c["owed"]))
    return out


def _find(tenant_id: str, invoice: int, today: date) -> dict:
    found = next((c for c in customers(tenant_id, today) if any(x["id"] == invoice for x in c["invoices"])), None)
    if not found:
        raise ValueError("Nothing is owed on this any more")
    return found


def settings(tenant_id: str) -> str:
    with db.connect() as conn:
        row = conn.execute("SELECT how_to_pay FROM payment_settings WHERE tenant_id = ?", (tenant_id,)).fetchone()
    return row["how_to_pay"] if row else ""


def save_settings(tenant_id: str, how_to_pay: str) -> None:
    with db.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO payment_settings VALUES (?,?)", (tenant_id, how_to_pay.strip()[:400]))


def draft(c: dict, firm: str, how_to_pay: str) -> str:
    """One polite message for everything that is due. The amounts come from the ledger."""
    due = c["due"]
    one, total = len(due) == 1, sum(x["left"] for x in due)
    what = f"invoice {due[0]['number']} for {rupees(total)}" if one else f"these invoices, {rupees(total)} in total"
    when = f", due on {nice(due[0]['due'])}," if one else ""
    opening = {"Coming up": f"a small reminder that {what}{when} is coming up",
               "Due today": f"a reminder that payment for {what} is due today",
               "First reminder": f"we haven't received payment for {what}{when} yet",
               "Second reminder": f"we wrote earlier about {what}{when} and it is still open"}.get(
        c["stage"], f"payment for {what}{when} is still open after our reminders")
    listing = "." if one else ":\n" + "\n".join(f"{x['number']}: {rupees(x['left'])}, due {nice(x['due'])}" for x in due)
    close = ("If you have already paid, thank you, and please ignore this." if c["stage"] in ("Coming up", "Due today") else
             "Could you tell us when we can expect it? If you have already paid, please share the reference." if c["stage"] == "First reminder" else
             "Please tell us the date you plan to pay. If something is wrong with the invoice, reply here and we will work it out with you.")
    ways = f"\n\nHow to pay: {how_to_pay}" if how_to_pay else ""
    return f"Hello {c['customer']}, {opening}{listing}\n\n{close}{ways}\n\nThank you.\n{firm}"


def problem(text: str, c: dict, how_to_pay: str) -> str:
    """Why this reminder can't be used, or an empty string."""
    hit = _THREAT.search(text)
    if hit:
        return f"Remove “{hit.group(0)}”. A reminder can't threaten, shame or involve other people."
    # Swapped bank details are a common payment fraud, so where to pay only comes from the saved setting.
    allowed = re.sub(r"[\s-]", "", how_to_pay).casefold()
    for pattern in _WHERE_TO_PAY:
        for m in pattern.finditer(text):
            if re.sub(r"[\s-]", "", m.group(0).rstrip(".,)")).casefold() not in allowed:
                return f"“{m.group(0)[:40]}” isn't in your saved payment details."
    amounts = {x["left"] for x in c["due"]} | {sum(x["left"] for x in c["due"])}
    for m in _RUPEES.finditer(text.replace(how_to_pay, "") if how_to_pay else text):
        if money(m.group(1)) not in amounts:
            return f"{m.group(0)} doesn't match what they owe."
    return compliance.blocked(text, "general")


def reminder(t: Tenant, invoice: int, text: str = "", today: Optional[date] = None) -> dict:
    """A message ready for the owner to send from their own WhatsApp. Nothing is sent here."""
    c = _find(t.id, invoice, today or now_ist().date())
    if not c["act"]:
        raise ValueError(f"No reminder needed now. {c['why']}.")
    if c["blocked"]:
        raise ValueError(c["blocked"])
    if c["stage"] == "Call them":
        raise ValueError("Call them. Another message is unlikely to help.")
    how = settings(t.id)
    text = text.strip() or draft(c, t.name, how)
    wrong = problem(text, c, how)
    if wrong:
        raise ValueError(wrong)
    return {"text": text, "link": f"https://wa.me/{c['phone']}?text={quote(text)}", "stage": c["stage"]}


def contacted(tenant_id: str, invoice: int, how: str, today: Optional[date] = None) -> None:
    today = today or now_ist().date()
    c = _find(tenant_id, invoice, today)
    with db.connect() as conn:
        conn.execute("INSERT INTO payment_contacts (tenant_id, customer, day, how, stage) VALUES (?,?,?,?,?)",
                     (tenant_id, _ref(tenant_id, c["key"]), today.isoformat(), how, c["stage"]))


# ---------- bank credits ----------
_COMMON = set("""pvt ltd limited private llp and the co company enterprises enterprise traders trading services sons india payment pay from
 transfer upi neft rtgs imps bank ref utr cr dr by to for hdfc icici sbi axis kotak paytm phonepe gpay google okaxis oksbi ybl invoice inv
 bill advance""".split())


def import_bank(tenant_id: str, text: str) -> dict:
    added, problems, seen = 0, [], {}
    with db.connect() as conn:
        for n, r in _table(text, _BANK, {"day", "text", "credit"}):
            try:
                amount = money(r["credit"])
                if not amount:
                    continue  # money going out
                day = day_of(r["day"]).isoformat()
            except ValueError as exc:
                problems.append(f"Row {n}: {exc}")
                continue
            line = (day, r["text"][:300], amount)
            seen[line] = seen.get(line, 0) + 1  # two equal credits on one day are two payments; the same file again is not
            mark = hashlib.sha256(repr((*line, seen[line])).encode()).hexdigest()
            added += conn.execute("INSERT OR IGNORE INTO bank_credits (tenant_id, mark, day, text, amount) VALUES (?,?,?,?,?)",
                                  (tenant_id, mark, *line)).rowcount
    return {"added": added, "problems": problems[:20]}


def _names_number(text: str, number: str) -> bool:
    chunks = re.findall(r"[A-Za-z]+|\d+", number)
    if not any(x.isdigit() for x in chunks) or len("".join(chunks)) < 4:
        return False  # "12" would match almost any bank line
    parts = [("0*" + (x.lstrip("0") or "0")) if x.isdigit() else x for x in chunks]
    return bool(re.search(r"(?<![A-Za-z0-9])" + r"[\W_]*".join(parts) + r"(?![0-9])", text, re.I))


def _name_words(text: str) -> set:
    return {w for w in re.findall(r"[a-z\u0900-\u097f]{3,}", (text or "").casefold()) if w not in _COMMON}


def match(credit: dict, invoices: list[dict]) -> tuple[str, str, Optional[dict]]:
    """(sure | likely | check | none, why, invoice). "sure" needs the invoice number and the exact amount."""
    day = date.fromisoformat(credit["day"])
    open_ = [x for x in invoices if x["left"] > 0 and x["issued"] <= day]
    named = [x for x in open_ if _names_number(credit["text"], x["number"])]
    if len(named) == 1:
        x = named[0]
        if x["left"] == credit["amount"]:
            return "sure", "Invoice number and amount match", x
        if x["left"] > credit["amount"]:
            return "check", f"Invoice number matches, {rupees(x['left'] - credit['amount'])} short", x
        return "check", f"Invoice number matches, but it is {rupees(credit['amount'] - x['left'])} more than owed", None
    if named:
        return "check", "Several invoices fit this number", None
    said = _name_words(credit["text"])
    by_name = [x for x in open_ if _name_words(x["customer"]) and _name_words(x["customer"]) <= said]
    exact = [x for x in by_name if x["left"] == credit["amount"]]
    if len(exact) == 1:
        return "likely", "Name and amount match", exact[0]
    if by_name:
        return "check", "The name matches, the amount doesn't point to one invoice", None
    same = [x for x in open_ if x["left"] == credit["amount"]]
    if len(same) == 1:
        return "check", "Only the amount matches", same[0]
    return "none", "No open invoice fits", None


def settle_credit(tenant_id: str, credit: int, invoice: Optional[int]) -> None:
    """The owner confirms which invoice a bank credit paid, or sets it aside (invoice=None)."""
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM bank_credits WHERE id = ? AND tenant_id = ? AND state = 'new'", (credit, tenant_id)).fetchone()
        if not row:
            raise ValueError("That bank credit was already dealt with")
        if invoice is not None:
            _record(conn, tenant_id, invoice, row["amount"], date.fromisoformat(row["day"]), "Bank: " + row["text"][:70])
        conn.execute("UPDATE bank_credits SET state = ? WHERE id = ?", ("used" if invoice is not None else "ignored", credit))


# ---------- for the dashboard ----------
def overview(t: Tenant, today: Optional[date] = None) -> dict:
    today = today or now_ist().date()
    with db.connect() as conn:
        invoices = _load(conn, t.id)
        credits = [dict(r) for r in conn.execute("SELECT id, day, text, amount FROM bank_credits WHERE tenant_id = ? AND state = 'new' ORDER BY day DESC LIMIT 100", (t.id,))]
        recent = [dict(r) for r in conn.execute("SELECT p.id, p.amount, p.day, i.number, i.customer FROM invoice_payments p JOIN invoices i ON i.id = p.invoice "
                                                "WHERE p.tenant_id = ? AND p.undone = 0 ORDER BY p.id DESC LIMIT 10", (t.id,))]
    for credit in credits:
        credit["level"], credit["why"], x = match(credit, invoices)
        credit["invoice"], credit["label"] = (x["id"], f"{x['number']}, {x['customer']}") if x else (None, "")
    credits.sort(key=lambda c: ("sure", "likely", "check", "none").index(c["level"]))
    people = customers(t.id, today)
    return {"owed": sum(c["owed"] for c in people), "overdue": sum(c["overdue"] for c in people), "how_to_pay": settings(t.id),
            "customers": [{**{k: c[k] for k in ("id", "customer", "phone", "owed", "overdue", "stage", "why", "act", "blocked")},
                           "invoices": [{"id": x["id"], "number": x["number"], "left": x["left"], "due": x["due"].isoformat(), "state": x["state"],
                                         "promised": x["promised"].isoformat() if x["promised"] else None} for x in c["invoices"]]} for c in people],
            "credits": credits, "recent": recent}
