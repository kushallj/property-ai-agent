"""Connect a business's WhatsApp number in one link, through Kapso (https://kapso.ai), without being a Meta Tech Provider.

Kapso is already a Meta partner. It gives each business a setup link (Meta's Embedded Signup, hosted by Kapso). The owner
opens it on their phone, logs in with Facebook, and either keeps using the WhatsApp Business app on the same number
("coexistence") or moves the number to the API only. No app review, no tokens to copy, no Meta developer account on our side.

What this module does:
  - `setup_link`: creates a Kapso customer for the account (once) and a setup link in Hindi or English.
  - `finish`: called when Kapso sends the owner back to us, or when its `whatsapp.phone_number.created` webhook arrives.
    Stores the number's id on the account and asks Kapso to forward that number's messages to `/webhook/kapso`.
  - `messages`: reads Kapso's `whatsapp.message.received` webhook (single or batched) into plain messages.
  - `verify`: checks Kapso's HMAC-SHA256 signature (X-Webhook-Signature) on the raw body.

Replies go out through Kapso's pass-through to Meta's Cloud API (see `Tenant.wa_api`), so templates, campaigns and
reminders work unchanged. Settings: KAPSO_API_KEY, KAPSO_WEBHOOK_SECRET, PUBLIC_URL.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
from typing import Any, Optional
from urllib.parse import urlencode

import httpx

from src import onboarding, tenancy

logger = logging.getLogger(__name__)
API = "https://api.kapso.ai/platform/v1"
STATUS_EVENTS = ("whatsapp.message.sent", "whatsapp.message.delivered", "whatsapp.message.read", "whatsapp.message.failed")
EVENTS = ["whatsapp.message.received", *STATUS_EVENTS]
# The setup page in the same colours as our own setup screen.
THEME = {"primary_color": "#0F6B5C", "background_color": "#FBF7EF", "text_color": "#1D1A16", "muted_text_color": "#6B6358",
         "card_color": "#FFFFFF", "border_color": "#E6DDCC"}


class KapsoError(Exception):
    def __init__(self, detail: str, status: int = 502):
        super().__init__(detail)
        self.detail, self.status = detail, status


def enabled() -> bool:
    return bool(os.getenv("KAPSO_API_KEY"))


def public_url() -> str:
    url = os.getenv("PUBLIC_URL", "").rstrip("/")
    if not url.startswith("https://"):
        raise KapsoError("Set PUBLIC_URL to this server's https address first, so WhatsApp can reach it.", 503)
    return url


def _secret() -> bytes:
    key = os.getenv("ONBOARDING_SECRET") or os.getenv("ADMIN_API_KEY") or ""
    if not key:
        raise KapsoError("Set ADMIN_API_KEY (or ONBOARDING_SECRET) on the server first.", 503)
    return key.encode()


def sign(tenant_id: str) -> str:
    return hmac.new(_secret(), f"kapso-return:{tenant_id}".encode(), hashlib.sha256).hexdigest()[:32]


def signed(tenant_id: str, sig: str) -> bool:
    return bool(sig) and hmac.compare_digest(sign(tenant_id), sig)


def _call(method: str, path: str, body: Optional[dict] = None) -> Any:
    key = os.getenv("KAPSO_API_KEY")
    if not key:
        raise KapsoError("Kapso isn't set up on this server. Add KAPSO_API_KEY, or connect the number by hand.", 503)
    try:
        r = httpx.request(method, f"{os.getenv('KAPSO_API_URL', API).rstrip('/')}{path}", json=body,
                          headers={"X-API-Key": key, "Content-Type": "application/json"}, timeout=20)
    except httpx.HTTPError as exc:
        logger.error("Kapso %s %s failed: %s", method, path, type(exc).__name__)
        raise KapsoError("Couldn't reach Kapso. Please try again in a minute.")
    if r.status_code >= 400:
        logger.error("Kapso %s %s answered %s: %s", method, path, r.status_code, r.text[:300])
        raise KapsoError(f"Kapso refused the request (error {r.status_code}).", 502 if r.status_code >= 500 else 400)
    return r.json() if r.content else {}


def setup_link(t: tenancy.Tenant, language: str = "en", provision_number: bool = False) -> dict:
    """A setup link for this account, made once and reused while Kapso still has it waiting for the owner."""
    row = onboarding.get(t.id) or {}
    if row.get("setup_link_url") and not provision_number:
        try:
            state = link_status(t)
        except KapsoError:
            state = {}
        if state.get("link") == "active" and state.get("status") in ("pending", None):
            return {"url": row["setup_link_url"], "id": row.get("setup_link_id"), "expires_at": None, "reused": True}
    customer = row.get("kapso_customer_id")
    if not customer:
        customer = _call("POST", "/customers", {"customer": {"name": t.name, "external_customer_id": t.id}})["data"]["id"]
        onboarding.save(t.id, kapso_customer_id=customer)
    base = public_url()
    back = f"{base}/start/whatsapp-done?" + urlencode({"tenant": t.id, "sig": sign(t.id)})
    link = {"success_redirect_url": back, "failure_redirect_url": back, "language": "hi" if language == "hi" else "en",
            "allowed_connection_types": ["coexistence", "dedicated"], "theme_config": THEME}
    if provision_number:  # Kapso can also give a new number when the owner has none to spare
        link.update(provision_phone_number=True, phone_number_country_isos=["IN"])
    data = _call("POST", f"/customers/{customer}/setup_links", {"setup_link": link})["data"]
    onboarding.save(t.id, setup_link_id=data.get("id"), setup_link_url=data.get("url"))
    return {"url": data.get("url"), "expires_at": data.get("expires_at"), "id": data.get("id")}


def link_status(t: tenancy.Tenant) -> dict:
    """What Kapso knows about this account's newest setup link: pending, processing, completed or failed."""
    row = onboarding.get(t.id) or {}
    if not row.get("kapso_customer_id"):
        return {"status": "none"}
    links = _call("GET", f"/customers/{row['kapso_customer_id']}/setup_links").get("data") or []
    mine = next((x for x in links if x.get("id") == row.get("setup_link_id")), links[0] if links else None)
    if not mine:
        return {"status": "none"}
    return {"status": mine.get("whatsapp_setup_status") or mine.get("status"), "error": mine.get("whatsapp_setup_error"),
            "link": mine.get("status")}


