"""The owner's side of a shop's channels: the office asks them for a yes, listens to them, and sends the day's report.

Connecting is done by telegram_bots.py and kapso.py, the same code every kind of business uses. Online, Telegram sends
each update to this server. On a computer without a public https address `start` asks Telegram for them instead, so the
whole office also works from a laptop in the client's shop.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
from typing import Callable, Optional

from src import counter, kapso, office, onboarding, telegram_bots, tenancy
from src.telegram_bots import TelegramError
from src.tenancy import Tenant
from src.util import db, notify
from src.util.india import now_ist

log = logging.getLogger(__name__)
_stop = threading.Event()
_running: dict[str, threading.Thread] = {}
_customer: Optional[Callable[[Tenant, dict], None]] = None


# ---------- connecting ----------
def telegram_link(t: Tenant) -> str:
    """Opens the manager bot already knowing which shop this is."""
    onboarding.ensure(t)
    return telegram_bots.links(t)["start"]


def whatsapp_link(t: Tenant, lang: str = "hi") -> str:
    """Meta's own sign-up page for this shop. The owner scans a code with their WhatsApp Business app."""
    onboarding.ensure(t)
    return kapso.setup_link(t, lang)["url"]


def status(t: Tenant) -> dict:
    """What the office page may know. No tokens."""
    c = (counter.shop(t.id) or {}).get("channels") or {}
    online = kapso.address().startswith("https://")
    return {"telegram": {"ready": telegram_bots.enabled() and (online or bool(telegram_bots.watch)), "owner": bool(c.get("tg_owner")),
                         "bot": t.telegram_bot_username if t.telegram_bot_token else ""},
            "whatsapp": {"ready": kapso.enabled() and online, "online": online, "connected": t.whatsapp_ready(), "number": c.get("wa_number", "")}}


# ---------- telling the owner ----------
_WHY = {"order": "Naya order", "booking": "Nayi booking", "discount": "Discount maanga hai", "stock": "Stock pooch rahe hain", "question": "Iska jawab mujhe nahi pata", "urgent": "ZAROORI"}


def _write(chat, text: str, **more) -> None:
    try:
        telegram_bots.call(telegram_bots.manager_token(), "sendMessage", {"chat_id": chat, "text": text[:4000], **more})
    except TelegramError as exc:
        log.error("Manager bot message: %s", exc)


def _owner(t: Tenant) -> Optional[int]:
    """Where the owner reads Telegram, if they linked it. Nothing for a test chat."""
    if notify.owner_alerts_are_off() or not telegram_bots.enabled():
        return None
    return ((counter.shop(t.id) or {}).get("channels") or {}).get("tg_owner")


def tell(t: Tenant, text: str) -> None:
    """News for the owner: on Telegram if they linked it, else on their WhatsApp."""
    if owner := _owner(t):
        _write(owner, text)
    else:
        notify.notify_broker(text, t)


def tell_owner(t: Tenant, r: dict, text: str) -> None:
    """A customer needs the owner. The office page shows it as well."""
    ask, no = r["ask"], r["ask_no"]
    who = r.get("who") or "Customer"
    phone = (r.get("lead") or {}).get("phone") or ""
    said = f"\n\"{text}\"" if ask["kind"] == "booking" and text != ask.get("what") else ""
    line = f"#{no} {_WHY[ask['kind']]}\n{who}{' ' + phone if phone and phone[-4:] not in who else ''}: {ask.get('what') or text}{said}"[:900]
    yes_or_no = ask["kind"] in ("order", "booking")
    if not (owner := _owner(t)):
        notify.notify_broker(line + (f"\n\nReply: haan {no} / nahi {no}" if yes_or_no else f"\n\nReply: {no}: <jawab>"), t)
    elif yes_or_no:
        _write(owner, line, reply_markup={"inline_keyboard": [[{"text": "✅ Haan", "callback_data": f"y:{no}"}, {"text": "❌ Nahi", "callback_data": f"n:{no}"}]]})
    else:
        _write(owner, line + "\n\nIs message ka reply kijiye, main grahak ko bata dungi.", reply_markup={"force_reply": True})


# ---------- the owner answers ----------
def _shops() -> list[tuple[str, dict]]:
    with db.connect() as conn:
        return [(r["tenant_id"], json.loads(r["channels"])) for r in conn.execute("SELECT tenant_id, channels FROM shops ORDER BY created_at DESC")]


def _shop_of(user_id) -> Optional[Tenant]:
    """The shop this Telegram user runs; the one they linked last if they have several."""
    mine = sorted(((c.get("tg_linked", ""), tid) for tid, c in _shops() if user_id and c.get("tg_owner") == user_id), reverse=True)
    return tenancy.get(mine[0][1]) if mine else None


def on_manager(update: dict) -> None:
    """One update for the manager bot: the owner's button or words, or something telegram_bots knows (a code, a new bot)."""
    if press := update.get("callback_query"):
        return _pressed(press)
    msg = update.get("message") or {}
    setup = update.get("managed_bot") or msg.get("managed_bot_created") or (msg.get("text") or "").startswith("/start ob-")
    if not setup and (msg.get("chat") or {}).get("type") == "private" and (t := _shop_of((msg.get("from") or {}).get("id"))):
        return _wrote(t, msg)
    telegram_bots.on_manager_update(update)
    return None


