"""The owner's day on one page: what waits for them, most urgent first, and what changed yesterday.

It only reads. A source that can't be read is listed as unread, so a missing number is never mistaken for zero, and a
number is only called unusual when luck is an unlikely reason. It names no customers and quotes no messages.
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta
from typing import Callable, Optional

from src import business, inbox, payments, services
from src.tenancy import Tenant
from src.util import db
from src.util.india import now_ist

logger = logging.getLogger(__name__)
LEVELS = ("now", "today", "soon")
MIN_DECISIONS = 20  # fewer than this says little

# label, does it apply to every business?, is more of it good?, SQL giving (day, count). Times are stored in IST.
_NUMBERS = (
    ("New leads", False, True, "SELECT substr(created_at,1,10) d, count(*) FROM leads WHERE tenant_id=? AND d BETWEEN ? AND ? GROUP BY d"),
    ("Visits booked", False, True, "SELECT substr(created_at,1,10) d, count(*) FROM appointments WHERE tenant_id=? AND d BETWEEN ? AND ? AND thread_id NOT LIKE '%:dash-%' GROUP BY d"),
    ("Messages that needed you", True, False, "SELECT substr(received_at,1,10) d, count(*) FROM inbox WHERE tenant_id=? AND d BETWEEN ? AND ? GROUP BY d"),
    ("Campaign replies", True, True, "SELECT substr(r.replied_at,1,10) d, count(*) FROM campaign_recipients r JOIN campaigns c ON c.id=r.campaign_id "
                                     "WHERE c.tenant_id=? AND d BETWEEN ? AND ? GROUP BY d"),
    ("Opt-outs", True, False, "SELECT substr(at,1,10) d, count(*) FROM consent_events WHERE kind='opt_out' AND tenant_id=? AND d BETWEEN ? AND ? GROUP BY d"),
)


def luck(seen: int, usual: float) -> float:
    """Chance of a count at least this far from usual, in the direction it moved, by luck alone (Poisson)."""
    if usual <= 0:
        return 1.0
    term = below = math.exp(-usual)
    for k in range(1, seen + 1):
        term *= usual / k
        below += term
    return min(1.0, max(0.0, below if seen < usual else 1 - below + term))


def _numbers(t: Tenant, now: datetime, unread: list) -> list[dict]:
    day = now.date() - timedelta(days=1)
    out = []
    for label, everyone, more_is_good, sql in _NUMBERS:
        if not everyone and t.business_type != "real_estate":
            continue
        try:
            with db.connect() as conn:
                days = dict(tuple(r) for r in conn.execute(sql, (t.id, (day - timedelta(days=7)).isoformat(), day.isoformat())))
        except Exception:
            logger.exception("Could not read %s for %s", label, t.id)
            unread.append(label)
            continue
        value = days.get(day.isoformat(), 0)
        usual = sum(days.get((day - timedelta(days=i)).isoformat(), 0) for i in range(1, 8)) / 7
        signal = ""
        if max(usual, value) >= 4 and luck(value, max(usual, 0.5)) < 0.01:
            signal = "good" if (value > usual) == more_is_good else "bad"
        out.append({"label": label, "yesterday": value, "usual": round(usual, 1), "signal": signal})
    return out


def _messages(t: Tenant, now: datetime) -> list[tuple]:
    chats = inbox.conversations(t, now)
    unsure = [c for c in chats if c["uncertain"]]
    urgent = [c for c in chats if c["urgent"] and not c["uncertain"]]
    rest = [c for c in chats if not c["urgent"] and not c["uncertain"]]
    return [("now", len(unsure), "Replies that may or may not have been sent", "Check WhatsApp, then mark them. They are never sent twice.", unsure),
            ("now", len(urgent), "Messages that can't wait", "Complaints, fraud, money disputes, or a reply window about to close.", urgent),
            ("today", len(rest), "Messages to answer", "The assistant wasn't sure, so it asked you.", rest)]


def _scalar(sql: str, *args) -> tuple:
    with db.connect() as conn:
        return tuple(conn.execute(sql, args).fetchone())


def _waiting(t: Tenant, now: datetime, unread: list) -> list[dict]:
    out = []

    def source(name: str, panel: str, read: Callable[[], list[tuple]]) -> None:
        try:
            for level, count, title, why, since in read():
                if count:
                    if isinstance(since, list):
                        since = min(c["since"] for c in since)
                    out.append({"level": level, "count": count, "title": title, "why": why, "since": since, "panel": panel})
        except Exception:
            logger.exception("Could not read %s for %s", name, t.id)
            unread.append(name)

    fortnight = (now - timedelta(days=14)).isoformat(timespec="seconds")
    source("Messages", "messages", lambda: _messages(t, now))
    if t.business_type == "real_estate":
        source("Visit requests", "leads", lambda: [("now", *_two(
            _scalar("SELECT count(*), min(created_at) FROM approvals WHERE tenant_id=? AND status='pending' AND thread_id NOT LIKE '%:dash-%'", t.id),
            "Visit requests to approve", "The customer is waiting for a yes or no."))])
        source("Hot leads", "leads", lambda: [("today", *_hot(t, fortnight))])
    source("Campaigns", "", lambda: [
        ("now", *_two(_scalar("SELECT count(*), min(created_at) FROM campaigns WHERE tenant_id=? AND status='paused' AND note LIKE 'Paused by Meta%'", t.id),
                      "Campaigns stopped by WhatsApp", "Fix the template or token, then resume.")),
        ("today", *_two(_scalar("SELECT count(*), min(r.next_attempt_at) FROM campaign_recipients r JOIN campaigns c ON c.id=r.campaign_id "
                                "WHERE c.tenant_id=? AND r.error LIKE 'Delivery uncertain%' AND r.next_attempt_at>=?", t.id, (now - timedelta(days=7)).isoformat()),
                        "Campaign messages that may or may not have arrived", "Check before you send to these people again."))])
    source("Payments", "payments", lambda: _payments(t, now))
    source("Saved replies", "answers", lambda: [("soon", *_two(
        _scalar("SELECT count(*), NULL FROM answers WHERE tenant=? AND approved=0 AND seen>=3", t.id),
        "Repeated questions with an answer to approve", "Approve once, and the assistant answers the same way every time.")),
        ("soon", *_two(_scalar("SELECT count(*), NULL FROM answers WHERE tenant=? AND approved=1 AND updated<=?", t.id,
                               int(now.timestamp()) - business.APPROVAL_DAYS * 86400),
                       "Saved answers to check again",
                       f"They're {business.APPROVAL_DAYS} days old, so the assistant stopped using them. Approve them again if they still hold."))])
    if t.uses_services and services.enabled():  # a shop set up before the services are switched on has no task list yet
        source("Tasks", "", lambda: _tasks(t))
    out.sort(key=lambda w: (LEVELS.index(w["level"]), w["since"] or "~"))
    return out


def _two(row: tuple, title: str, why: str) -> tuple:
    return row[0], title, why, row[1]


def _hot(t: Tenant, since: str) -> tuple:
    return _two(_scalar("""SELECT count(*), min(updated_at) FROM leads l WHERE tenant_id=? AND band='Hot' AND outcome IS NULL AND updated_at>=? AND thread_id NOT LIKE '%:dash-%'
        AND NOT EXISTS(SELECT 1 FROM appointments a WHERE a.thread_id=l.thread_id AND a.status='confirmed')
        AND NOT EXISTS(SELECT 1 FROM approvals p WHERE p.thread_id=l.thread_id AND p.status='pending')""", t.id, since),
        "Hot leads without a visit", "Call them, then mark each one good or not a fit.")


def _payments(t: Tenant, now: datetime) -> list[tuple]:
    todo = [c for c in payments.customers(t.id, now.date()) if c["act"]]
    calls = [c for c in todo if c["stage"] == "Call them"]
    owed = payments.rupees(sum(c["overdue"] for c in todo))
    new = _scalar("SELECT count(*), min(day) FROM bank_credits WHERE tenant_id=? AND state='new'", t.id)
    return [("today", len(calls), "Customers to call about payment", "Over 30 days late, or a promise was broken.", None),
            ("today", len(todo) - len(calls), "Payment reminders to send", f"{owed} is overdue in all.", None),
            ("soon", *_two(new, "Bank credits to match", "Confirm which invoice each one paid."))]


def _tasks(t: Tenant) -> list[tuple]:
    plan = services.call("work", "GET", f"/v1/{t.id}/plan")
    return [("today", len(plan["overdue"]), "Overdue tasks", "They are in Today's plan below.", None),
            ("soon", len(plan["today"]), "Tasks due today", "They are in Today's plan below.", None)]


def _agreement(t: Tenant, unread: list) -> list[dict]:
    """How often the owner accepts the assistant's work, judged by the cautious end of the range (Wilson)."""
    out = []
    for what, sql in (("Visit requests", "SELECT sum(status='approved'), 0, sum(status='declined') FROM approvals WHERE tenant_id=?"),
                      ("Suggested replies", "SELECT sum(how='as_suggested'), sum(how='edited'), sum(how='own') FROM inbox_replies "
                                            "WHERE suggested=1 AND outcome='sent' AND tenant_id=?")):
        try:
            yes, changed, no = (int(x or 0) for x in _scalar(sql, t.id))
        except Exception:
            unread.append(what)
            continue
        n = yes + changed + no
        if not n:
            continue
        if n < MIN_DECISIONS:
            advice = f"Too early to say. {MIN_DECISIONS - n} more decisions needed."
        else:
            p, z = yes / n, 1.2816
            low = (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)
            advice = "You nearly always agree." if low >= 0.9 else "Usually right." if low >= 0.7 else "Often changed or refused. Review its instructions."
        out.append({"what": what, "accepted": yes, "changed": changed, "refused": no, "advice": advice})
    return out


def brief(t: Tenant, now: Optional[datetime] = None) -> dict:
    now = now or now_ist()
    unread: list[str] = []
    return {"date": now.strftime("%a %d %b"), "waiting": _waiting(t, now, unread), "numbers": _numbers(t, now, unread),
            "agreement": _agreement(t, unread), "unread": sorted(set(unread))}


def lines(t: Tenant, now: Optional[datetime] = None, limit: int = 6) -> list[str]:
    """The waiting list as text, for the morning WhatsApp message, which lists leads and visits itself."""
    unread: list[str] = []
    found = [w for w in _waiting(t, now or now_ist(), unread) if w["panel"] != "leads"]
    out = [f"• {w['count']} · {w['title']}" for w in found if w["level"] != "soon"][:limit]
    if unread:
        out.append("• Couldn't read: " + ", ".join(sorted(set(unread))))
    return out