def finish(tenant_id: str, phone_number_id: str, display_number: Optional[str] = None) -> tenancy.Tenant:
    """The number is connected: check it with Kapso, store it, have Kapso forward its messages here, and tick the step.

    Nothing from the owner's browser is trusted: Kapso must say this number belongs to this account's Kapso customer,
    and the business account id is taken from Kapso. A number already connected is left as it is.
    """
    if not phone_number_id or not phone_number_id.isdigit():
        raise KapsoError("Kapso didn't send a WhatsApp number id.", 400)
    current = tenancy.get(tenant_id)
    if not current:
        raise KapsoError("No such business.", 404)
    if current.whatsapp_phone_number_id == phone_number_id and current.via_kapso:
        return current  # a reload of the return page, or Kapso's webhook after the redirect
    if current.whatsapp_ready():
        raise KapsoError("This business already has a WhatsApp number connected. To use this one instead, ask the person who set up your account to remove the old number first.", 409)
    customer = (onboarding.get(tenant_id) or {}).get("kapso_customer_id")
    try:
        number = _call("GET", f"/whatsapp/phone_numbers/{phone_number_id}").get("data") or {}
    except KapsoError as exc:
        raise KapsoError("Kapso doesn't know this WhatsApp number yet. Please scan the QR code again.", 400) from exc
    if not customer or number.get("customer_id") != customer:
        raise KapsoError("This WhatsApp number wasn't connected through this business's link.", 400)
    fields: dict[str, Any] = {"whatsapp_phone_number_id": phone_number_id, "whatsapp_provider": "kapso"}
    waba = str(number.get("business_account_id") or "")
    if waba.isdigit():
        fields["whatsapp_business_account_id"] = waba
    try:
        t = tenancy.update(tenant_id, **fields)
    except ValueError as exc:  # the number is already on another business
        raise KapsoError(str(exc), 409) from exc
    secret = os.getenv("KAPSO_WEBHOOK_SECRET")
    if secret:
        try:
            _call("POST", f"/whatsapp/phone_numbers/{phone_number_id}/webhooks",
                  {"whatsapp_webhook": {"url": f"{public_url()}/webhook/kapso", "events": EVENTS, "secret_key": secret}})
        except KapsoError as exc:  # the number is still connected; the webhook can be added in Kapso's dashboard
            logger.error("Couldn't add the Kapso webhook for %s: %s", tenant_id, exc.detail)
    else:
        logger.warning("KAPSO_WEBHOOK_SECRET is not set: customers' messages won't reach %s until a webhook is added", tenant_id)
    if onboarding.get(tenant_id):
        onboarding.mark(tenant_id, "whatsapp")
    if display_number:
        logger.info("WhatsApp %s connected for %s", display_number, tenant_id)
    return t


def verify(body: bytes, signature: str) -> bool:
    secret = os.getenv("KAPSO_WEBHOOK_SECRET")
    if not secret:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return bool(signature) and hmac.compare_digest(expected, signature.strip().removeprefix("sha256="))


def statuses(event: str, payload: dict) -> list[dict]:
    """Kapso's delivery reports in Meta's own shape ({id, status, errors}), so campaigns and the inbox read them unchanged."""
    if event not in STATUS_EVENTS:
        return []
    out = []
    for item in (payload.get("data") if payload.get("batch") else [payload]) or []:
        msg = item.get("message") or {}
        k = msg.get("kapso") or {}
        status = k.get("status") or event.rsplit(".", 1)[-1]
        history = [h for h in k.get("statuses") or [] if h.get("status") == status]
        if msg.get("id"):
            out.append({"id": msg["id"], "status": status, "recipient_id": msg.get("to"),
                        "errors": (history[-1].get("errors") if history else None) or []})
    return out


def messages(event: str, payload: dict) -> list[dict]:
    """Kapso's message webhook as plain messages. Batched deliveries carry the same items in `data`."""
    if event != "whatsapp.message.received":
        return []
    items = payload.get("data") if payload.get("batch") else [payload]
    out = []
    for item in items or []:
        msg = item.get("message") or {}
        conv = item.get("conversation") or {}
        kind = msg.get("type")
        text = None
        if kind == "text":
            text = (msg.get("text") or {}).get("body")
        elif kind == "button":
            text = (msg.get("button") or {}).get("text")
        elif kind == "interactive":
            reply = (msg.get("interactive") or {}).get("button_reply") or (msg.get("interactive") or {}).get("list_reply") or {}
            text = reply.get("title")
        sender = msg.get("from") or conv.get("phone_number")
        if not sender:  # identities without a phone number can't be answered on this setup yet
            continue
        out.append({"id": msg.get("id", ""), "phone_number_id": str(item.get("phone_number_id") or conv.get("phone_number_id") or ""),
                    "from": str(sender).lstrip("+"), "text": text, "type": kind, "name": conv.get("contact_name")})
    return out
