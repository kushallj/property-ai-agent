"""Missed call to WhatsApp: every caller the shop couldn't pick up gets a WhatsApp within seconds.

Small businesses miss a large share of calls while serving someone at the counter, and most callers don't try twice.
The phone system (Exotel, MyOperator, Knowlarity, Tata Smartflo, a call-tracking number on Google, or an Android
call-forwarding app) calls our webhook when a call is missed. We then:
  - skip numbers that opted out, and send at most one message per caller per day;
  - inside WhatsApp's 24-hour window (they wrote to us recently): send a normal message from the assistant;
  - outside it: send the approved utility template named in MISSED_CALL_TEMPLATE (WhatsApp only allows templates there);
  - either way tell the owner, so a person can call back. Without a template and outside the window, only the owner is told.

The caller then simply replies on WhatsApp and the assistant takes over.

A shop opened from /launch needs no phone system and no template: its owner gets each caller with a WhatsApp message
already written, sent from their own phone with one tap, and the office keeps the list until everyone is called back.

Each business gets its own secret webhook address (`webhook_url`), so one shop's phone system can't trigger another's.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
from datetime import datetime, timedelta
from typing import Optional
from urllib.parse import quote

from src import campaigns, counter, kapso
from src.tenancy import Tenant
from src.util import db
from src.util.india import now_ist, parse_ist
from src.util.notify import notify_broker, send_template, send_whatsapp

logger = logging.getLogger(__name__)
PHONE_FIELDS = ("caller", "from", "From", "CallFrom", "caller_number", "callerNumber", "customer_number", "customerNumber",
                "msisdn", "phone", "mobile", "caller_id", "CallerId", "source_number", "cli")
# The dialled leg's status says more than the whole call's: "CallStatus=completed, DialCallStatus=no-answer" was missed
STATUS_FIELDS = ("DialCallStatus", "DIALSTATUS", "dial_status", "status", "Status", "call_status", "CallStatus", "callStatus", "event")
ANSWERED = re.compile(r"(?i)(?<![a-z])(answered|answer|completed|connected|in[\s_-]?progress|success|ringing|initiated|queued)(?![a-z])")
DIAL_FIELDS = ("DialCallStatus", "DIALSTATUS", "dial_status")
MISSED = re.compile(r"(?i)(?<![a-z])(?:not|no|un)[\s_-]?(?:connected|completed|picked|reached|answer)|time[\s_-]?out|timed[\s_-]?out|no[\s_-]?answer|not[\s_-]?answered|unanswered|missed|busy|failed|cancel+ed|rejected|declined|abandon")


def _key() -> bytes:
    key = os.getenv("MISSED_CALL_SECRET") or os.getenv("ADMIN_API_KEY") or ""
    return key.encode()


def token(tenant_id: str) -> str:
    return hmac.new(_key(), f"missed-call:{tenant_id}".encode(), hashlib.sha256).hexdigest()[:24]


def token_ok(tenant_id: str, given: str) -> bool:
    return bool(_key()) and bool(given) and hmac.compare_digest(token(tenant_id), given)


def webhook_url(tenant_id: str, base: str = "") -> str:
    return f"{base or kapso.address() or 'https://<your-server>'}/missed-call/{tenant_id}?token={token(tenant_id)}"


def caller_from(payload: dict) -> Optional[str]:
    for f in PHONE_FIELDS:
        if payload.get(f):
            return campaigns.normalize_phone(str(payload[f]))
    return None


def was_missed(payload: dict) -> bool:
    """The dialled leg's status decides when it's there ("CallStatus=completed, DialCallStatus=no-answer" was missed).
    Otherwise a missed word in any status field means missed, an answered word means answered, and anything else,
    or no status at all (a missed-call number sends none), counts as missed."""
    dial = next((str(payload[f]) for f in DIAL_FIELDS if payload.get(f)), "")
    if dial:
        return bool(MISSED.search(dial)) or not ANSWERED.search(dial)
    statuses = [str(payload[f]) for f in STATUS_FIELDS if payload.get(f)]
    if any(MISSED.search(x) for x in statuses):
        return True
    return not any(ANSWERED.search(x) for x in statuses)


def _in_window(tenant_id: str, phone: str, now: datetime) -> bool:
    with db.connect() as conn:
        row = conn.execute("SELECT at FROM last_inbound WHERE tenant_id = ? AND phone = ?", (tenant_id, phone)).fetchone()
    return bool(row) and now - parse_ist(row[0]) < timedelta(hours=23, minutes=30)


def template() -> tuple[Optional[str], str]:
    raw = os.getenv("MISSED_CALL_TEMPLATE", "").strip()
    if not raw:
        return None, "en"
    name, _, lang = raw.partition(":")
    return name.strip(), (lang.strip() or "en")


# ---------- a shop's words ----------
_SORRY = {"en": "Hello! This is {me} from {firm}. Sorry we missed your call. Tell me here what you need and I'll answer right away.",
          "hinglish": "Namaste! {firm} se {me}. Aapka call nahi utha paye, maaf kijiye. Yahin likh dijiye kya chahiye, turant jawab milega.",
          "hi": "नमस्ते! {firm} से {me}। आपका कॉल नहीं उठा पाए, माफ कीजिए। यहीं लिख दीजिए क्या चाहिए, तुरंत जवाब मिलेगा।"}


def reply_link(t: Tenant, phone: str) -> str:
    """Opens the owner's own WhatsApp with the message to this caller already written. Online it carries the shop's chat link."""
    s = counter.shop(t.id)
    online = kapso.address() if kapso.address().startswith("https://") else ""
    text = (f"Namaste! {t.name} se. Aapka call nahi utha paye, maaf kijiye. Bataiye, kya chahiye?"
            + (f"\nTurant daam aur order ke liye: {online}/try/{s['code']}" if s and online else ""))
    return f"https://wa.me/{phone}?text={quote(text)}"


def _message(t: Tenant, phone: str) -> str:
    """What a caller who wrote to us today gets. A shop's goes into the chat its office shows."""
    if not counter.shop(t.id):
        return (f"Namaste! Sorry we missed your call to {t.name}. I'm {t.assistant_name}, how can I help? "
                f"You can type here in Hindi or English, and we'll call you back if you prefer.")
    with db.connect() as conn:
        lang = counter.thread(conn, t.id, f"{t.id}:wa-{phone}")["memory"].get("lang")
    return _SORRY.get(lang, _SORRY["hinglish"]).format(firm=t.name, me=t.assistant_name or "Riya")


