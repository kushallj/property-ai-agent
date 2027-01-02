"""The team view at /team, for property, garments, jewellery and building materials: each agent at its desk, what it did
today, and what waits for the owner. A shop opened from /launch has its own office in office.py.

The same idea as the office map in AI Business OS, written fresh for this repo. It only reads, names no customers and
quotes no messages. A desk whose source can't be read says so instead of showing zero.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from typing import Callable, Optional

from src import business, missed_calls, onboarding, payments, services
from src.tenancy import Tenant
from src.util import db
from src.util.india import now_ist

logger = logging.getLogger(__name__)
# Minutes a person would spend on each piece of work. Shown as an estimate, with these numbers.
MINUTES = {"reply": 3, "missed": 4, "reminder": 5, "lead": 6, "visit": 10}


def _one(sql: str, *args) -> int:
    with db.connect() as conn:
        return int(conn.execute(sql, args).fetchone()[0] or 0)


def _desk(agent: dict, count: Optional[int], line_en: str, line_hi: str, waiting: int = 0, off: str = "") -> dict:
    state = "off" if off else "waiting" if waiting else "working" if count else "idle"
    return {**agent, "state": state, "today": count, "waiting": waiting, "line_en": off or line_en, "line_hi": off or line_hi}


def view(t: Tenant, now: Optional[datetime] = None) -> dict:
    now = now or now_ist()
    day = now.date().isoformat()
    unread: list[str] = []

    def read(name: str, fn: Callable[[], int]) -> Optional[int]:
        try:
            return fn()
        except Exception:
            logger.exception("Office: could not read %s for %s", name, t.id)
            unread.append(name)
            return None

    replies = read("Replies", lambda: _one("SELECT count(*) FROM turn_traces WHERE tenant_id=? AND substr(created_at,1,10)=? "
                                           "AND thread_id NOT LIKE '%:dash-%'", t.id, day))
    waiting = read("Messages", lambda: _one("SELECT count(*) FROM inbox WHERE tenant_id=? AND state='open'", t.id)) or 0
    leads = read("Leads", lambda: _one("SELECT count(*) FROM leads WHERE tenant_id=? AND substr(created_at,1,10)=? AND thread_id NOT LIKE '%:dash-%'", t.id, day))
    hot = read("Hot leads", lambda: _one("SELECT count(*) FROM leads WHERE tenant_id=? AND band='Hot' AND substr(updated_at,1,10)=? AND thread_id NOT LIKE '%:dash-%'", t.id, day)) or 0
    visits = read("Visits", lambda: _one("SELECT count(*) FROM appointments WHERE tenant_id=? AND substr(created_at,1,10)=? AND thread_id NOT LIKE '%:dash-%'", t.id, day))
    approvals = read("Approvals", lambda: _one("SELECT count(*) FROM approvals WHERE tenant_id=? AND status='pending' AND thread_id NOT LIKE '%:dash-%'", t.id)) or 0
    calls = read("Missed calls", lambda: missed_calls.today(t.id, now)["messaged"])
    missed_total = read("Missed calls", lambda: missed_calls.today(t.id, now)["missed"]) or 0
    callbacks = read("Missed calls", lambda: missed_calls.today(t.id, now)["waiting"]) or 0  # nobody could message them: the owner calls back
    sent = read("Campaigns", lambda: _one("SELECT count(*) FROM campaign_recipients r JOIN campaigns c ON c.id=r.campaign_id "
                                          "WHERE c.tenant_id=? AND substr(r.sent_at,1,10)=?", t.id, day))
    running = read("Campaigns", lambda: _one("SELECT count(*) FROM campaigns WHERE tenant_id=? AND status='running'", t.id)) or 0
    due = read("Payments", lambda: len([c for c in payments.customers(t.id, now.date()) if c["act"]]))
    materials = read("Rates", lambda: _one("SELECT count(*) FROM materials WHERE tenant=?", t.id))
    answers = read("Saved replies", lambda: _one("SELECT count(*) FROM answers WHERE tenant=? AND approved=1 AND updated>?",
                                                 t.id, int(time.time()) - business.APPROVAL_DAYS * 86400))

    no_wa = "" if t.whatsapp_ready() or t.telegram_bot_token else "Waiting for WhatsApp or Telegram to be connected"
    desks = []
    for a in onboarding.team(t.business_type):
        k = a["key"]
        if k == "reception":
            desks.append(_desk(a, replies, f"{replies or 0} replies today, {answers or 0} saved answers ready",
                               f"आज {replies or 0} जवाब, {answers or 0} पक्के जवाब तैयार", waiting, no_wa))
        elif k == "leads":
            desks.append(_desk(a, leads, f"{leads or 0} new leads today, {hot} hot", f"आज {leads or 0} नई लीड, {hot} हॉट"))
        elif k == "visits":
            desks.append(_desk(a, visits, f"{visits or 0} visits booked today", f"आज {visits or 0} विज़िट बुक", approvals))
        elif k == "missed_calls":
            desks.append(_desk(a, calls, f"{calls or 0} of {missed_total} missed callers messaged", f"{missed_total} मिस्ड कॉल में से {calls or 0} को मैसेज",
                               callbacks))
        elif k == "campaigns":
            desks.append(_desk(a, sent, f"{sent or 0} sent today, {running} campaign{'s' if running != 1 else ''} running",
                               f"आज {sent or 0} भेजे, {running} कैंपेन चालू"))
        elif k == "accounts":
            desks.append(_desk(a, due, f"{due or 0} payment reminders to send", f"{due or 0} पेमेंट रिमाइंडर भेजने हैं", due or 0))
        elif k == "quotes":
            desks.append(_desk(a, materials, f"{materials or 0} rates published", f"{materials or 0} रेट तैयार"))
        elif k in ("catalogue", "kyc"):  # their answers are counted at reception; this desk only says whether it can work
            on = "" if services.enabled() else "Waiting for the catalogue service to be switched on"
            desks.append(_desk(a, None, "Ready for customers", "ग्राहकों के लिए तैयार", off=on or no_wa))
        elif k == "manager":
            desks.append(_desk(a, None, "Your brief arrives at 8:30 AM", "आपकी रिपोर्ट सुबह 8:30 बजे"))
    minutes = ((replies or 0) * MINUTES["reply"] + (calls or 0) * MINUTES["missed"] + (leads or 0) * MINUTES["lead"]
               + (visits or 0) * MINUTES["visit"])
    return {"business": t.name, "trade": t.business_type, "assistant": t.assistant_name, "date": now.strftime("%a %d %b"),
            "desks": desks, "feed": feed(t), "minutes_saved": minutes, "minutes_per": MINUTES,
            "needs_you": waiting + approvals + (due or 0) + callbacks, "unread": sorted(set(unread)),
            "channels": {"whatsapp": t.whatsapp_ready(), "telegram": bool(t.telegram_bot_token),
                         "telegram_bot": t.telegram_bot_username}}


def feed(t: Tenant, limit: int = 14) -> list[dict]:
    """The newest work, as 'who did what, when', without customer names or messages."""
    out = []
    try:
        with db.connect() as conn:
            for r in conn.execute("SELECT thread_id, steps, created_at FROM turn_traces WHERE tenant_id=? AND thread_id NOT LIKE '%:dash-%' "
                                  "ORDER BY id DESC LIMIT ?", (t.id, limit)):
                steps = json.loads(r["steps"] or "[]")
                outcome = (steps[-1] if steps else {}).get("outcome", "")
                handed = outcome in ("handed_over", "needs_human")
                channel = "Telegram" if ":tg-" in r["thread_id"] else "WhatsApp" if ":wa-" in r["thread_id"] else "chat"
                out.append({"at": r["created_at"], "desk": "reception",
                            "en": f"Passed a {channel} customer to you" if handed else f"Answered a {channel} customer",
                            "hi": f"{channel} ग्राहक को आपके पास भेजा" if handed else f"{channel} ग्राहक को जवाब दिया"})
            for r in conn.execute("SELECT outcome, at FROM missed_calls WHERE tenant_id=? ORDER BY id DESC LIMIT ?", (t.id, limit)):
                sent = r["outcome"] in ("messaged", "template")
                out.append({"at": r["at"], "desk": "missed_calls",
                            "en": "WhatsApped a missed caller" if sent else "Asked you to call back a missed caller",
                            "hi": "मिस्ड कॉल वाले को WhatsApp भेजा" if sent else "मिस्ड कॉल वाले को कॉल करने को कहा"})
            for r in conn.execute("SELECT band, updated_at FROM leads WHERE tenant_id=? ORDER BY updated_at DESC LIMIT ?", (t.id, limit)):
                if r["band"]:
                    out.append({"at": r["updated_at"], "desk": "leads", "en": f"Scored a lead: {r['band']}", "hi": f"लीड को नंबर दिए: {r['band']}"})
    except Exception:
        logger.exception("Office feed failed for %s", t.id)
    out.sort(key=lambda e: e["at"] or "", reverse=True)
    return out[:limit]
