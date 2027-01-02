"""The owner's side of a shop: what needs them, what happened today, and changing anything by saying it.

Every number here is counted from things that really happened in this shop. Practice customers are never mixed in.
"""
from __future__ import annotations

import json
import random
import re
import time
from datetime import datetime, timedelta
from typing import Callable, Optional
from urllib.parse import quote

from src import campaigns, counter, missed_calls, payments, telegram_bots, triage
from src import setup_reader as reader
from src import words as w
from src.tenancy import Tenant
from src.util import db
from src.util.india import now_ist
from src.util.notify import send_whatsapp

NEEDS_WORDS = ("question", "stock", "urgent")
_FINAL = {"en": "This is our final price.", "hinglish": "Yahi hamara final daam hai.", "hi": "यही हमारा फाइनल दाम है।"}


# ---------- what needs the owner ----------
def asks(tenant_id: str, state: str = "open", most: int = 40) -> list[dict]:
    with db.connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM shop_asks WHERE tenant_id = ? AND state = ? ORDER BY kind != 'urgent', no DESC LIMIT ?", (tenant_id, state, most))]


def _send(t: Tenant, thread_id: str, text: str) -> str:
    """'sent', 'waiting' (they'll see it when they open the chat) or 'failed'."""
    channel, _, to = thread_id.split(":", 1)[-1].partition("-")
    if channel == "wa":
        return "sent" if send_whatsapp(to, text, t) else "failed"
    if channel == "tg":
        return "sent" if telegram_bots.send(t, to, text) else "failed"
    return "waiting"


def decide(t: Tenant, no: int, yes: Optional[bool] = None, text: str = "", remember: Optional[bool] = None) -> dict:
    """The owner's yes, no or answer. The customer is told at once, and a general answer is kept for next time."""
    text = " ".join(text.split())[:600]
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM shop_asks WHERE tenant_id = ? AND no = ?", (t.id, no)).fetchone()
    if not row:
        raise LookupError(f"There is no request {no}.")
    a = dict(row)
    if a["state"] != "open":
        raise ValueError(f"Request {no} is already done.")
    lang, firm = a["lang"] or "hinglish", t.name
    if a["kind"] in NEEDS_WORDS or a["kind"] == "discount" and yes is not False:
        if not text:
            raise ValueError("Write or say the answer for the customer.")
        reply, state = counter.say(lang, "from_owner", firm=firm, text=text), "answered"
    elif a["kind"] == "discount":
        reply, state = counter.say(lang, "from_owner", firm=firm, text=text or _FINAL[lang]), "no"
    elif yes is None:
        raise ValueError("Say yes or no to this request.")
    else:
        reply, state = counter.say(lang, "yes_order" if yes else "no_order", firm=firm, what=a["what"].rstrip(".।")) + (f" {text}" if text else ""), "yes" if yes else "no"
    with db.connect() as conn:
        if conn.execute("UPDATE shop_asks SET state = ?, answer = ?, decided_at = ? WHERE tenant_id = ? AND no = ? AND state = 'open'",
                        (state, text, counter._now(), t.id, no)).rowcount != 1:
            raise ValueError(f"Request {no} is already done.")
        who = a["name"] or (f"…{a['phone'][-4:]}" if a["phone"] else "Customer")
        counter.write(conn, t.id, a["thread_id"], "owner", reply)
        counter.event(conn, t.id, "manager", state, f"{who}: {reply}", a["thread_id"], a["value"] if state == "yes" else 0)
        if a["kind"] in ("order", "booking"):
            conn.execute("UPDATE shop_threads SET state = ? WHERE tenant_id = ? AND thread_id = ?", ("sold" if state == "yes" else "closed", t.id, a["thread_id"]))
    learned = False
    if a["kind"] == "question" and remember is not False:
        learned = teach(t.id, a["text"], text, a["topic"], a["name"] or "")
    return {"reply": reply, "state": state, "learned": learned, "delivery": _send(t, a["thread_id"], reply)}


