"""Routes for the quick start, the team view, Kapso and Telegram webhooks, and missed calls. Shops use the last three too.

The platform owner (ADMIN_API_KEY) sets up a new business at /start, sitting with the client:
  paste anything about the business -> the account and its agents exist -> WhatsApp by one link -> Telegram by two taps
  -> a test chat -> live. Each step is timed.
The business owner watches their agents at /team with their own key (/office sends them there).
"""
from __future__ import annotations

import html
import json
import logging
from pathlib import Path
from typing import Callable, Literal, Optional
from urllib.parse import parse_qsl

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from src import campaigns, channels, counter, inbox, kapso, missed_calls, onboarding, qr as qr_code, services, team_office, telegram_bots, tenancy
from src.tenancy import Tenant
from src.util import db
from src.util.india import now_ist
from src.util.notify import send_whatsapp

logger = logging.getLogger("start")
HERE = Path(__file__).parent


class ReadIn(BaseModel):
    text: str = Field(default="", max_length=20000)


class StartIn(BaseModel):
    text: str = Field(default="", max_length=20000)
    profile: Optional[dict] = None  # what /read returned, after the owner corrected it
    name: Optional[str] = None
    trade: Optional[str] = None
    owner_whatsapp: Optional[str] = None
    assistant_name: Optional[str] = None
    language: Literal["en", "hi"] = "en"
    sample_listings: bool = False


class LinkIn(BaseModel):
    language: Literal["en", "hi"] = "en"
    provision_number: bool = False


class ManualIn(BaseModel):
    phone_number_id: str
    whatsapp_token: Optional[str] = None
    whatsapp_business_account_id: Optional[str] = None
    whatsapp_app_secret: Optional[str] = None


class TryIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


def qr(url: Optional[str]) -> Optional[str]:
    """The link as an SVG QR code the owner scans with their phone camera."""
    if not url:
        return None
    return qr_code.svg(url)


def telegram_answer(t: Tenant, handle_customer: Callable) -> Callable:
    """How a customer of this business's own Telegram bot is answered, whether Telegram called us or we asked it."""
    def answer(local_id: str, text: str, lead: dict) -> dict:
        try:
            return handle_customer(t, f"{t.id}:{local_id}", text, lead, reply_to=None)
        except (HTTPException, services.ServiceError):
            return {"reply": "Thanks for your message! Our team will get back to you shortly."}
    return answer


