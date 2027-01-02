"""Messages that need a person, until a person has dealt with them.

A message lands here when it is urgent (fraud, a complaint, money in dispute) or when the assistant couldn't answer.
The owner replies from the dashboard. A reply is refused after an opt-out, after WhatsApp's 24-hour window, or when the
customer has written again since the owner looked. If we can't tell whether WhatsApp delivered it, it is marked
"check" and never sent again by itself.

OTPs and card numbers are hidden before anything is stored, and dealt-with messages are deleted after 30 days.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Callable, Optional

from src import business, campaigns, compliance, matching, triage
from src.tenancy import Tenant
from src.util import db, memory
from src.util.india import now_ist
from src.util.notify import deliver_whatsapp

WINDOW = timedelta(hours=24)  # WhatsApp allows free-form replies this long after the customer's last message
CLOSING = timedelta(hours=4)  # less than this left counts as urgent
KEEP_DAYS = 30
STUCK = timedelta(minutes=5)  # a reply still "sending" after this was interrupted: nobody knows if it went


class Refused(ValueError):
    """The reply was not sent, and why."""


def _iso(when: datetime) -> str:
    return when.isoformat(timespec="seconds")


def is_test(thread_id: str) -> bool:
    return thread_id.split(":", 1)[-1].startswith("dash-")  # the dashboard's own "Try your assistant" chat


def seen(tenant_id: str, phone: str, now: Optional[datetime] = None) -> None:
    """Every customer message reopens WhatsApp's 24-hour reply window, including the ones the assistant answers."""
    with db.connect() as conn:
        conn.execute("INSERT INTO last_inbound VALUES (?,?,?) ON CONFLICT(tenant_id, phone) DO UPDATE SET at = excluded.at",
                     (tenant_id, phone, _iso(now or now_ist())))


def add(t: Tenant, thread_id: str, text: str, lead: dict, topic: str, why: str, urgent: bool = False,
        now: Optional[datetime] = None) -> Optional[int]:
    if is_test(thread_id):
        return None
    now = now or now_ist()
    with db.connect() as conn:
        cur = conn.execute("INSERT INTO inbox (tenant_id, thread_id, phone, name, text, topic, why, urgent, state, received_at) "
                           "VALUES (?,?,?,?,?,?,?,?,'open',?)",
                           (t.id, thread_id, lead.get("phone"), lead.get("name"), triage.mask(text)[:2000], topic, why, int(urgent), _iso(now)))
        conn.execute("DELETE FROM inbox WHERE tenant_id = ? AND state = 'done' AND received_at < ?", (t.id, _iso(now - timedelta(days=KEEP_DAYS))))
        return int(cur.lastrowid)


def held(tenant_id: str, thread_id: str) -> bool:
    """Has this customer already been told that a person will get back to them?"""
    with db.connect() as conn:
        return conn.execute("SELECT 1 FROM inbox WHERE tenant_id = ? AND thread_id = ? AND state = 'open' AND urgent = 1",
                            (tenant_id, thread_id)).fetchone() is not None


def _examples(tenant_id: str) -> list[tuple[str, str]]:
    with db.connect() as conn:
        return [(r["question"], r["answer"]) for r in conn.execute(
            "SELECT question, answer FROM answers WHERE tenant = ? AND approved = 1 AND updated > ?",
            (tenant_id, int(time.time()) - 30 * 86400))]


def _settle_stuck(conn, now: datetime) -> None:
    conn.execute("UPDATE inbox_replies SET outcome = 'check' WHERE outcome = 'sending' AND created_at < ?", (_iso(now - STUCK),))