def teach(tenant_id: str, question: str, answer: str, topic: str = "", *names: str) -> bool:
    """One answer, used for every customer who asks the same thing in any of the three languages."""
    question = triage.redact(triage.mask(question), *names)[:300]
    words = sorted(counter._content(question))
    saved = []

    def edit(p: dict) -> None:
        if topic in reader.TOPICS and topic not in p["facts"]:
            p["facts"][topic] = answer[:300]
            saved.append(topic)
        elif words:
            p["taught"] = [x for x in p["taught"] if x["words"] != words][-199:] + [{"q": question, "answer": answer[:600], "words": words}]
            saved.append(question)
    counter.change(tenant_id, edit)
    if saved:
        with db.connect() as conn:
            counter.event(conn, tenant_id, "reception", "learned", f"{question} {answer}")
    return bool(saved)


def set_fact(tenant_id: str, topic: str, text: str) -> None:
    """Answer one of the gap questions. Hours and prices are read the same way as in the setup."""
    text = " ".join(text.split())[:600]
    got = reader.read("", {topic: text})

    def edit(p: dict) -> None:
        if topic == "price":
            p["items"] = list({tuple(w.sounds(i["name"])): i for i in [*p["items"], *got["items"]]}.values())
        elif text:
            p["facts"][topic] = got["facts"].get(topic, text)
        else:
            p["facts"].pop(topic, None)
    counter.change(tenant_id, edit)


# ---------- the owner talks to the office ----------
_DECIDE = re.compile(r"^\s*(yes|haan|han|ha|ok|no|nahi|nahin|na|हां|हाँ|नहीं)\s*#?(\d{1,6})\b[\s,:.-]*(.*)$", re.I | re.S)
_ANSWER = re.compile(r"^\s*#?(\d{1,6})\s*[:.)\-]\s*(.+)$", re.S)
_OWED = counter._L("baaki|baki|udhaar|udhar|lena hai|lene hain|pending|owes|due|बाकी|उधार|लेना है|लेने हैं")
_OUT = counter._L("khatam|khatm|out of stock|sold out|finished|nahi hai|nahi bacha|खत्म|नहीं है|नहीं बचा")
_BACK = counter._L("aa gaya|aa gayi|aa gaye|available|in stock|back|आ गया|आ गई|आ गए")
_REPORT = counter._L("report|hisaab|hisab|aaj kya hua|kitne order|how many orders|summary|रिपोर्ट|हिसाब|कितने ऑर्डर")
_SHUT = counter._L("band|closed|chutti|holiday|बंद|छुट्टी")
_TALK = {
    "en": {"out": "Done. Customers will now hear that {x} is finished.", "back": "Done. {x} is available again.", "price": "Price list updated: {x}.", "owed": "Noted: {x} owes {n}. {m} has it.", "phone": "Saved {x}'s number. The reminder is ready.",
           "closed": "Done. Customers will be told you're closed on {x}.", "fact": "Saved. Customers will hear this: {x}", "lost": "I didn't follow that. Try \"atta 45 rupees\", \"sugar finished\", \"Ramesh owes 5000\", \"closed tomorrow\" or \"report\".",
           "told": "Done. The customer has been told.", "waiting": "Done. The customer will see it in their chat.", "failed": "Saved, but the message didn't reach the customer. Please call them."},
    "hinglish": {"out": "Ho gaya. Ab grahak ko bataya jayega ki {x} khatam hai.", "back": "Ho gaya. {x} phir se mil raha hai.", "price": "Rate list badal di: {x}.", "owed": "Likh liya: {x} se {n} lene hain. {m} dekh lenge.", "phone": "{x} ka number likh liya. Reminder taiyaar hai.",
                 "closed": "Ho gaya. Grahakon ko bataya jayega ki {x} ko band hai.", "fact": "Yaad rakh liya. Grahak ko yahi bataya jayega: {x}", "lost": "Samajh nahi aaya. Aise boliye: \"atta 45 rupaye\", \"chini khatam\", \"Ramesh ke 5000 baaki\", \"kal band hai\" ya \"hisaab\".",
                 "told": "Ho gaya. Grahak ko bata diya.", "waiting": "Ho gaya. Grahak ko chat mein dikhega.", "failed": "Likh liya, par message grahak tak nahi pahuncha. Unhe call kar lijiye."},
    "hi": {"out": "हो गया। अब ग्राहक को बताया जाएगा कि {x} खत्म है।", "back": "हो गया। {x} फिर से मिल रहा है।", "price": "रेट लिस्ट बदल दी: {x}।", "owed": "लिख लिया: {x} से {n} लेने हैं। {m} देख लेंगे।", "phone": "{x} का नंबर लिख लिया। रिमाइंडर तैयार है।",
           "closed": "हो गया। ग्राहकों को बताया जाएगा कि {x} को बंद है।", "fact": "याद रख लिया। ग्राहक को यही बताया जाएगा: {x}", "lost": "समझ नहीं आया। ऐसे बोलिए: \"आटा 45 रुपये\", \"चीनी खत्म\", \"रमेश के 5000 बाकी\", \"कल बंद है\" या \"हिसाब\"।",
           "told": "हो गया। ग्राहक को बता दिया।", "waiting": "हो गया। ग्राहक को चैट में दिखेगा।", "failed": "लिख लिया, पर मैसेज ग्राहक तक नहीं पहुंचा। उन्हें कॉल कर लीजिए।"},
}


