"""A Telegram bot for each business, created by the owner in two taps, with no token to copy.

Telegram's managed bots (Bot API, "Managed Bots") let our own bot, the manager, create a bot on behalf of a user:
  1. The setup screen shows a QR code for t.me/<manager>?start=ob-<code>. The owner scans it on their phone.
  2. The manager replies with a "Create my business bot" button (request_managed_bot) with the name and username filled in.
  3. The owner taps it and confirms in Telegram. Telegram tells the manager (update `managed_bot`), we fetch the new bot's
     token with getManagedBotToken, store it on the account, and point the bot's webhook at /telegram/bot/<account>.
From then on customers who message that bot are answered by the business's agent, exactly like WhatsApp.

A new bot is connected only to the account whose one-time code its creator sent in step 1, so nobody else can attach
a bot of their own to a business in setup.

Settings: TELEGRAM_MANAGER_BOT_TOKEN, TELEGRAM_MANAGER_BOT_USERNAME (the manager must have bot management switched on
in @BotFather), TELEGRAM_WEBHOOK_SECRET, PUBLIC_URL. Errors never include request URLs, because Telegram puts tokens in them.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import secrets
from datetime import timedelta
from typing import Any, Callable, Optional

import httpx

from src import onboarding, tenancy
from src.util import db
from src.util.india import now_ist

logger = logging.getLogger(__name__)
API = "https://api.telegram.org"


class TelegramError(Exception):
    def __init__(self, detail: str, status: int = 502):
        super().__init__(detail)
        self.detail, self.status = detail, status


def enabled() -> bool:
    return bool(os.getenv("TELEGRAM_MANAGER_BOT_TOKEN") and os.getenv("TELEGRAM_MANAGER_BOT_USERNAME"))


def manager() -> str:
    return os.getenv("TELEGRAM_MANAGER_BOT_USERNAME", "").lstrip("@")


def call(token: str, method: str, body: Optional[dict] = None) -> Any:
    try:
        r = httpx.post(f"{os.getenv('TELEGRAM_API_URL', API)}/bot{token}/{method}", json=body or {}, timeout=20)
    except httpx.HTTPError as exc:
        logger.error("Telegram %s failed: %s", method, type(exc).__name__)
        raise TelegramError("Couldn't reach Telegram. Please try again.")
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if not data.get("ok"):
        logger.error("Telegram %s refused: %s", method, str(data.get("description"))[:200])
        raise TelegramError(f"Telegram refused it: {data.get('description') or r.status_code}", 400)
    return data.get("result")


def suggested_username(t: tenancy.Tenant) -> str:
    """A free-looking username for the business bot: letters, digits and underscores, ending in "bot", 5 to 32 long."""
    base = re.sub(r"[^a-z0-9]+", "_", t.id.lower()).strip("_")[:24] or "shop"
    if base[0].isdigit():
        base = "shop_" + base
    return f"{base[:28]}_bot"


def _secret(tenant_id: str) -> str:
    key = os.getenv("TELEGRAM_WEBHOOK_SECRET") or ""
    if not key:
        raise TelegramError("Set TELEGRAM_WEBHOOK_SECRET on the server first.", 503)
    return hmac.new(key.encode(), f"tg-bot:{tenant_id}".encode(), hashlib.sha256).hexdigest()


def bot_secret_ok(tenant_id: str, given: str) -> bool:
    try:
        return bool(given) and hmac.compare_digest(_secret(tenant_id), given)
    except TelegramError:
        return False


def manager_secret_ok(given: str) -> bool:
    key = os.getenv("TELEGRAM_WEBHOOK_SECRET") or ""
    return bool(key and given) and hmac.compare_digest(hmac.new(key.encode(), b"tg-manager", hashlib.sha256).hexdigest(), given)


def manager_secret() -> str:
    key = os.getenv("TELEGRAM_WEBHOOK_SECRET") or ""
    if not key:
        raise TelegramError("Set TELEGRAM_WEBHOOK_SECRET on the server first.", 503)
    return hmac.new(key.encode(), b"tg-manager", hashlib.sha256).hexdigest()


def links(t: tenancy.Tenant) -> dict:
    """The two ways for the owner to make their bot. Both need only their phone."""
    if not enabled():
        raise TelegramError("Telegram isn't set up on this server. Add TELEGRAM_MANAGER_BOT_TOKEN and TELEGRAM_MANAGER_BOT_USERNAME.", 503)
    # A fresh code each time: one that was seen or scanned earlier stops working, and so does the button sent to whoever
    # scanned it. If that was the owner, the manager bot tells them to scan the new code when their bot can't be matched.
    code = secrets.token_urlsafe(9).replace("-", "x").replace("_", "y")
    before = (onboarding.get(t.id) or {}).get("telegram_user")
    onboarding.save(t.id, telegram_code=code, telegram_code_by=None, telegram_user=None,
                    **({"telegram_prev_user": before} if before else {}))
    return {"start": f"https://t.me/{manager()}?start=ob-{code}", "username": suggested_username(t)}


def setup_manager_webhook() -> dict:
    """Point the manager bot at this server. Run once after deploying (POST /platform/telegram/setup)."""
    from src.kapso import public_url
    call(os.environ["TELEGRAM_MANAGER_BOT_TOKEN"], "setWebhook",
         {"url": f"{public_url()}/telegram/manager", "secret_token": manager_secret(), "allowed_updates": ["message", "managed_bot"]})
    return {"webhook": f"{public_url()}/telegram/manager"}


def _connect(tenant_id: str, bot: dict, owner_chat: Optional[int]) -> tenancy.Tenant:
    from src.kapso import public_url
    token = call(os.environ["TELEGRAM_MANAGER_BOT_TOKEN"], "getManagedBotToken", {"user_id": bot["id"]})
    call(token, "setWebhook", {"url": f"{public_url()}/telegram/bot/{tenant_id}", "secret_token": _secret(tenant_id),
                               "allowed_updates": ["message"]})
    t = tenancy.update(tenant_id, telegram_bot_token=token, telegram_bot_username=bot.get("username"))
    onboarding.save(tenant_id, telegram_code=None)  # the code has done its job
    if onboarding.get(tenant_id):
        onboarding.mark(tenant_id, "telegram")
    if owner_chat:
        try:
            call(os.environ["TELEGRAM_MANAGER_BOT_TOKEN"], "sendMessage", {
                "chat_id": owner_chat, "reply_markup": {"remove_keyboard": True},
                "text": f"Done! @{bot.get('username')} now answers your customers for {t.name}. Share t.me/{bot.get('username')} with them.\n"
                        f"हो गया! अब @{bot.get('username')} आपके ग्राहकों को जवाब देगा।"})
        except TelegramError:
            pass
    return t


def _tenant_for_new_bot(user_id: Optional[int]) -> Optional[str]:
    """Only the person who scanned an account's code can give it a bot, and only while it has none."""
    tid = onboarding.by_telegram_user(user_id) if user_id else None
    t = tenancy.get(tid) if tid else None
    return tid if t and not t.telegram_bot_token else None