def _pressed(press: dict) -> None:
    t, m, note = _shop_of(press["from"]["id"]), re.fullmatch(r"([yn]):(\d+)", press.get("data") or ""), "Done"
    if t and m:
        try:
            note = {"sent": "Customer told", "waiting": "Customer will see it in the chat", "failed": "Saved. Please call the customer"}[office.decide(t, int(m[2]), m[1] == "y")["delivery"]]
        except (ValueError, LookupError) as exc:
            note = str(exc)
    telegram_bots.call(telegram_bots.manager_token(), "answerCallbackQuery", {"callback_query_id": press["id"], "text": note[:190]})


def _wrote(t: Tenant, msg: dict) -> None:
    chat, text = msg["chat"]["id"], (msg.get("text") or "").strip()
    if not text:
        return _write(chat, "Likh kar bhejiye. Please type it.")
    asked = re.match(r"#(\d+)", (msg.get("reply_to_message") or {}).get("text") or "")
    try:
        if asked and not re.match(r"\s*(yes|no|haan|nahi|हां|हाँ|नहीं)\b", text, re.I):
            return _write(chat, "✅ " + office.decide(t, int(asked[1]), True, text)["reply"])
        return _write(chat, office.owner_says(t, f"{text.split()[0]} {asked[1]} {' '.join(text.split()[1:])}" if asked else text)["text"])
    except (ValueError, LookupError) as exc:
        return _write(chat, str(exc))


def evening_reports() -> None:
    """At 8 pm each linked owner gets the day in a few lines."""
    now = now_ist()
    if now.hour < 20 or not telegram_bots.enabled():
        return
    day = now.date().isoformat()
    for tid, c in _shops():
        if c.get("tg_owner") and c.get("reported") != day and (t := tenancy.get(tid)) and t.status == "active":
            counter.change(tid, lambda x: x.update(reported=day), "channels")
            _write(c["tg_owner"], "🌙 " + office.report(t))


# ---------- running ----------
def _poll(name: str, token: str, handle: Callable[[dict], None], allowed: list[str], still: Callable[[], bool]) -> None:
    """Ask Telegram for updates until stopped. `name` matches the webhook's, so an update that came both ways is handled once."""
    offset, wait = 0, 1.0
    while not _stop.is_set() and still():
        try:
            updates = telegram_bots.call(token, "getUpdates", {"offset": offset, "timeout": 25, "allowed_updates": allowed}, wait=40) or []
            wait = 1.0
        except TelegramError as exc:
            if exc.code in (401, 404):
                log.error("%s: Telegram no longer accepts this bot's token", name)
                return
            # 409: another computer or your online server is using this bot. It keeps the bot; use a second one for the laptop.
            log.warning("%s: %s", name, exc)
            _stop.wait(wait)
            wait = min(wait * 2, 60)
            continue
        for u in updates:
            offset = u["update_id"] + 1
            try:
                if db.claim_message(f"tg:{name}:{u['update_id']}"):
                    handle(u)
            except Exception:
                log.exception("%s: an update failed", name)


def _watch(tenant_id: str) -> None:
    """Ask Telegram for what this business's customers write, for as long as it keeps this bot."""
    t = tenancy.get(tenant_id)
    if not t or not t.telegram_bot_token:
        return
    token = t.telegram_bot_token
    key = f"{tenant_id}:{hashlib.sha256(token.encode()).hexdigest()[:8]}"
    if key in _running and _running[key].is_alive():
        return

    def handle(update: dict) -> None:
        now = tenancy.get(tenant_id)
        if now and now.status == "active" and _customer:
            _customer(now, update)
    current = lambda: (tenancy.get(tenant_id) or t).telegram_bot_token == token  # noqa: E731
    _running[key] = threading.Thread(target=_poll, args=(tenant_id, token, handle, ["message"], current), daemon=True, name=f"telegram-{tenant_id}")
    _running[key].start()


def _bots() -> list[Tenant]:
    return [t for t in tenancy.active() if t.telegram_bot_token]


def _arrange_webhooks() -> None:
    """Online: every bot sends its updates here, also after this server moved or a shop was set up on the laptop."""
    todo = [telegram_bots.setup_manager_webhook, *(lambda t=t: telegram_bots.point_here(t.id, t.telegram_bot_token) for t in _bots())]
    while todo and not _stop.is_set():
        failed = []
        for job in todo:
            try:
                job()
            except (TelegramError, kapso.KapsoError) as exc:
                log.error("Telegram webhook: %s", exc)
                if getattr(exc, "retry_after", None) is not None:
                    failed.append(job)
        todo = failed
        _stop.wait(60 if todo else 0)


def _every_minute() -> None:
    while not _stop.is_set():
        try:
            evening_reports()
        except Exception:
            log.exception("The evening reports failed")
        _stop.wait(60)


def start(on_customer: Callable[[Tenant, dict], None]) -> threading.Event:
    """Called once when the server starts, if the manager bot is set up. Set the returned event to stop."""
    global _customer
    _customer = on_customer
    _stop.clear()
    if kapso.address().startswith("https://"):
        telegram_bots.watch = None
        threading.Thread(target=_arrange_webhooks, daemon=True, name="telegram-webhooks").start()
    else:
        telegram_bots.watch = _watch
        for t in _bots():
            _watch(t.id)
        threading.Thread(target=_poll, args=("manager", telegram_bots.manager_token(), on_manager, ["message", "callback_query", "managed_bot"], lambda: True),
                         daemon=True, name="telegram-manager").start()
    threading.Thread(target=_every_minute, daemon=True, name="evening-reports").start()
    return _stop