def _date_text(day, lang: str) -> str:
    return f"{day.day} {counter._MONTH_HI[day.month - 1] if lang == 'hi' else day.strftime('%b')}"


def add_owed(t: Tenant, text: str) -> Optional[dict]:
    """"Ramesh ke 5000 baaki 98765 43210" becomes an entry in the ledger."""
    phone = reader._PHONE.search(text)
    plain = w.digits(reader._PHONE.sub(" ", text))
    m = re.search(r"\d+(?:\.\d+)?", plain)
    if not m:
        return None
    skip = reader._FILL | {w.sound(x) for p in _OWED for x in p.split()} | {w.sound(x) for x in "ne par pe abhi aaj tak se customer grahak ji likho likh lo add note ने पर अभी लिखो".split()}
    for side in (plain[:m.start()], plain[m.end():]):
        name = " ".join(x for x in re.findall(r"[^\s,.:;|-]+", side) if w.sound(x) and w.sound(x) not in skip and not x.isdigit())
        if name:
            break
    else:
        return None
    name, amount, today = name[:80].title() if name.isascii() else name[:80], round(float(m[0]) * 100), now_ist().date()
    number = f"U{int(time.time() * 1000) % 10**9}"
    if not payments.add_invoice(t.id, number, name, phone[1] if phone else "", today, today, amount):
        return None
    with db.connect() as conn:
        counter.event(conn, t.id, "accounts", "owed", f"{name}: {payments.rupees(amount)}", value=amount / 100)
    return {"name": name, "amount": amount / 100}


def _add_phone(t: Tenant, text: str, phone: str) -> str:
    """"Sita 98111 22334" gives Sita's open entry a number, when exactly one person has that name and no number."""
    said = [w.sound(x) for x in counter._split(reader._PHONE.sub(" ", text))]
    names = {c["customer"] for c in payments.customers(t.id) if not c["phone"] and all(w.sound(x) in said for x in counter._split(c["customer"]))}
    number = campaigns.normalize_phone(phone)
    if len(names) != 1 or not number or re.search(r"\d", w.digits(reader._PHONE.sub(" ", text))):
        return ""
    name = names.pop()
    with db.connect() as conn:
        conn.execute("UPDATE invoices SET phone = ? WHERE tenant_id = ? AND customer = ? AND phone = ''", (number, t.id, name))
    return name