def _done_page(title: str, body: str, ok: bool) -> HTMLResponse:
    colour = "#0F6B5C" if ok else "#A33A1F"
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{html.escape(title)}</title>
<style>body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#FBF7EF;color:#1D1A16;font:17px/1.5 Georgia,"Noto Serif Devanagari",serif}}
main{{max-width:30em;padding:32px}}h1{{color:{colour};font-size:30px;line-height:1.15;margin:0 0 12px}}p{{margin:0 0 10px}}</style></head>
<body><main><h1>{html.escape(title)}</h1>{body}</main></body></html>""")


def start_routes(current_tenant: Callable, require_platform: Callable, handle_customer: Callable, route_inbound: Callable) -> APIRouter:
    router = APIRouter()
    platform = APIRouter(prefix="/platform", dependencies=[Depends(require_platform)])
    owner = APIRouter(dependencies=[Depends(current_tenant)])

    def tenant_or_404(tid: str) -> Tenant:
        t = tenancy.get(tid)
        if not t or not onboarding.get(tid):
            raise HTTPException(404, "No business in setup with that id")
        return t

    def mark(t: Tenant, step: str) -> dict:
        return onboarding.mark(t.id, step)  # the owner gets a WhatsApp the moment the office opens

    # ---------- platform owner: set up a business ----------
    @platform.post("/onboarding/read")
    def read(body: ReadIn):
        """What can be read from the pasted text, instantly and without an AI call. Nothing is saved."""
        profile = onboarding.read_business(body.text)
        return {"profile": profile, "team": onboarding.team(profile["trade"]),
                "answers": len(onboarding.starter_answers(profile, profile.get("name") or "the business")),
                "channels": {"kapso": kapso.enabled(), "telegram": telegram_bots.enabled()}}

    @platform.post("/onboarding")
    def create(body: StartIn):
        profile = body.profile or onboarding.read_business(body.text)
        try:
            t, key, record = onboarding.create(profile, owner_whatsapp=body.owner_whatsapp, assistant_name=body.assistant_name, name=body.name,
                                               trade=body.trade, language=body.language, sample_listings=body.sample_listings)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        csv_text = onboarding.items_csv(record["profile"], t.retail)
        if csv_text and t.uses_services:
            from app_whatsapp.owner import save_sheet
            try:
                save_sheet(t, {"id": "price-list", "title": "Price list", "csv": csv_text})
                record["catalogue_items"] = len(profile.get("items") or [])
            except Exception as exc:  # the catalogue service may be off; the account still works
                logger.warning("Price list for %s not loaded: %s", t.id, exc)
        return {**record, "api_key": key, "missed_call_webhook": missed_calls.webhook_url(t.id),
                "channels": {"kapso": kapso.enabled(), "telegram": telegram_bots.enabled()}}

    @platform.get("/onboarding")
    def recent():
        with db.connect() as conn:
            rows = conn.execute("SELECT tenant_id FROM onboarding WHERE tenant_id NOT IN (SELECT tenant_id FROM shops) ORDER BY started_at DESC LIMIT 50").fetchall()
        out = []
        for r in rows:
            p = onboarding.progress(r[0])
            out.append({k: p[k] for k in ("tenant", "live", "seconds", "next", "started_at")} | {"name": p["profile"].get("name")})
        return out

    @platform.get("/onboarding/{tid}")
    def status(tid: str):
        t = tenant_or_404(tid)
        record = onboarding.progress(t.id)
        if record["whatsapp_link"] and not record["whatsapp_connected"] and kapso.enabled():
            try:
                record["whatsapp_setup"] = kapso.link_status(t)
            except kapso.KapsoError as exc:
                record["whatsapp_setup"] = {"status": "unknown", "error": exc.detail}
        return record

    @platform.post("/onboarding/{tid}/whatsapp-link")
    def whatsapp_link(tid: str, body: LinkIn):
        t = tenant_or_404(tid)
        try:
            link = kapso.setup_link(t, body.language, body.provision_number)
        except kapso.KapsoError as exc:
            raise HTTPException(exc.status, exc.detail)
        return {**link, "qr": qr(link["url"])}

    @platform.post("/onboarding/{tid}/whatsapp-manual")
    def whatsapp_manual(tid: str, body: ManualIn):
        """For a number already on the platform's own Meta app, or the business's own app: paste the ids instead."""
        t = tenant_or_404(tid)
        if not body.phone_number_id.isdigit():
            raise HTTPException(400, "The phone number ID is the long number from WhatsApp Manager, digits only.")
        try:
            fields = body.model_dump(exclude_none=True)
            fields["whatsapp_phone_number_id"] = fields.pop("phone_number_id")
            t = tenancy.update(t.id, whatsapp_provider="meta", **fields)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        if not t.whatsapp_ready():
            raise HTTPException(400, "Saved, but there's no access token: add the token, or set WHATSAPP_TOKEN on the server.")
        return mark(t, "whatsapp")

    @platform.post("/onboarding/{tid}/telegram-link")
    def telegram_link(tid: str):
        t = tenant_or_404(tid)
        try:
            links = telegram_bots.links(t)
        except telegram_bots.TelegramError as exc:
            raise HTTPException(exc.status, exc.detail)
        return {**links, "qr": qr(links["start"])}

    @platform.post("/onboarding/{tid}/try")
    def try_it(tid: str, body: TryIn):
        """Chat with the new assistant before any customer does. Never sent anywhere: kept out of the owner's inbox and off their phone."""
        t = tenant_or_404(tid)
        try:
            result = handle_customer(t, f"{t.id}:dash-setup", body.message, {"name": "Setup test", "source": "Setup test"}, reply_to=None)
        except (HTTPException, services.ServiceError) as exc:
            if isinstance(exc, HTTPException) and exc.status_code != 503:
                raise
            return {"reply": None, "note": "Saved answers work already. Connect an AI model on the server for every other question.",
                    "progress": onboarding.progress(t.id)}
        reply = result.get("reply")
        return {"reply": reply, "cached": bool(result.get("cached")), "needs_human": bool(result.get("needs_human")),
                "progress": mark(t, "test") if reply else onboarding.progress(t.id)}

    @platform.post("/telegram/setup")
    def telegram_setup():
        try:
            return telegram_bots.setup_manager_webhook()
        except (telegram_bots.TelegramError, kapso.KapsoError) as exc:
            raise HTTPException(exc.status, exc.detail)

    # ---------- pages ----------
    @router.get("/start", include_in_schema=False)
    def start_page():
        return FileResponse(HERE / "start.html", media_type="text/html")

    @router.get("/start.js", include_in_schema=False)
    def start_js():
        return FileResponse(HERE / "start.js", media_type="text/javascript")

    @router.get("/floor.js", include_in_schema=False)
    def floor_js():
        return FileResponse(HERE / "team_floor.js", media_type="text/javascript")

    @router.get("/team", include_in_schema=False)
    def team_page():
        return FileResponse(HERE / "team.html", media_type="text/html")

    @router.get("/start/whatsapp-done", include_in_schema=False)
    def whatsapp_done(tenant: str = "", sig: str = "", phone_number_id: str = "", display_phone_number: str = "", error_code: str = ""):
        """Kapso sends the owner's phone here after the setup link. Only links made by this server are accepted."""
        try:
            good = kapso.signed(tenant, sig)
        except kapso.KapsoError:
            good = False
        if not good or not tenancy.get(tenant):
            return _done_page("This link isn't valid", "<p>Please start again from the setup screen.</p>", False)
        if error_code or not phone_number_id:
            why = {"phone_verification_failed": "The code sent to the phone wasn't accepted.", "link_expired": "The link has expired.",
                   "already_used": "This link was already used.", "waba_limit_reached": "This Facebook account has too many WhatsApp accounts.",
                   "facebook_auth_failed": "Facebook login didn't finish."}.get(error_code, "WhatsApp setup didn't finish.")
            return _done_page("Not connected yet", f"<p>{html.escape(why)}</p><p>Please try the QR code again. QR कोड फिर से स्कैन कीजिए।</p>", False)
        try:
            t = kapso.finish(tenant, phone_number_id, display_phone_number or None)
        except kapso.KapsoError as exc:
            return _done_page("Not connected yet", f"<p>{html.escape(exc.detail)}</p>", False)
        number = html.escape(display_phone_number or "Your number")
        return _done_page("WhatsApp connected", f"<p>{number} is now connected to {html.escape(t.name)}.</p>"
                          f"<p>WhatsApp जुड़ गया। आप यह पेज बंद कर सकते हैं।</p>", True)

    # ---------- Kapso webhook ----------
    def kapso_event(event: str, payload: dict, background: BackgroundTasks) -> None:
        """Runs in a worker thread: it may call Kapso or WhatsApp, which must not hold up other requests."""
        if event == "whatsapp.phone_number.created":
            tid = onboarding.by_kapso_customer((payload.get("customer") or {}).get("id"))
            if tid and payload.get("phone_number_id"):
                try:
                    kapso.finish(tid, str(payload["phone_number_id"]))
                except kapso.KapsoError as exc:
                    if exc.status >= 500:  # Kapso was busy: it sends this event again when we don't answer 200
                        raise HTTPException(503, exc.detail)
                    logger.warning("Kapso number for %s not connected: %s", tid, exc.detail)
            return
        for status in kapso.statuses(event, payload):  # delivery reports for messages we sent
            campaigns.apply_status(status)
            inbox.apply_status(status)
        for e in kapso.echoes(event, payload):  # the owner is writing to this customer themself
            t = tenancy.by_phone_number_id(e["phone_number_id"])
            if t and t.via_kapso and counter.shop(t.id):
                counter.owner_is_talking(t.id, f"{t.id}:wa-{e['to']}")
        for m in kapso.messages(event, payload):
            t = tenancy.by_phone_number_id(m["phone_number_id"])
            if not t or not t.via_kapso or t.status != "active":
                logger.warning("Kapso message for an unknown or paused number ignored")
                continue
            if m["id"] and not db.claim_message(m["id"]):
                continue
            if m["text"] is None:
                if counter.is_quiet(t.id, f"{t.id}:wa-{m['from']}"):  # a photo in the middle of the owner's own chat
                    continue
                background.add_task(send_whatsapp, m["from"], "Sorry, I can read text messages only for now. Please type your question.", t)
                continue
            background.add_task(route_inbound, t.id, m["from"], m["text"], m["name"], m["id"])

    @router.post("/webhook/kapso", include_in_schema=False)
    async def kapso_webhook(request: Request, background: BackgroundTasks):
        body = await request.body()
        if not kapso.verify(body, request.headers.get("X-Webhook-Signature", "")):
            raise HTTPException(401, "Bad signature")
        once = f"kapso:{request.headers.get('X-Idempotency-Key')}"[:200] if request.headers.get("X-Idempotency-Key") else None
        if once:
            with db.connect() as conn:
                if conn.execute("SELECT 1 FROM webhook_events WHERE id = ?", (once,)).fetchone():
                    return {"status": "repeat"}
        try:
            payload = json.loads(body or b"{}")
        except ValueError:
            raise HTTPException(400, "Not JSON")
        event = request.headers.get("X-Webhook-Event") or payload.get("event") or payload.get("type") or ""
        await run_in_threadpool(kapso_event, event, payload, background)
        if once:  # recorded only once handled, so a delivery that failed is tried again by Kapso
            with db.connect() as conn:
                conn.execute("INSERT OR IGNORE INTO webhook_events VALUES (?, ?)", (once, now_ist().isoformat(timespec="seconds")))
        return {"status": "ok"}

    # ---------- Telegram webhooks ----------
    @router.post("/telegram/manager", include_in_schema=False)
    async def telegram_manager(request: Request, background: BackgroundTasks):
        if not telegram_bots.manager_secret_ok(request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")):
            raise HTTPException(401, "Bad secret")
        try:
            update = await request.json()
        except ValueError:
            raise HTTPException(400, "Not JSON")
        if not isinstance(update, dict):
            raise HTTPException(400, "Not a Telegram update")
        if update.get("update_id") is not None and not db.claim_message(f"tg:manager:{update['update_id']}"):
            return {"ok": True}  # Telegram delivered this one already

        def work():
            try:
                channels.on_manager(update)  # marks the step itself
            except telegram_bots.TelegramError as exc:
                logger.error("Telegram manager update failed: %s", exc.detail)
        background.add_task(work)
        return {"ok": True}

    @router.post("/telegram/bot/{tid}", include_in_schema=False)
    async def telegram_bot(tid: str, request: Request, background: BackgroundTasks):
        if not telegram_bots.bot_secret_ok(tid, request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")):
            raise HTTPException(401, "Bad secret")
        t = tenancy.get(tid)
        if not t or t.status != "active":
            return {"ok": True}
        try:
            update = await request.json()
        except ValueError:
            raise HTTPException(400, "Not JSON")
        if not isinstance(update, dict):
            raise HTTPException(400, "Not a Telegram update")
        uid = update.get("update_id")
        if uid is not None and not db.claim_message(f"tg:{tid}:{uid}"):
            return {"ok": True}

        def work():
            try:
                telegram_bots.on_customer_update(t, update, telegram_answer(t, handle_customer))
            except telegram_bots.TelegramError as exc:
                logger.error("Telegram reply for %s failed: %s", tid, exc.detail)
        background.add_task(work)
        return {"ok": True}

    # ---------- missed calls ----------
    @router.api_route("/missed-call/{tid}", methods=["GET", "POST"], include_in_schema=False)
    async def missed_call(tid: str, request: Request, token: str = Query(default="")):
        if not missed_calls.token_ok(tid, token):
            raise HTTPException(401, "Wrong or missing token")
        t = tenancy.get(tid)
        if not t or t.status != "active":
            raise HTTPException(404, "No such business")
        payload: dict = dict(request.query_params)
        if request.method == "POST":
            kind = request.headers.get("content-type", "")
            if "json" in kind:
                try:
                    data = await request.json()
                except ValueError:
                    raise HTTPException(400, "The body isn't valid JSON")
                payload.update(data if isinstance(data, dict) else {})
            else:  # form posts (Exotel and most phone systems) are url-encoded
                payload.update(dict(parse_qsl((await request.body()).decode("utf-8", "replace")[:5000])))
        payload.pop("token", None)
        return await run_in_threadpool(missed_calls.handle, t, payload)  # it sends WhatsApp messages; keep the server free meanwhile

    # ---------- business owner ----------
    @owner.get("/office/data")
    def office_data(t: Tenant = Depends(current_tenant)):
        if t.business_type == "shop":
            raise HTTPException(404, "This shop's office is at /office.")
        return team_office.view(t)

    @owner.get("/missed-calls/setup")
    def missed_setup(t: Tenant = Depends(current_tenant)):
        """The address to paste into the phone system's 'missed call' webhook."""
        return {"webhook": missed_calls.webhook_url(t.id), "template": bool(missed_calls.template()[0]), **missed_calls.today(t.id)}

    router.include_router(platform)
    router.include_router(owner)
    return router