def conversations(t: Tenant, now: Optional[datetime] = None) -> list[dict]:
    """Open conversations, most urgent first, each with the messages nobody has dealt with."""
    now = now or now_ist()
    with db.connect() as conn:
        _settle_stuck(conn, now)
        rows = [dict(r) for r in conn.execute("SELECT * FROM inbox WHERE tenant_id = ? AND state = 'open' ORDER BY id", (t.id,))]
        windows = {r["phone"]: r["at"] for r in conn.execute("SELECT phone, at FROM last_inbound WHERE tenant_id = ?", (t.id,))}
        doubt = {r["thread_id"] for r in conn.execute(
            "SELECT thread_id FROM inbox_replies WHERE tenant_id = ? AND outcome IN ('sending','check')", (t.id,))}
        stopped = {r["phone"] for r in conn.execute("SELECT phone FROM tenant_opt_outs WHERE tenant_id = ?", (t.id,))}
    examples = _examples(t.id)
    chats: dict[str, list[dict]] = {}
    for r in rows:
        chats.setdefault(r["thread_id"], []).append(r)
    out = []
    for thread_id, msgs in chats.items():
        last = msgs[-1]
        phone = campaigns.normalize_phone(last["phone"] or "") or ""
        on_whatsapp = thread_id.split(":", 1)[-1].startswith("wa-")
        on_telegram = thread_id.split(":", 1)[-1].startswith("tg-")  # answered through the business's own bot, at any time
        lead = next((m for m in msgs if m["urgent"]), last)
        left = timedelta(0)
        if on_whatsapp:
            left = WINDOW - (now - datetime.fromisoformat(windows.get(phone) or last["received_at"]))
        blocked = ("A reply may already have reached them. Check Telegram, then mark this as dealt with."
                   if on_telegram and t.telegram_bot_token and thread_id in doubt else
                   "" if on_telegram and t.telegram_bot_token else
                   "They wrote to your Telegram bot, which isn't connected any more." if on_telegram else
                   "They wrote on your website or Instagram. Answer there, or call them." if not on_whatsapp else
                   "They asked you to stop messaging them. Call only if you have another reason to." if phone in stopped else
                   "WhatsApp's 24-hour reply window has closed. Call them, or wait for them to write again." if left <= timedelta(0) else
                   "A reply may already have reached them. Check WhatsApp, then mark this as dealt with." if thread_id in doubt else "")
        suggestion = None if lead["urgent"] else matching.best(last["text"], examples)
        out.append({
            "thread_id": thread_id, "last_id": last["id"], "name": last["name"], "phone": last["phone"], "topic": lead["topic"], "why": lead["why"],
            "urgent": bool(lead["urgent"]) or (on_whatsapp and timedelta(0) < left < CLOSING),
            "messages": [{"text": m["text"], "at": m["received_at"]} for m in msgs], "since": msgs[0]["received_at"],
            "hours_left": round(max(left, timedelta(0)).total_seconds() / 3600, 1), "can_reply": not blocked, "blocked": blocked,
            "uncertain": thread_id in doubt, "suggestion": suggestion[0] if suggestion else ""})
    out.sort(key=lambda c: (not c["uncertain"], not c["urgent"], c["since"]))
    return out


def _find(t: Tenant, thread_id: str, last_id: int, now: datetime) -> dict:
    chat = next((c for c in conversations(t, now) if c["thread_id"] == thread_id), None)
    if not chat:
        raise Refused("This conversation is already dealt with.")
    if chat["last_id"] != last_id:
        raise Refused("They have written again. Read the new message first.")
    return chat


