"""Connects a shop to Telegram and WhatsApp without anyone copying a key in the client's office.

Telegram: one manager bot (OFFICE_BOT_TOKEN) belongs to the platform. The owner opens a link, taps one button, and
Telegram creates the shop's own bot and hands its token to the manager bot. It uses long polling, so it also works from
a laptop with no public address.

WhatsApp: Kapso (KAPSO_API_KEY) hosts Meta's sign-up page on its own approved Meta app. The owner opens a link and scans
a code from their WhatsApp Business app. They keep their number and keep using the app.

Tokens stay in the database and are never logged or sent to a page.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
from datetime import timedelta
from typing import Callable, Optional

import httpx

from src import counter, office, tenancy
from src.tenancy import Tenant
from src.util import db
from src.util.india import now_ist
from src.util.notify import KAPSO, notify_broker

log = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs full addresses, and Telegram puts the token in the address

LINK_MINUTES = 60
Handler = Callable[[Tenant, str, str, dict], dict]
_handle: Optional[Handler] = None
_stop = threading.Event()
_running: dict[str, threading.Thread] = {}
_manager: dict = {}


class ChannelError(RuntimeError):
    """Why a channel couldn't be connected, in words the owner can use."""


def public_url() -> str:
    return (os.getenv("PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").rstrip("/")


# ---------- Telegram ----------
def telegram(token: str, method: str, wait: float = 15, **params):
    try:
        r = httpx.post(f"https://api.telegram.org/bot{token}/{method}", json=params, timeout=wait)
        data = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ChannelError(f"Telegram didn't answer ({type(exc).__name__}).") from None  # the original message holds the token
    if not data.get("ok"):
        error = ChannelError(f"Telegram said: {data.get('description', 'unknown error')}")
        error.code = data.get("error_code")
        raise error
    return data["result"]


def manager() -> dict:
    """The platform's manager bot, or {} when it isn't set up or can't be reached."""
    token = os.getenv("OFFICE_BOT_TOKEN")
    if not token:
        return {}
    if not _manager:
        try:
            me = telegram(token, "getMe")
            if not me.get("can_manage_bots"):
                telegram(token, "setMySettings", can_manage_bots=True)
            _manager.update(username=me["username"])
        except ChannelError as exc:
            log.error("Manager bot: %s", exc)
            return {}
    return _manager


def telegram_link(t: Tenant) -> str:
    """Opens the manager bot already knowing which shop this is. Works once, for an hour."""
    bot = manager()
    if not bot:
        raise ChannelError("Telegram isn't set up on this server yet. Add OFFICE_BOT_TOKEN to the server settings.")
    code = secrets.token_urlsafe(18)
    until = (now_ist() + timedelta(minutes=LINK_MINUTES)).isoformat(timespec="seconds")
    counter.change(t.id, lambda c: c.update(tg_code=hashlib.sha256(code.encode()).hexdigest(), tg_code_until=until), "channels")
    return f"https://t.me/{bot['username']}?start={code}"


def _shops() -> list[tuple[str, dict]]:
    with db.connect() as conn:
        return [(r["tenant_id"], json.loads(r["channels"])) for r in conn.execute("SELECT tenant_id, channels FROM shops ORDER BY created_at DESC")]


def _shop_of(user_id) -> Optional[Tenant]:
    """The shop this Telegram user runs; the one they linked last if they have several."""
    mine = sorted(((c.get("tg_linked", ""), tid) for tid, c in _shops() if c.get("tg_owner") == user_id), reverse=True)
    return tenancy.get(mine[0][1]) if mine else None


def _tell(chat, text: str, **more) -> None:
    try:
        telegram(os.environ["OFFICE_BOT_TOKEN"], "sendMessage", chat_id=chat, text=text[:4000], **more)
    except ChannelError as exc:
        log.error("Manager bot message: %s", exc)


def on_manager(update: dict) -> None:
    """One update for the manager bot: linking, the new bot, a button, or the owner talking to their office."""
    if made := update.get("managed_bot"):
        return _new_bot(made["user"]["id"], made["bot"])
    if press := update.get("callback_query"):
        t = _shop_of(press["from"]["id"])
        m = re.fullmatch(r"([yn]):(\d+)", press.get("data") or "")
        note = "Done"
        if t and m:
            try:
                note = {"sent": "Customer told", "waiting": "Customer will see it in the chat", "failed": "Saved. Please call the customer"}[office.decide(t, int(m[2]), m[1] == "y")["delivery"]]
            except (ValueError, LookupError) as exc:
                note = str(exc)
        telegram(os.environ["OFFICE_BOT_TOKEN"], "answerCallbackQuery", callback_query_id=press["id"], text=note[:190])
        return None
    msg = update.get("message") or {}
    chat, user, text = msg.get("chat") or {}, msg.get("from") or {}, (msg.get("text") or "").strip()
    if chat.get("type") != "private":
        return None
    if made := msg.get("managed_bot_created"):
        return _new_bot(user["id"], made["bot"])
    if text.startswith("/start "):
        given = hashlib.sha256(text.split(None, 1)[1].encode()).hexdigest()
        now = now_ist().isoformat(timespec="seconds")
        tid = next((tid for tid, c in _shops() if c.get("tg_code") and hmac.compare_digest(c["tg_code"], given) and c.get("tg_code_until", "") > now), None)
        t = tenancy.get(tid) if tid else None
        if not t or t.status != "active":
            return _tell(chat["id"], "This link has expired. Make a new one from your office page.\nYeh link purana ho gaya. Office page se naya link banaiye.")

        def link(c: dict) -> None:
            c.pop("tg_code", None)
            c.update(tg_owner=user["id"], tg_linked=now)
        counter.change(t.id, link, "channels")
        base = re.sub(r"[^a-z0-9]", "", t.name.lower())[:18] or "shop"
        button = {"text": "🏪 Create my shop's bot / Bot banaiye", "request_managed_bot": {"request_id": 1, "suggested_name": t.name[:60], "suggested_username": f"{base}_{secrets.token_hex(2)}_bot"}}
        return _tell(chat["id"], f"Namaste! {t.name} ka office ab yahan bhi hai.\n\n1. Neeche wala button dabaiye, aapki dukaan ka apna bot ban jayega.\n2. Jab bhi aapka haan chahiye hoga, yahin poochunga.\n"
                     "3. Yahin likh kar office chalaiye: \"atta 45 rupaye\", \"chini khatam\", \"Ramesh ke 5000 baaki\", \"hisaab\".",
                     reply_markup={"keyboard": [[button]], "resize_keyboard": True, "one_time_keyboard": True})
    t = _shop_of(user.get("id"))
    if not t:
        return _tell(chat["id"], "Open your shop's office page and tap \"Connect Telegram\" first.\nPehle apne office page par \"Telegram jodiye\" dabaiye.")
    if not text:
        return _tell(chat["id"], "Likh kar bhejiye. Please type it.")
    asked = re.match(r"#(\d+)", (msg.get("reply_to_message") or {}).get("text") or "")
    try:
        if asked and not re.match(r"\s*(yes|no|haan|nahi|हां|हाँ|नहीं)\b", text, re.I):
            r = office.decide(t, int(asked[1]), True, text)
            return _tell(chat["id"], "✅ " + r["reply"])
        return _tell(chat["id"], office.owner_says(t, f"{text.split()[0]} {asked[1]} {' '.join(text.split()[1:])}" if asked else text)["text"])
    except (ValueError, LookupError) as exc:
        return _tell(chat["id"], str(exc))


def _new_bot(user_id, bot: dict) -> None:
    t = _shop_of(user_id)
    if not t:
        return
    token = telegram(os.environ["OFFICE_BOT_TOKEN"], "getManagedBotToken", user_id=bot["id"])
    known = counter.shop(t.id)["channels"].get("tg_bot") or {}
    counter.change(t.id, lambda c: c.update(tg_bot={"id": bot["id"], "username": bot.get("username", ""), "token": token}), "channels")
    _watch_shop(t.id, token)
    if known.get("id") != bot["id"]:
        _tell(user_id, f"🎉 {t.name} ka bot taiyaar hai: https://t.me/{bot.get('username', '')}\nYeh link grahakon ko bhejiye. Riya jawab degi, aur zaroori baat aapse poochegi.")


def telegram_send(tenant_id: str, chat: str, text: str) -> bool:
    bot = ((counter.shop(tenant_id) or {}).get("channels") or {}).get("tg_bot")
    if not bot:
        return False
    try:
        telegram(bot["token"], "sendMessage", chat_id=int(chat), text=text[:4000])
        return True
    except ChannelError as exc:
        log.error("Shop bot for %s: %s", tenant_id, exc)
        return False


office.telegram_send = telegram_send


def on_shop(tenant_id: str, update: dict) -> None:
    """A customer wrote to the shop's own bot."""
    msg = update.get("message") or {}
    chat, who, text = msg.get("chat") or {}, msg.get("from") or {}, (msg.get("text") or "").strip()
    t = tenancy.get(tenant_id)
    if not t or t.status != "active" or chat.get("type") != "private" or who.get("is_bot") or not _handle:
        return
    if not text:
        telegram_send(tenant_id, str(chat["id"]), "Abhi main sirf likhe hue message padh sakti hoon. Please type your question.")
        return
    r = _handle(t, f"{t.id}:tg-{chat['id']}", "namaste" if text.startswith("/start") else text[:1000], {"name": who.get("first_name") or "", "source": "Telegram"})
    if r.get("reply"):
        telegram_send(tenant_id, str(chat["id"]), r["reply"])


def _poll(name: str, token: str, handle: Callable[[dict], None], allowed: list[str], still: Callable[[], bool]) -> None:
    offset, wait = 0, 1.0
    while not _stop.is_set() and still():
        try:
            updates = telegram(token, "getUpdates", wait=40, offset=offset, timeout=25, allowed_updates=allowed)
            wait = 1.0
        except ChannelError as exc:
            if getattr(exc, "code", None) in (401, 404):
                log.error("%s: Telegram no longer accepts this bot's token", name)
                return
            log.warning("%s: %s", name, exc)  # 409 means another copy of this server is running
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
        if name == "manager":
            evening_reports()


def evening_reports() -> None:
    """At 8 pm each linked owner gets the day in a few lines."""
    now = now_ist()
    if now.hour < 20:
        return
    day = now.date().isoformat()
    for tid, c in _shops():
        if c.get("tg_owner") and c.get("reported") != day and (t := tenancy.get(tid)) and t.status == "active":
            counter.change(tid, lambda x: x.update(reported=day), "channels")
            _tell(c["tg_owner"], "🌙 " + office.report(t))


def _watch_shop(tenant_id: str, token: str) -> None:
    key = f"{tenant_id}:{hashlib.sha256(token.encode()).hexdigest()[:8]}"
    if key in _running and _running[key].is_alive():
        return
    current = lambda: (((counter.shop(tenant_id) or {}).get("channels") or {}).get("tg_bot") or {}).get("token") == token  # noqa: E731
    _running[key] = threading.Thread(target=_poll, args=(key, token, lambda u: on_shop(tenant_id, u), ["message"], current), daemon=True, name=f"telegram-{tenant_id}")
    _running[key].start()


def start(handle: Handler) -> threading.Event:
    """Called once when the server starts."""
    global _handle
    _handle = handle
    _stop.clear()

    def begin() -> None:
        while not _stop.is_set() and not manager():
            if not os.getenv("OFFICE_BOT_TOKEN"):
                return
            _stop.wait(30)
        for tid, c in _shops():
            if c.get("tg_bot"):
                _watch_shop(tid, c["tg_bot"]["token"])
        _poll("manager", os.environ["OFFICE_BOT_TOKEN"], on_manager, ["message", "callback_query", "managed_bot"], lambda: True)
    if os.getenv("OFFICE_BOT_TOKEN"):
        threading.Thread(target=begin, daemon=True, name="telegram-manager").start()
    return _stop


# ---------- telling the owner ----------
_WHY = {"order": "Naya order", "booking": "Nayi booking", "discount": "Discount maanga hai", "stock": "Stock pooch rahe hain", "question": "Iska jawab mujhe nahi pata", "urgent": "ZAROORI"}


def tell_owner(t: Tenant, r: dict, text: str) -> None:
    """The shop needs its owner. Telegram if linked, else their WhatsApp; the office page shows it either way."""
    ask, no = r["ask"], r["ask_no"]
    who = r.get("who") or "Customer"
    phone = (r.get("lead") or {}).get("phone") or ""
    said = f"\n\"{text}\"" if ask["kind"] == "booking" and text != ask.get("what") else ""
    line = f"#{no} {_WHY[ask['kind']]}\n{who}{' ' + phone if phone and phone[-4:] not in who else ''}: {ask.get('what') or text}{said}"[:900]
    owner = counter.shop(t.id)["channels"].get("tg_owner")
    if owner and os.getenv("OFFICE_BOT_TOKEN"):
        if ask["kind"] in ("order", "booking"):
            _tell(owner, line, reply_markup={"inline_keyboard": [[{"text": "✅ Haan", "callback_data": f"y:{no}"}, {"text": "❌ Nahi", "callback_data": f"n:{no}"}]]})
        else:
            _tell(owner, line + "\n\nIs message ka reply kijiye, main grahak ko bata dungi.", reply_markup={"force_reply": True})
    else:
        notify_broker(line + (f"\n\nReply: haan {no} / nahi {no}" if ask["kind"] in ("order", "booking") else f"\n\nReply: {no}: <jawab>"), t)


# ---------- WhatsApp through Kapso ----------
def _kapso(method: str, path: str, **kw) -> dict:
    key = os.getenv("KAPSO_API_KEY")
    if not key:
        raise ChannelError("WhatsApp sign-up isn't set up on this server yet. Add KAPSO_API_KEY to the server settings.")
    try:
        r = httpx.request(method, f"{KAPSO}/platform/v1{path}", headers={"X-API-Key": key}, timeout=20, **kw)
        data = r.json() if r.content else {}
    except (httpx.HTTPError, ValueError) as exc:
        raise ChannelError(f"Kapso didn't answer ({type(exc).__name__}). Try again.") from None
    if r.status_code >= 400:
        why = data.get("error") if isinstance(data, dict) else ""
        raise ChannelError(f"Kapso said: {str(why or r.status_code)[:200]}")
    return data


def webhook_secret() -> str:
    """Made from the Kapso key, so there is no second secret to set up."""
    return os.getenv("KAPSO_WEBHOOK_SECRET") or hmac.new((os.getenv("KAPSO_API_KEY") or "").encode(), b"kapso-webhook", hashlib.sha256).hexdigest()


def signed_by_kapso(body: bytes, signature: str) -> bool:
    good = hmac.new(webhook_secret().encode(), body, hashlib.sha256).hexdigest()
    return bool(os.getenv("KAPSO_API_KEY")) and hmac.compare_digest(good.encode(), signature.encode())


def whatsapp_link(t: Tenant, lang: str = "hi") -> str:
    """Meta's own sign-up page for this shop. The owner scans a code with their WhatsApp Business app."""
    if not public_url().startswith("https://"):
        raise ChannelError("WhatsApp can only reach a server with a public https address. Put this server online and set PUBLIC_URL.")
    customer = counter.shop(t.id)["channels"].get("kapso_customer")
    if not customer:
        customer = _kapso("POST", "/customers", json={"customer": {"name": t.name, "external_customer_id": t.id}})["data"]["id"]
        counter.change(t.id, lambda c: c.update(kapso_customer=customer), "channels")
    back = f"{public_url()}/office"
    made = _kapso("POST", f"/customers/{customer}/setup_links", json={"setup_link": {
        "success_redirect_url": back, "failure_redirect_url": back, "allowed_connection_types": ["coexistence"], "language": "hi" if lang == "hi" else "en"}})
    return made["data"]["url"]


def whatsapp_check(t: Tenant) -> dict:
    """Asks Kapso whether the owner has finished, and switches the shop on when they have."""
    customer = (counter.shop(t.id) or {}).get("channels", {}).get("kapso_customer")
    if t.whatsapp_provider == "kapso" and t.whatsapp_phone_number_id:
        return {"connected": True}
    if not customer or not os.getenv("KAPSO_API_KEY"):
        return {"connected": False}
    numbers = _kapso("GET", "/whatsapp/phone_numbers", params={"customer_id": customer}).get("data") or []
    number = next((n for n in numbers if n.get("phone_number_id")), None)
    if not number:
        return {"connected": False}
    pid = str(number["phone_number_id"])
    _kapso("POST", f"/whatsapp/phone_numbers/{pid}/webhooks", json={"whatsapp_webhook": {"kind": "meta", "url": f"{public_url()}/webhook/kapso", "secret_key": webhook_secret(), "active": True}})
    tenancy.update(t.id, whatsapp_provider="kapso", whatsapp_phone_number_id=pid, whatsapp_business_account_id=str(number.get("business_account_id") or ""))
    counter.change(t.id, lambda c: c.update(wa_number=number.get("display_phone_number") or ""), "channels")
    with db.connect() as conn:
        counter.event(conn, t.id, "reception", "connected", f"WhatsApp {number.get('display_phone_number') or ''}")
    return {"connected": True}


def status(t: Tenant) -> dict:
    """What the office page may know. No tokens."""
    c = (counter.shop(t.id) or {}).get("channels") or {}
    online = public_url().startswith("https://")
    return {"telegram": {"ready": bool(os.getenv("OFFICE_BOT_TOKEN")), "owner": bool(c.get("tg_owner")), "bot": (c.get("tg_bot") or {}).get("username", "")},
            "whatsapp": {"ready": bool(os.getenv("KAPSO_API_KEY")) and online, "online": online, "connected": t.whatsapp_ready(), "number": c.get("wa_number", "")}}
