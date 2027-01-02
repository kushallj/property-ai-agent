"""A Telegram bot for each business, created by the owner in two taps, with no token to copy.

Telegram's managed bots (Bot API, "Managed Bots") let our own bot, the manager, create a bot on behalf of a user:
  1. The setup screen shows a QR code for t.me/<manager>?start=ob-<code>. The owner scans it on their phone.
  2. The manager replies with a "Create my business bot" button (request_managed_bot) with the name and username filled in.
  3. The owner taps it and confirms in Telegram. Telegram tells the manager (update `managed_bot`), we fetch the new bot's
     token with getManagedBotToken, store it on the account, and point the bot's webhook at /telegram/bot/<account>.
     On a computer without a public https address nothing can reach us, so channels.py asks Telegram for the updates instead.
From then on customers who message that bot are answered by the business's agent, exactly like WhatsApp.

A new bot is connected only to the account whose one-time code its creator sent in step 1, so nobody else can attach
a bot of their own to a business in setup. A code works for an hour. For a shop opened from /launch, whoever scans the code
is also the person the office asks for a yes, in the same chat (see channels.py).

Settings: TELEGRAM_MANAGER_BOT_TOKEN, and PUBLIC_URL except on Render. TELEGRAM_MANAGER_BOT_USERNAME and
TELEGRAM_WEBHOOK_SECRET are optional. Errors never include request URLs, because Telegram puts tokens in them.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import secrets
import time
from datetime import timedelta
from typing import Any, Callable, Optional

import httpx

from src import counter, onboarding, tenancy
from src.util import db
from src.util.india import now_ist

logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs full addresses, and Telegram puts the token in the address
RETRY_SECONDS = 3
CODE_MINUTES = 60
API = "https://api.telegram.org"
watch: Optional[Callable[[str], None]] = None  # set by channels.py while it asks Telegram for updates itself
_looked_up: dict[str, str] = {}  # manager token -> its username


class TelegramError(Exception):
    """status 400: Telegram answered and sent nothing. 502: unclear whether it went through.
    retry_after: seconds to wait before trying again, when Telegram was down or busy (None when a retry won't help).
    code: Telegram's own answer, for example 401 for a token it no longer accepts."""
    def __init__(self, detail: str, status: int = 502, retry_after: Optional[float] = None, code: int = 0):
        super().__init__(detail)
        self.detail, self.status, self.retry_after, self.code = detail, status, retry_after, code


def manager_token() -> str:
    return os.getenv("TELEGRAM_MANAGER_BOT_TOKEN") or ""


def enabled() -> bool:
    return bool(manager_token())


def manager() -> str:
    """The manager bot's username. Without the setting Telegram is asked once, and bot management is switched on if it was off."""
    if named := os.getenv("TELEGRAM_MANAGER_BOT_USERNAME", "").lstrip("@"):
        return named
    token = manager_token()
    if token not in _looked_up:
        me = call(token, "getMe")
        if not me.get("can_manage_bots"):
            call(token, "setMySettings", {"can_manage_bots": True})
        _looked_up[token] = me["username"]
    return _looked_up[token]


def call(token: str, method: str, body: Optional[dict] = None, wait: float = 20) -> Any:
    try:
        r = httpx.post(f"{os.getenv('TELEGRAM_API_URL', API)}/bot{token}/{method}", json=body or {}, timeout=wait)
    except httpx.HTTPError as exc:
        logger.error("Telegram %s failed: %s", method, type(exc).__name__)
        raise TelegramError("Couldn't reach Telegram. Please try again.", 502, retry_after=RETRY_SECONDS) from None  # the cause holds the token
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
        raise TelegramError(detail, 400, code=int(data.get("error_code") or r.status_code))
    return data.get("result")


def suggested_username(t: tenancy.Tenant) -> str:
    """A free-looking username for the business bot: letters, digits and underscores, ending in "bot", 5 to 32 long."""
    base = re.sub(r"[^a-z0-9]+", "_", t.id.lower()).strip("_")[:24] or "shop"
    if base[0].isdigit():
        base = "shop_" + base
    return f"{base[:28]}_bot"


def _sign(what: str) -> str:
    """What Telegram must send back with each update. Made from the manager's token unless TELEGRAM_WEBHOOK_SECRET is set."""
    key = os.getenv("TELEGRAM_WEBHOOK_SECRET") or manager_token()
    if not key:
        raise TelegramError("Telegram isn't set up on this server. Add TELEGRAM_MANAGER_BOT_TOKEN.", 503)
    return hmac.new(key.encode(), what.encode(), hashlib.sha256).hexdigest()


def _secret(tenant_id: str) -> str:
    return _sign(f"tg-bot:{tenant_id}")


def bot_secret_ok(tenant_id: str, given: str) -> bool:
    try:
        return bool(given) and hmac.compare_digest(_secret(tenant_id), given)
    except TelegramError:
        return False


def manager_secret_ok(given: str) -> bool:
    try:
        return bool(given) and hmac.compare_digest(manager_secret(), given)
    except TelegramError:
        return False


def manager_secret() -> str:
    return _sign("tg-manager")


def links(t: tenancy.Tenant) -> dict:
    """The two ways for the owner to make their bot. Both need only their phone."""
    if not enabled():
        raise TelegramError("Telegram isn't set up on this server. Add TELEGRAM_MANAGER_BOT_TOKEN.", 503)
    from src.kapso import KapsoError, public_url
    try:
        if not watch:
            public_url()  # the new bot's webhook needs it, so say so now rather than after the owner has made the bot
    except KapsoError as exc:
        raise TelegramError("Set PUBLIC_URL to this server's https address first, so Telegram can reach it.", 503) from exc
    # A fresh code each time: one that was seen or scanned earlier stops working, and so does the button sent to whoever
    # scanned it. If that was the owner, the manager bot tells them to scan the new code and tap the button again.
    code = secrets.token_urlsafe(9).replace("-", "x").replace("_", "y")
    until = (now_ist() + timedelta(minutes=CODE_MINUTES)).isoformat(timespec="seconds")
    onboarding.save(t.id, telegram_code=code, telegram_code_by=None, telegram_user=None, telegram_code_until=until)
    return {"start": f"https://t.me/{manager()}?start=ob-{code}", "username": suggested_username(t)}


def setup_manager_webhook() -> dict:
    """Point the manager bot at this server. Done each time the server starts, or by hand with POST /platform/telegram/setup."""
    from src.kapso import public_url
    call(manager_token(), "setWebhook", {"url": f"{public_url()}/telegram/manager", "secret_token": manager_secret(),
                                         "allowed_updates": ["message", "callback_query", "managed_bot"]})
    return {"webhook": f"{public_url()}/telegram/manager"}


def point_here(tenant_id: str, token: str) -> None:
    """Have Telegram send this business's customers to this server."""
    from src.kapso import public_url
    call(token, "setWebhook", {"url": f"{public_url()}/telegram/bot/{tenant_id}", "secret_token": _secret(tenant_id),
                               "allowed_updates": ["message"]})


def _connect(tenant_id: str, bot: dict, owner_chat: Optional[int]) -> tenancy.Tenant:
    token = call(manager_token(), "getManagedBotToken", {"user_id": bot["id"]})
    if not watch:
        point_here(tenant_id, token)
    t = tenancy.update(tenant_id, telegram_bot_token=token, telegram_bot_username=bot.get("username"))
    if watch:
        watch(tenant_id)
    try:  # the bot works from here on; the owner still hears so even if the setup record can't be updated
        onboarding.save(tenant_id, telegram_code=None)  # the code has done its job
        if onboarding.get(tenant_id):
            onboarding.mark(tenant_id, "telegram")
        counter.connected(tenant_id, "Telegram", f"@{bot.get('username')}")
    except Exception:
        logger.exception("Telegram bot connected for %s, but the setup steps weren't updated", tenant_id)
    if owner_chat:
        try:
            call(manager_token(), "sendMessage", {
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
    token = manager_token()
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
        why = "This code has expired or isn't known. " if m else ""
        call(token, "sendMessage", {"chat_id": chat, "text": f"{why}Please scan the QR code on the setup screen, or tap Connect in your office, "
                                                              "to make your business bot.\nसेटअप स्क्रीन का QR कोड स्कैन कीजिए, या अपने ऑफिस में \"जोड़िए\" दबाइए।"})
        return None
    user = (msg.get("from") or {}).get("id")
    shop = t.business_type == "shop"
    if t.telegram_bot_token and not shop:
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
    office = ""
    if shop:
        counter.link_owner(t.id, user)
        office = ("\n\nJab bhi aapka haan chahiye hoga, yahin poochunga. Yahin likh kar office bhi chalaiye: "
                  "\"atta 45 rupaye\", \"chini khatam\", \"Ramesh ke 5000 baaki\", \"hisaab\".")
    if t.telegram_bot_token:  # the shop has its bot; this only changes which phone the office asks
        call(token, "sendMessage", {"chat_id": chat, "text": f"Namaste! {t.name} ka office ab yahan bhi hai. Customers write to @{t.telegram_bot_username}.{office}"})
        return None
    call(token, "sendMessage", {
        "chat_id": chat,
        "text": f"Namaste! Tap the button below to create the Telegram bot for {t.name}. It takes 10 seconds.\n"
                f"नीचे वाला बटन दबाइए, {t.name} का Telegram बॉट 10 सेकंड में बन जाएगा।{office}",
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
    shop = t.business_type == "shop"  # its greeting names what the shop sells
    if not text:
        reply = "Sorry, I can read text messages only for now. Please type your question.\nअभी मैं सिर्फ लिखे हुए मैसेज पढ़ सकती हूं।"
    elif text.startswith("/start") and not shop:
        reply = (f"Namaste{(' ' + name) if name else ''}! I'm {t.assistant_name}, the assistant for {t.name}. "
                 f"Ask me anything, in Hindi or English.")
    else:
        lead = {"source": "Telegram", **({"name": name} if name else {})}
        result = answer(f"tg-{chat['id']}", "namaste" if text.startswith("/start") else text, lead)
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