def owner_says(t: Tenant, text: str, lang: str = "hinglish") -> dict:
    """Change the office by talking: prices, stock, holidays, udhaar, policies, and yes or no to a request."""
    lang = counter.language(text, lang)
    talk = _TALK[lang]
    done = lambda kind, key, **v: {"done": key != "lost", "kind": kind, "text": talk[key].format(**v)}  # noqa: E731
    if m := _DECIDE.match(text):
        r = decide(t, int(m[2]), not w.has(w.sounds(m[1]), "no", "nahi", "nahin", "na", "नहीं"), m[3])
        return done("decided", {"sent": "told"}.get(r["delivery"], r["delivery"]))
    if m := _ANSWER.match(text):
        r = decide(t, int(m[1]), True, m[2])
        return done("decided", {"sent": "told"}.get(r["delivery"], r["delivery"]))
    profile = counter.shop(t.id)["profile"]
    plain = w.digits(text)
    tokens = counter._split(plain)
    heard = [w.sound(x) for x in tokens]
    has = lambda group: w.has(heard, *group)  # noqa: E731
    if has(_REPORT):
        return {"done": True, "kind": "report", "text": report(t, lang)}
    if (phone := reader._PHONE.search(text)) and (who := _add_phone(t, text, phone[1])):
        return done("owed", "phone", x=who)
    if has(_OWED) and (owed := add_owed(t, text)):
        return done("owed", "owed", x=owed["name"], n=counter.money(owed["amount"]), m=counter.STAFF["accounts"][lang == "hi"])
    day = now_ist().date() + timedelta(days=1) if w.has(heard, "kal", "tomorrow", "कल") else now_ist().date() if w.has(heard, "aaj", "today", "आज") else None
    if day and has(_SHUT):
        counter.change(t.id, lambda p: p.update(closed_on=day.isoformat()))
        return done("closed", "closed", x=_date_text(day, lang))
    found = counter.find(profile["items"], tokens)
    if found and (has(_OUT) or has(_BACK)) and not re.search(r"\d", plain):
        out, names = has(_OUT), {i["name"] for i, _ in found}

        def mark(p: dict) -> None:
            for i in p["items"]:
                if i["name"] in names:
                    i["out"] = out
        counter.change(t.id, mark)
        return done("stock", "out" if out else "back", x=", ".join(sorted(names)))
    facts, (when, closed) = reader._facts(plain), reader._hours(plain)
    if when or closed:
        facts["hours"] = (when or counter_hours(profile)) + (f", closed on {closed}" if closed else "")
    if facts:
        counter.change(t.id, lambda p: p["facts"].update(facts))
        return done("fact", "fact", x="; ".join(counter.hours_text(v, lang) if k == "hours" else v for k, v in facts.items()))
    if fresh := reader._items(plain):
        said = []

        def price(p: dict) -> None:
            for new in fresh[:50]:
                same = counter.find(p["items"], counter._split(new["name"]))
                old = same[0][0] if len(same) == 1 else next((i for i in p["items"] if w.sounds(i["name"]) == w.sounds(new["name"])), None)
                if old and len(w.sounds(new["name"])) <= len(w.sounds(old["name"])):
                    old.update(price=new["price"], unit=new["unit"] or old.get("unit", ""), out=False)
                    said.append(f"{old['name']} {counter.priced(old, lang)}")
                else:
                    p["items"].append(new)
                    said.append(f"{new['name']} {counter.priced(new, lang)}")
        counter.change(t.id, price)
        return done("price", "price", x=", ".join(said))
    return done("lost", "lost")


def counter_hours(profile: dict) -> str:
    return profile["facts"].get("hours", "").split(", closed on")[0]


# ---------- today ----------
def today(tenant_id: str, now: Optional[datetime] = None) -> dict:
    start = (now or now_ist()).date().isoformat()
    with db.connect() as conn:
        one = lambda sql, *a: conn.execute(sql, (tenant_id, *a)).fetchone()[0] or 0  # noqa: E731
        got = {"customers": one("SELECT COUNT(DISTINCT thread_id) FROM shop_events WHERE tenant_id = ? AND kind = 'message' AND at >= ?", start),
               "messages": one("SELECT COUNT(*) FROM shop_events WHERE tenant_id = ? AND kind = 'message' AND at >= ?", start),
               "asked": one("SELECT COUNT(*) FROM shop_asks WHERE tenant_id = ? AND at >= ?", start),
               "quoted": one("SELECT COALESCE(SUM(value),0) FROM shop_threads WHERE tenant_id = ? AND at >= ?", start),
               "sold": one("SELECT COALESCE(SUM(value),0) FROM shop_asks WHERE tenant_id = ? AND state = 'yes' AND kind IN ('order','booking') AND decided_at >= ?", start),
               "orders": one("SELECT COUNT(*) FROM shop_asks WHERE tenant_id = ? AND state = 'yes' AND kind IN ('order','booking') AND decided_at >= ?", start),
               "learned": one("SELECT COUNT(*) FROM shop_events WHERE tenant_id = ? AND kind = 'learned' AND at >= ?", start),
               "open": one("SELECT COUNT(*) FROM shop_asks WHERE tenant_id = ? AND state = 'open'"),
               "waiting": one("SELECT COALESCE(SUM(value),0) FROM shop_asks WHERE tenant_id = ? AND state = 'open' AND kind IN ('order','booking')")}
    got["alone"] = max(got["messages"] - got["asked"], 0)
    return got


