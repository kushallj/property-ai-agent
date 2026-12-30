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
import time
from typing import Any, Callable, Optional

import httpx

from src import onboarding, tenancy
from src.util import db

logger = logging.getLogger(__name__)
RETRY_SECONDS = 3
API = "https://api.telegram.org"


class TelegramError(Exception):
    """status 400: Telegram answered and sent nothing. 502: unclear whether it went through.
    retry_after: seconds to wait before trying again, when Telegram was down or busy (None when a retry won't help)."""
    def __init__(self, detail: str, status: int = 502, retry_after: Optional[float] = None):
        super().__init__(detail)
        self.detail, self.status, self.retry_after = detail, status, retry_after


def enabled() -> bool:
    return bool(os.getenv("TELEGRAM_MANAGER_BOT_TOKEN") and os.getenv("TELEGRAM_MANAGER_BOT_USERNAME"))


def manager() -> str:
    return os.getenv("TELEGRAM_MANAGER_BOT_USERNAME", "").lstrip("@")


def call(token: str, method: str, body: Optional[dict] = None) -> Any:
    try:
        r = httpx.post(f"{os.getenv('TELEGRAM_API_URL', API)}/bot{token}/{method}", json=body or {}, timeout=20)
    except httpx.HTTPError as exc:
        logger.error("Telegram %s failed: %s", method, type(exc).__name__)
        raise TelegramError("Couldn't reach Telegram. Please try again.", 502, retry_after=RETRY_SECONDS)
    try:
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict) or not data.get("ok"):
        data = data if isinstance(data, dict) else {}
        logger.error("Telegram %s refused: %s", method, str(data.get("description"))[:200])
        detail = f"Telegram refused it: {data.get('description') or r.status_code}"
        if r.status_code == 429:  # busy: nothing was sent; it says how long to wait
            wait = (data.get("parameters") or {}).get("retry_after")
            ok = isinstance(wait, (int, float)) and not isinstance(wait, bool)
            raise TelegramError(detail, 400, retry_after=max(0.0, min(float(wait), 15.0)) if ok else RETRY_SECONDS)
        if r.status_code >= 500:  # down or a gateway error: it may or may not have gone through
            raise TelegramError(detail, 502, retry_after=RETRY_SECONDS)
        if not data and 200 <= r.status_code < 300:  # an answer that isn't Telegram's: it may have gone through, so don't send again
            raise TelegramError(detail, 502)
        raise TelegramError(detail, 400)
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
    from src.kapso import KapsoError, public_url
    try:
        public_url()  # the new bot's webhook needs it, so say so now rather than after the owner has made the bot
    except KapsoError as exc:
        raise TelegramError("Set PUBLIC_URL to this server's https address first, so Telegram can reach it.", 503) from exc
    # A fresh code each time: one that was seen or scanned earlier stops working, and so does the button sent to whoever
    # scanned it. If that was the owner, the manager bot tells them to scan the new code and tap the button again.
    code = secrets.token_urlsafe(9).replace("-", "x").replace("_", "y")
    onboarding.save(t.id, telegram_code=code, telegram_code_by=None, telegram_user=None)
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
    try:  # the bot works from here on; the owner still hears so even if the setup record can't be updated
        onboarding.save(tenant_id, telegram_code=None)  # the code has done its job
        if onboarding.get(tenant_id):
            onboarding.mark(tenant_id, "telegram")
    except Exception:
        logger.exception("Telegram bot connected for %s, but the setup steps weren't updated", tenant_id)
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
        if bot.get("id") and not db.claim_message(f"tg:newbot:{bot['id']}"):
            return None  # Telegram tells us about a new bot twice: an update and a service message
        tid = _tenant_for_new_bot(user.get("id"))
        if not tid:
            logger.warning("A managed bot was created by someone who didn't scan an account's code")
            if user.get("id"):
                try:
                    call(token, "sendMessage", {"chat_id": user["id"], "text":
                         f"I couldn't tell which business @{bot.get('username')} is for. Scan the Telegram QR code on the setup screen, "
                         f"then tap the button again. You can delete @{bot.get('username')} in @BotFather.\n"
                         f"यह बॉट किस बिज़नेस का है, पता नहीं चला। सेटअप स्क्रीन का QR कोड स्कैन करके बटन फिर से दबाइए।"})
                except TelegramError:
                    pass
            return None
        unreachable = False
        for attempt in (1, 2):  # Telegram's second notice for this bot is dropped above, so retry here
            try:
                _connect(tid, bot, user.get("id"))
                return tid
            except TelegramError as exc:
                unreachable = exc.retry_after is not None  # Telegram down or busy; a refusal won't change on a retry
                if unreachable and attempt == 1:
                    time.sleep(exc.retry_after)
                    continue
                logger.error("Couldn't connect the new bot for %s: %s", tid, exc.detail)
            except Exception:
                unreachable = False  # our side failed: scanning again won't help
                logger.exception("Couldn't connect the new bot for %s", tid)
            break
        saved = tenancy.get(tid)
        if saved and saved.telegram_bot_token:
            return tid  # the bot was saved; only a later step failed
        name = bot.get("username")
        text = (f"Telegram didn't answer while I was connecting @{name}. Please wait a minute, scan the QR code on the setup "
                f"screen again and tap the button. You can delete @{name} in @BotFather.\n"
                f"बॉट जोड़ते समय Telegram ने जवाब नहीं दिया। एक मिनट बाद सेटअप स्क्रीन का QR कोड फिर से स्कैन करके बटन दबाइए।"
                if unreachable else
                f"I couldn't connect @{name} to your business. Please don't make another bot yet: ask the person setting up "
                f"your account to check the server. You can delete @{name} in @BotFather.\n"
                f"@{name} को आपके बिज़नेस से नहीं जोड़ पाया। अभी नया बॉट मत बनाइए, सेटअप करने वाले से सर्वर जाँचने को कहिए।")
        try:
            call(token, "sendMessage", {"chat_id": user.get("id"), "text": text})
        except TelegramError:
            pass
        return None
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