def on_manager_update(update: dict) -> Optional[str]:
    """Handle one update to the manager bot. Returns the account a new bot was connected to, if any."""
    token = os.environ.get("TELEGRAM_MANAGER_BOT_TOKEN", "")
    created = update.get("managed_bot")
    msg = update.get("message") or {}
    if not created and msg.get("managed_bot_created"):
        created = {"user": msg.get("from") or {}, "bot": msg["managed_bot_created"].get("bot") or {}}
    if created:
        user, bot = created.get("user") or {}, created.get("bot") or {}
        if tenancy.by_telegram_username(bot.get("username")):
            return None  # a token change for a bot we already have; its token is fetched again only on request
        tid = _tenant_for_new_bot(user.get("id"))
        if not tid:
            logger.warning("A managed bot was created by someone who didn't scan an account's code")
            if user.get("id") and bot.get("id"):
                with db.connect() as conn:
                    if conn.execute("SELECT 1 FROM telegram_unmatched_bots WHERE bot_id = ?", (bot["id"],)).fetchone():
                        return None  # the same bot, told the other way (Telegram sends both a service message and an update)
                    # their code was replaced before they tapped: the bot is kept for that business only
                    was_for = onboarding.by_previous_telegram_user(user["id"])
                    conn.execute("INSERT OR REPLACE INTO telegram_unmatched_bots (user_id, bot_id, username, at, tenant_id) VALUES (?,?,?,?,?)",
                                 (user["id"], bot["id"], bot.get("username"), now_ist().isoformat(timespec="seconds"), was_for))
                try:
                    call(token, "sendMessage", {"chat_id": user["id"], "text":
                         f"I couldn't tell which business @{bot.get('username')} is for. Scan the Telegram QR code on the setup screen "
                         f"again and I'll connect it.\nयह बॉट किस बिज़नेस का है, पता नहीं चला। सेटअप स्क्रीन का QR कोड फिर से स्कैन कीजिए, "
                         f"मैं इसे जोड़ दूँगा।" if was_for else
                         f"I couldn't tell which business @{bot.get('username')} is for. Scan the Telegram QR code on the setup screen, "
                         f"then tap the button.\nयह बॉट किस बिज़नेस का है, पता नहीं चला। सेटअप स्क्रीन का QR कोड स्कैन करके बटन दबाइए।"})
                except TelegramError:
                    pass
            return None
        _connect(tid, bot, user.get("id"))
        return tid
    text = (msg.get("text") or "").strip()
    m = re.fullmatch(r"/start\s+ob-([A-Za-z0-9]{6,20})", text)
    chat = (msg.get("chat") or {}).get("id")
    if not chat or (msg.get("chat") or {}).get("type") != "private":
        return None
    tid = onboarding.by_telegram_code(m.group(1)) if m else None
    t = tenancy.get(tid) if tid else None
    if not t:
        call(token, "sendMessage", {"chat_id": chat, "text": "Please scan the QR code on the setup screen to make your business bot."})
        return None
    user = (msg.get("from") or {}).get("id")
    if t.telegram_bot_token:
        call(token, "sendMessage", {"chat_id": chat, "text": f"{t.name} already has its Telegram bot: @{t.telegram_bot_username}.\n"
                                                              f"{t.name} का Telegram बॉट पहले से है: @{t.telegram_bot_username}"})
        return None
    scanned_by = (onboarding.get(t.id) or {}).get("telegram_code_by")
    if not user or (scanned_by and scanned_by != user):
        call(token, "sendMessage", {"chat_id": chat, "text": "This code was already used. Press the Telegram button on the setup screen again "
                                                              "for a new one.\nयह कोड इस्तेमाल हो चुका है। सेटअप स्क्रीन पर नया कोड लीजिए।"})
        return None
    onboarding.forget_telegram_user(user)  # the code they scanned last decides which business their next bot is for
    onboarding.save(t.id, telegram_user=user, telegram_code_by=user)
    with db.connect() as conn:  # a bot they made for this business before their code was matched: connect it, no second bot
        made = conn.execute("SELECT bot_id, username FROM telegram_unmatched_bots WHERE user_id = ? AND tenant_id = ? AND at > ?",
                            (user, t.id, (now_ist() - timedelta(days=1)).isoformat(timespec="seconds"))).fetchone()
    if made and not tenancy.by_telegram_username(made[1]):
        _connect(t.id, {"id": made[0], "username": made[1]}, chat)  # a failure here keeps the row, so a scan later tries again
        with db.connect() as conn:
            conn.execute("DELETE FROM telegram_unmatched_bots WHERE user_id = ?", (user,))
        return t.id
    call(token, "sendMessage", {
        "chat_id": chat,
        "text": f"Namaste! Tap the button below to create the Telegram bot for {t.name}. It takes 10 seconds.\n"
                f"नीचे वाला बटन दबाइए, {t.name} का Telegram बॉट 10 सेकंड में बन जाएगा।",
        "reply_markup": {"keyboard": [[{"text": "Create my business bot / मेरा बॉट बनाओ",
                                        "request_managed_bot": {"request_id": 1, "suggested_name": t.name[:64],
                                                                "suggested_username": suggested_username(t)}}]],
                         "resize_keyboard": True, "one_time_keyboard": True}})
    return None