def owed(t: Tenant, lang: str = "hinglish") -> dict:
    rows = []
    for c in payments.customers(t.id):
        amount = payments.rupees(c["owed"])
        text = {"en": f"Hello {c['customer']}, a small reminder from {t.name}: {amount} is pending. Please send it when convenient. Thank you.",
                "hinglish": f"Namaste {c['customer']} ji, {t.name} se chhota sa reminder: {amount} baaki hai. Jab suvidha ho bhej dijiye. Dhanyavaad.",
                "hi": f"नमस्ते {c['customer']} जी, {t.name} से छोटा सा रिमाइंडर: {amount} बाकी है। जब सुविधा हो भेज दीजिए। धन्यवाद।"}[lang]
        ready = c["act"] and c["phone"] and not c["blocked"]
        rows.append({"id": c["id"], "name": c["customer"], "amount": c["owed"] / 100, "why": c["why"], "blocked": c["blocked"],
                     "link": f"https://wa.me/{c['phone']}?text={quote(text)}" if ready else ""})
    return {"total": sum(r["amount"] for r in rows), "rows": rows[:30]}


_NUDGE = {"en": "Hello! You asked us about {x}. Do you still need it? {firm}", "hinglish": "Namaste! Aapne {x} ke baare mein poocha tha. Kya abhi bhi chahiye? {firm}",
          "hi": "नमस्ते! आपने {x} के बारे में पूछा था। क्या अभी भी चाहिए? {firm}"}


def follow_ups(t: Tenant, now: Optional[datetime] = None) -> list[dict]:
    """People who asked a price and didn't order. Ready to remind after 20 hours, once, for a week."""
    now = now or now_ist()
    with db.connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM shop_threads WHERE tenant_id = ? AND state = 'priced' AND at >= ? ORDER BY at DESC LIMIT 60",
                                              (t.id, (now - timedelta(days=7)).isoformat(timespec="seconds")))]
    out = []
    for r in rows:
        m = json.loads(r["memory"])
        about, phone = ", ".join(m.get("items", [])[:2]), r["phone"] or ""
        if not about or phone and campaigns.is_opted_out(phone, t.id):
            continue
        due = datetime.fromisoformat(r["at"]) <= now - timedelta(hours=20)
        text = _NUDGE[m.get("lang", "hinglish")].format(x=about, firm=t.name)
        out.append({"thread_id": r["thread_id"], "name": r["name"] or (f"…{phone[-4:]}" if phone else "Customer"), "about": about, "value": r["value"], "due": due,
                    "link": f"https://wa.me/{phone}?text={quote(text)}" if phone and due else "", "phone": bool(phone)})
    return out


def followed(t: Tenant, thread_id: str) -> None:
    with db.connect() as conn:
        if conn.execute("UPDATE shop_threads SET state = 'reminded' WHERE tenant_id = ? AND thread_id = ? AND state = 'priced'", (t.id, thread_id)).rowcount:
            counter.event(conn, t.id, "follow", "reminded", "The owner opened a reminder for a customer", thread_id)