def reply(t: Tenant, thread_id: str, last_id: int, text: str, now: Optional[datetime] = None,
          send: Callable = deliver_whatsapp) -> dict:
    now = now or now_ist()
    text = text.strip()
    if not text:
        raise Refused("Write a reply first.")
    if len(text) > 4096:
        raise Refused("WhatsApp allows 4,096 characters. Shorten the reply.")
    wrong = compliance.blocked(text, t.business_type)
    if wrong:
        raise Refused(wrong)
    chat = _find(t, thread_id, last_id, now)
    if not chat["can_reply"]:
        raise Refused(chat["blocked"])
    offered = chat["suggestion"]
    how = ("own" if not offered else "as_suggested" if text.split() == offered.split() else
           "edited" if matching.similar(offered, text) >= 0.5 else "own")
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")  # two people can't answer the same conversation at once
        if conn.execute("SELECT 1 FROM inbox_replies WHERE tenant_id = ? AND thread_id = ? AND (outcome IN ('sending','check') "
                        "OR (outcome = 'sent' AND last_id = ?))", (t.id, thread_id, last_id)).fetchone():
            raise Refused("A reply is already on its way.")
        rid = conn.execute("INSERT INTO inbox_replies (tenant_id, thread_id, last_id, suggested, how, outcome, created_at) VALUES (?,?,?,?,?,'sending',?)",
                           (t.id, thread_id, last_id, int(bool(offered)), how, _iso(now))).lastrowid
    try:
        local = thread_id.split(":", 1)[-1]
        if local.startswith("tg-") and send is deliver_whatsapp:
            from src import telegram_bots
            status, detail = telegram_bots.deliver(t, local[3:], text)
        else:
            status, detail = send(chat["phone"], text, t)
    except Exception:  # the request may have gone out before it broke
        status, detail = "unknown", ""
    outcome = {"sent": "sent", "unknown": "check"}.get(status, "failed")
    with db.connect() as conn:
        conn.execute("UPDATE inbox_replies SET outcome = ?, wamid = ? WHERE id = ?", (outcome, detail if outcome == "sent" else None, rid))
        if outcome == "sent":
            conn.execute("UPDATE inbox SET state = 'done' WHERE tenant_id = ? AND thread_id = ? AND id <= ?", (t.id, thread_id, last_id))
    if outcome == "failed":
        raise Refused(detail or "WhatsApp refused the reply. Nothing was sent.")
    if outcome == "sent" and not t.uses_services:
        memory.add_notes(thread_id, [f"The team replied: {text}"], by="broker")  # so the assistant doesn't contradict it
    return {"outcome": outcome}


def apply_status(status: dict) -> None:
    """WhatsApp can accept a reply and report later that it never arrived. Then the conversation opens again."""
    if status.get("status") != "failed" or not status.get("id"):
        return
    with db.connect() as conn:
        row = conn.execute("UPDATE inbox_replies SET outcome = 'failed' WHERE wamid = ? AND outcome = 'sent' RETURNING tenant_id, thread_id, last_id",
                           (status["id"],)).fetchone()
        if row:
            conn.execute("UPDATE inbox SET state = 'open', topic = 'Your reply was not delivered', why = 'WhatsApp could not deliver it. Call them.' "
                         "WHERE tenant_id = ? AND thread_id = ? AND id = ?", tuple(row))


def close(t: Tenant, thread_id: str, last_id: int, now: Optional[datetime] = None) -> None:
    """Dealt with elsewhere: called them, answered from another phone, or no reply needed."""
    _find(t, thread_id, last_id, now or now_ist())
    with db.connect() as conn:
        conn.execute("UPDATE inbox SET state = 'done' WHERE tenant_id = ? AND thread_id = ? AND id <= ?", (t.id, thread_id, last_id))
        conn.execute("UPDATE inbox_replies SET outcome = 'checked' WHERE tenant_id = ? AND thread_id = ? AND outcome = 'check'", (t.id, thread_id))


# ---------- learning from past chats ----------
def learn_from_chat(t: Tenant, text: str, us: str = "") -> dict:
    """Turn an exported chat into suggested answers. Nothing is used until the owner approves it."""
    pairs, senders = matching.past_pairs(text, us)
    if not pairs and senders and us not in senders:
        return {"senders": senders, "added": 0}
    if not pairs:
        raise ValueError("No questions and answers found. Use WhatsApp's Export chat file, or a CSV with question and answer columns.")
    added, skipped, now = 0, {"needs a person": 0, "personal or priced": 0, "not a general question": 0, "wording": 0}, int(time.time())
    with db.connect() as conn:
        for asked, said, customer in pairs:
            question = business.normalize(triage.redact(asked.split("\n")[-1], customer))
            answer = triage.redact(said, customer)
            if triage.route(asked):
                skipped["needs a person"] += 1
            elif not business.reusable(question):
                skipped["not a general question"] += 1
            elif "[" in answer or len(answer) > 600 or "₹" in answer or any(w in answer.casefold() for w in ("rs.", "rs ", "rupees")):
                skipped["personal or priced"] += 1
            elif len(answer) < 15 or compliance.blocked(answer, t.business_type):
                skipped["wording"] += 1
            else:
                added += conn.execute("INSERT OR IGNORE INTO answers (tenant, question, answer, updated) VALUES (?,?,?,?)",
                                      (t.id, question, answer, now)).rowcount
    return {"added": added, "skipped": {k: v for k, v in skipped.items() if v}}