def _tell_owner(t: Tenant, phone: str, outcome: str, text: str) -> None:
    sent = outcome in ("messaged", "template")
    if not counter.shop(t.id):
        said = {"messaged": "I've sent them a WhatsApp.", "template": "I've sent them a WhatsApp.",
                "failed": "WhatsApp didn't accept the message, so please call them back.",
                "owner_only": "Please call them back (set MISSED_CALL_TEMPLATE to message them automatically)."}[outcome]
        notify_broker(f"Missed call from +{phone}. {said}", t)
        return
    from src import channels  # it knows office.py, which reads this file
    with db.connect() as conn:
        counter.event(conn, t.id, "calls", "missed", f"…{phone[-4:]}", f"{t.id}:wa-{phone}", int(sent))
        if outcome == "messaged":
            counter.write(conn, t.id, f"{t.id}:wa-{phone}", "shop", text)
    channels.tell(t, f"📞 Missed call: +{phone}\n" + ("Maine unhe WhatsApp bhej diya hai." if sent else f"Ek tap mein WhatsApp bhejiye: {reply_link(t, phone)}"))


# ---------- a missed call ----------
def handle(t: Tenant, payload: dict, now: Optional[datetime] = None) -> dict:
    now = now or now_ist()
    phone = caller_from(payload)
    if not phone:
        return {"outcome": "ignored", "why": "No caller number in the request"}
    if not was_missed(payload):
        return {"outcome": "ignored", "why": "The call was answered"}
    if campaigns.is_opted_out(phone, t.id):
        return {"outcome": "skipped", "why": "This caller asked for no messages"}
    day = now.date().isoformat()
    with db.connect() as conn:
        fresh = conn.execute("INSERT OR IGNORE INTO missed_calls (tenant_id, phone, day, outcome, at) VALUES (?,?,?,?,?)",
                             (t.id, phone, day, "pending", now.isoformat(timespec="seconds"))).rowcount
    if not fresh:
        return {"outcome": "skipped", "why": "Already messaged this caller today"}
    template_name, lang = template()
    text = ""
    if _in_window(t.id, phone, now):
        text = _message(t, phone)
        outcome = "messaged" if send_whatsapp(phone, text, t) else "failed"
    elif template_name:
        ok, _mid, _code, err = send_template(phone, template_name, lang, [t.name], tenant=t)
        outcome = "template" if ok else "failed"
        if not ok:
            logger.error("Missed-call template for %s failed: %s", t.id, err)
    else:
        outcome = "owner_only"
    if outcome == "template":
        db.add_usage(t.id, "template_messages")
    with db.connect() as conn:
        conn.execute("UPDATE missed_calls SET outcome = ? WHERE tenant_id = ? AND phone = ? AND day = ?", (outcome, t.id, phone, day))
    _tell_owner(t, phone, outcome, text)
    return {"outcome": outcome, "phone": "+" + phone}


def today(tenant_id: str, now: Optional[datetime] = None) -> dict:
    day = (now or now_ist()).date().isoformat()
    with db.connect() as conn:
        rows = conn.execute("SELECT outcome, count(*) FROM missed_calls WHERE tenant_id = ? AND day = ? GROUP BY outcome", (tenant_id, day)).fetchall()
    counts = {r[0]: r[1] for r in rows}
    missed, messaged, called = sum(counts.values()), counts.get("messaged", 0) + counts.get("template", 0), counts.get("called", 0)
    return {"missed": missed, "messaged": messaged, "called": called, "waiting": missed - messaged - called}


def waiting(t: Tenant, now: Optional[datetime] = None) -> list[dict]:
    """Callers of the last two days nobody has answered yet: not messaged, not called back, and they haven't written since."""
    since = ((now or now_ist()) - timedelta(days=1)).date().isoformat()
    with db.connect() as conn:
        rows = conn.execute("""SELECT id, phone, at FROM missed_calls m WHERE tenant_id = ? AND day >= ? AND outcome IN ('owner_only', 'failed', 'pending')
            AND NOT EXISTS (SELECT 1 FROM last_inbound l WHERE l.tenant_id = m.tenant_id AND l.phone = m.phone AND l.at > m.at)
            AND NOT EXISTS (SELECT 1 FROM missed_calls n WHERE n.tenant_id = m.tenant_id AND n.phone = m.phone AND n.day > m.day)
            ORDER BY id DESC LIMIT 40""", (t.id, since)).fetchall()
    return [{"id": r["id"], "phone": "+" + r["phone"], "at": r["at"], "link": reply_link(t, r["phone"])} for r in rows]


def done(tenant_id: str, call_id: int) -> None:
    """The owner called them back, or wrote to them."""
    with db.connect() as conn:
        conn.execute("UPDATE missed_calls SET outcome = 'called' WHERE tenant_id = ? AND id = ? AND outcome IN ('owner_only', 'failed', 'pending')", (tenant_id, call_id))