def report(t: Tenant, lang: str = "hinglish") -> str:
    """The day in a few spoken sentences."""
    n, due, m = today(t.id), owed(t)["total"], counter.money
    if not n["messages"]:
        first = {"en": "No customer has written yet today.", "hinglish": "Aaj abhi tak kisi grahak ka message nahi aaya.", "hi": "आज अभी तक किसी ग्राहक का मैसेज नहीं आया।"}[lang]
        parts = [first]
    else:
        parts = [{"en": f"Today {n['customers']} customer{'s' * (n['customers'] != 1)} wrote {n['messages']} message{'s' * (n['messages'] != 1)}. I answered {n['alone']} without troubling you.",
                  "hinglish": f"Aaj {n['customers']} grahak ne {n['messages']} message bheje. {n['alone']} ka jawab maine khud diya.",
                  "hi": f"आज {n['customers']} ग्राहक ने {n['messages']} मैसेज भेजे। {n['alone']} का जवाब मैंने खुद दिया।"}[lang]]
    if n["orders"]:
        parts.append({"en": f"You confirmed {n['orders']} order{'s' * (n['orders'] != 1)} worth {m(n['sold'])}.", "hinglish": f"Aapne {n['orders']} order pakke kiye, {m(n['sold'])} ke.", "hi": f"आपने {n['orders']} ऑर्डर पक्के किए, {m(n['sold'])} के।"}[lang])
    if n["open"]:
        parts.append({"en": f"{n['open']} thing{'s' * (n['open'] != 1)} need{'s' * (n['open'] == 1)} your answer.", "hinglish": f"{n['open']} baat par aapka jawab chahiye.", "hi": f"{n['open']} बात पर आपका जवाब चाहिए।"}[lang])
    calls = missed_calls.today(t.id)
    if calls["missed"]:
        k, sent, left = calls["missed"], calls["messaged"], len(missed_calls.waiting(t))
        parts.append({"en": f"You missed {k} call{'s' * (k != 1)}." + (f" I messaged {sent} of them." if sent else "") + (f" {left} still to call back." if left else ""),
                      "hinglish": f"{k} call chhoot gaye." + (f" {sent} ko maine WhatsApp bhej diya." if sent else "") + (f" {left} ko wapas call karna hai." if left else ""),
                      "hi": f"{k} कॉल छूट गए।" + (f" {sent} को मैंने WhatsApp भेज दिया।" if sent else "") + (f" {left} को वापस कॉल करना है।" if left else "")}[lang])
    if due:
        parts.append({"en": f"{m(due)} is pending from customers.", "hinglish": f"Grahakon se {m(due)} lene baaki hain.", "hi": f"ग्राहकों से {m(due)} लेने बाकी हैं।"}[lang])
    return " ".join(parts)


# ---------- practice customers ----------
_ASKS = {
    "price": ("{item} kitne ka hai?", "{item} price?", "{item} का रेट क्या है?", "What is the price of {item}?", "bhaiya {item} ka daam batao", "{item} hai kya?"),
    "quote": ("{n} {item} chahiye", "I need {n} {item}", "{n} {item} का कितना होगा?", "{n} {item} bhej do"),
    "list": ("price list bhejo", "aapke paas kya kya hai?", "What do you sell?", "रेट लिस्ट भेजो"),
    "hours": ("kitne baje tak khula hai?", "What time do you open?", "दुकान कितने बजे खुलती है?", "timing kya hai?"),
    "location": ("aapka address kya hai?", "Where are you located?", "आपका पता क्या है?", "location bhejo"),
    "delivery": ("home delivery karte ho?", "Do you deliver?", "डिलीवरी करते हो क्या?", "delivery charge kitna hai?"),
    "payment": ("UPI chalega?", "Can I pay by card?", "पेमेंट कैसे करना है?", "COD milega?"),
    "returns": ("return ho jayega kya?", "What is your return policy?", "पसंद नहीं आया तो वापस होगा?", "exchange milta hai?"),
    "minimum": ("minimum order kitna hai?", "What is the minimum order?", "कम से कम कितना लेना होगा?"),
    "booking": ("appointment kaise le?", "How do I book?", "बुकिंग कैसे होगी?"),
    "gst": ("GST bill milega?", "Do you give a GST invoice?", "पक्का बिल मिलेगा?"),
    "warranty": ("warranty hai kya?", "Is there a warranty?", "गारंटी मिलेगी?"),
    "discount": ("thoda kam karo na", "Any discount?", "कुछ कम होगा?", "last price batao"),
    "hello": ("namaste", "Hi", "नमस्ते"),
    "urgent": ("galat saman mila hai, paise wapas karo", "I want to complain about my order"),
}