def deliver(t: tenancy.Tenant, chat_id: int | str, text: str) -> tuple[str, str]:
    """("sent", ""), ("failed", why) when Telegram said no, or ("unknown", "") when the request broke and may have gone out."""
    if not t.telegram_bot_token:
        return "failed", "Your Telegram bot isn't connected any more. Nothing was sent."
    try:
        call(t.telegram_bot_token, "sendMessage", {"chat_id": chat_id, "text": text[:4096]})
        return "sent", ""
    except TelegramError as exc:
        return ("failed", "Telegram refused the reply. Nothing was sent.") if exc.status == 400 else ("unknown", "")


def send(t: tenancy.Tenant, chat_id: int | str, text: str) -> bool:
    """A message from the business's own bot, for example the answer to a visit request the owner just approved."""
    if not t.telegram_bot_token:
        return False
    try:
        call(t.telegram_bot_token, "sendMessage", {"chat_id": chat_id, "text": text[:4096]})
        return True
    except TelegramError:
        return False


def on_customer_update(t: tenancy.Tenant, update: dict, answer: Callable[[str, str, dict], "str | dict"]) -> Optional[str]:
    """A customer wrote to the business's own bot. `answer(thread_local_id, text, lead)` gives the reply to send:
    the text, or the assistant's result with its `reply` and any product photos in `media`."""
    msg = update.get("message") or {}
    chat = msg.get("chat") or {}
    if chat.get("type") != "private" or not t.telegram_bot_token:
        return None
    text = (msg.get("text") or "").strip()
    who = msg.get("from") or {}
    name = " ".join(x for x in (who.get("first_name"), who.get("last_name")) if x) or None
    media: list = []
    if not text:
        reply = "Sorry, I can read text messages only for now. Please type your question."
    elif text.startswith("/start"):
        reply = (f"Namaste{(' ' + name) if name else ''}! I'm {t.assistant_name}, the assistant for {t.name}. "
                 f"Ask me anything, in Hindi or English.")
    else:
        lead = {"source": "Telegram", **({"name": name} if name else {})}
        result = answer(f"tg-{chat['id']}", text, lead)
        reply, media = (result.get("reply"), result.get("media") or []) if isinstance(result, dict) else (result, [])
    if reply:
        call(t.telegram_bot_token, "sendMessage", {"chat_id": chat["id"], "text": reply[:4096]})
    failed = []
    for m in media:
        try:
            call(t.telegram_bot_token, "sendPhoto", {"chat_id": chat["id"], "photo": m["url"], "caption": (m.get("caption") or "")[:1024]})
        except TelegramError:
            failed.append(m.get("caption") or m["url"])
    if failed:
        from src.util.notify import notify_broker
        notify_broker(f"A Telegram customer asked for a photo but it didn't go through ({', '.join(failed)}). "
                      f"Please send it yourself: {name or 'chat ' + str(chat['id'])} on @{t.telegram_bot_username}", t)
    return reply