def practice(profile: dict, count: int = 50, seed: int = 7) -> dict:
    """Rehearsed customers, answered by the same code that answers real ones. Nothing is saved or sent."""
    rng, count = random.Random(seed), max(5, min(count, 200))
    trade = profile.get("trade", "other")
    usual = [x for x in reader.TRADES[trade][3].split() if x != "price"]
    bag = ["price"] * 5 + (["quote"] * 3 if trade not in counter.BY_BOOKING else []) + ["list"] + [x for i, x in enumerate(usual) for _ in range(max(1, 4 - i))] + ["discount", "hello"]
    topics = ["urgent", *(rng.choice(bag) for _ in range(count - 1))]
    rng.shuffle(topics)
    items, out, missing = [i for i in profile["items"] if not i.get("out")], [], {}
    started = time.perf_counter()
    for topic in topics:
        item = rng.choice(items)["name"] if items else "this"
        text = rng.choice(_ASKS[topic]).format(item=item, n=rng.choice((2, 3, 5, 10, 20)))
        r = counter.think(profile, text, {"phone": "910000000000"})
        kind = r["ask"]["kind"] if r["ask"] else ""
        for gap in r["missing"] or (["price"] if not items and topic in ("price", "quote", "list") else []):
            missing[gap] = missing.get(gap, 0) + 1
        out.append({"text": text, "reply": r["reply"], "lang": r["lang"], "value": r["value"],
                    "result": "urgent" if kind == "urgent" else "yes" if kind in ("order", "booking", "discount") else "ask" if kind else "answered"})
    ms = (time.perf_counter() - started) * 1000
    tally = {k: sum(x["result"] == k for x in out) for k in ("answered", "yes", "ask", "urgent")}
    gaps = [{"topic": k, "count": n, "en": reader.TOPICS[k][0] if k in reader.TOPICS else "What do you sell, and at what price?",
             "hi": reader.TOPICS[k][1] if k in reader.TOPICS else "आप क्या बेचते हैं, और किस दाम पर?"} for k, n in sorted(missing.items(), key=lambda x: -x[1])]
    return {"count": count, "ms": round(ms, 1), "tally": tally, "gaps": gaps, "customers": out}


# ---------- everything the office page shows ----------
def state(t: Tenant, since: int = 0) -> dict:
    s = counter.shop(t.id)
    if not s:
        raise LookupError("This business has no office yet. Open one from /launch.")
    p = s["profile"]
    with db.connect() as conn:
        last = conn.execute("SELECT MAX(id) FROM shop_events WHERE tenant_id = ?", (t.id,)).fetchone()[0] or 0
        events = [dict(r) for r in conn.execute("SELECT * FROM (SELECT id, desk, kind, text, value, at, thread_id FROM shop_events WHERE tenant_id = ? AND id > ? ORDER BY id DESC LIMIT 40) ORDER BY id",
                                                (t.id, since))]
    return {"shop": {"name": t.name, "assistant": t.assistant_name, "trade": p["trade"], "city": p["city"], "code": s["code"], "items": p["items"], "facts": p["facts"],
                     "taught": [{"q": x["q"], "answer": x["answer"]} for x in p["taught"]], "closed_on": p.get("closed_on", "")},
            "staff": {k: {"en": v[0], "hi": v[1]} for k, v in {**counter.STAFF, "reception": (t.assistant_name, t.assistant_name if t.assistant_name != "Riya" else "रिया")}.items()},
            "ready": reader.ready(p), "gaps": reader.gaps(p), "last": last, "events": events, "asks": asks(t.id), "today": today(t.id), "owed": owed(t), "follow": follow_ups(t),
            "calls": {**missed_calls.today(t.id), "list": missed_calls.waiting(t)}}


def chat(tenant_id: str, thread_id: str, after: int = 0) -> list[dict]:
    with db.connect() as conn:
        return [dict(r) for r in conn.execute("SELECT id, who, text, at FROM shop_chat WHERE tenant_id = ? AND thread_id = ? AND id > ? ORDER BY id LIMIT 200", (tenant_id, thread_id, after))]
