"""Pages and API for opening a shop's office in one meeting.

  /launch       you, with the platform key: speak or paste, check, open
  /office       the owner: their key travels after # in the link, which browsers never send to a server
  /try/<code>   the shop's customers: no login, a code nobody can guess, and strict limits
"""
from __future__ import annotations

import re
import socket
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from src import campaigns, channels, counter, kapso, missed_calls, office, payments, qr, setup_reader, telegram_bots, tenancy
from src.tenancy import Tenant
from src.util.india import now_ist

PAGES = Path(__file__).with_name("office")
_FILES = {"kit.js": "text/javascript", "floor.js": "text/javascript", "office.js": "text/javascript", "office.css": "text/css"}


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class ReadIn(Input):
    text: str = Field(default="", max_length=20_000)
    url: str = Field(default="", max_length=500)
    answers: dict[str, str] = {}


class Item(Input):
    name: str = Field(min_length=1, max_length=60)
    price: float = Field(gt=0, le=10**9)
    unit: str = Field(default="", max_length=20)


class OpenIn(Input):
    name: str = Field(min_length=1, max_length=60)
    assistant: str = Field(default="Riya", min_length=1, max_length=30)
    trade: str = "other"
    city: str = Field(default="", max_length=60)
    phone: str = Field(default="", max_length=20)
    items: list[Item] = Field(default=[], max_length=300)
    facts: dict[str, str] = {}


class SayIn(Input):
    text: str = Field(min_length=1, max_length=2000)
    lang: str = "hinglish"


class DecideIn(Input):
    yes: Optional[bool] = None
    text: str = Field(default="", max_length=600)
    remember: Optional[bool] = None


class FactIn(Input):
    topic: str
    text: str = Field(default="", max_length=600)


class PracticeIn(Input):
    count: int = Field(default=50, ge=5, le=200)
    seed: int = 7


class CallIn(Input):
    phone: str = Field(min_length=6, max_length=20)


class CustomerIn(Input):
    visitor: str = Field(pattern=r"^[A-Za-z0-9]{20,64}$")
    text: str = Field(min_length=1, max_length=500)
    after: int = 0


def _try(action: Callable):
    try:
        return action()
    except LookupError as exc:
        raise HTTPException(404, str(exc).strip("'\""))
    except (telegram_bots.TelegramError, kapso.KapsoError) as exc:
        raise HTTPException(exc.status, exc.detail)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


# ---------- you, in the client's office ----------
def launch_routes() -> APIRouter:
    r = APIRouter(prefix="/launch")

    @r.post("/read")
    def read(body: ReadIn):
        """What they said, as a shop profile, plus the few questions still worth asking."""
        text = body.text
        if body.url:
            text = _try(lambda: setup_reader.website(body.url)) + "\n" + text
        got = setup_reader.read(text, body.answers)
        return {**got, "text": text[:20_000], "hours_hi": counter.hours_text(got["facts"].get("hours", ""), "hi")}

    @r.post("/open")
    def open_office(body: OpenIn):
        """Creates the business. The key is in the office link once; only its hash is kept."""
        profile = body.model_dump()
        profile["trade"] = body.trade if body.trade in setup_reader.TRADES else "other"
        profile["facts"] = {k: v[:300] for k, v in body.facts.items() if k in setup_reader.TOPICS and v.strip()}
        t, key = _try(lambda: tenancy.create(body.name, business_type="shop", assistant_name=body.assistant, notes="Opened from /launch"))
        code = counter.open_shop(t, profile)
        return {"id": t.id, "office": f"/office#k={key}", "customer": f"/try/{code}"}

    return r


# ---------- the owner ----------
def _base(request: Request) -> str:
    """An address a phone can open: the public one, else this computer on the same Wi-Fi."""
    if kapso.address():
        return kapso.address()
    url = str(request.base_url).rstrip("/")
    if request.url.hostname in ("localhost", "127.0.0.1", "::1"):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                s.connect(("10.255.255.255", 1))  # sends nothing; it only picks the network card
                return url.replace(request.url.hostname, s.getsockname()[0])
            except OSError:
                pass
    return url


def office_routes(current: Callable) -> APIRouter:
    r = APIRouter(prefix="/office")

    def shop(t: Tenant = Depends(current)) -> Tenant:
        if not counter.shop(t.id):
            raise HTTPException(404, "This business has no office yet. Open one from /launch.")
        return t

    @r.get("/state")
    def state(request: Request, response: Response, since: int = 0, t: Tenant = Depends(shop)):
        response.headers["Cache-Control"] = "no-store"
        s = office.state(t, since)
        link = f"{_base(request)}/try/{s['shop']['code']}"
        s["calls"]["webhook"] = missed_calls.webhook_url(t.id, _base(request))
        return {**s, "link": link, "same_wifi": not kapso.address(), "channels": channels.status(t), "now": now_ist().isoformat(timespec="seconds")}

    @r.get("/qr")
    def code(request: Request, what: str = "shop", t: Tenant = Depends(shop), x_api_key: str = Header(default="")):
        """The customers' link, or the owner's own office link made from the key they already sent."""
        if what == "office":
            if not x_api_key.startswith(f"bm_{t.id}_"):  # never put the platform key in a picture
                raise HTTPException(403, "Only the owner's own link can be shown")
            link = f"{_base(request)}/office#k={x_api_key}"
        else:
            link = f"{_base(request)}/try/{counter.shop(t.id)['code']}"
        return Response(qr.svg(link), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})

    @r.post("/say")
    def say(body: SayIn, t: Tenant = Depends(shop)):
        return _try(lambda: office.owner_says(t, body.text, body.lang if body.lang in counter._LANGS else "hinglish"))

    @r.post("/asks/{no}")
    def decide(no: int, body: DecideIn, t: Tenant = Depends(shop)):
        return _try(lambda: office.decide(t, no, body.yes, body.text, body.remember))

    @r.post("/facts")
    def fact(body: FactIn, t: Tenant = Depends(shop)):
        if body.topic not in setup_reader.TOPICS and body.topic != "price":
            raise HTTPException(400, "Unknown topic")
        office.set_fact(t.id, body.topic, body.text)
        return {"ready": setup_reader.ready(counter.shop(t.id)["profile"])}

    @r.post("/practice")
    def practice(body: PracticeIn, t: Tenant = Depends(shop)):
        return office.practice(counter.shop(t.id)["profile"], body.count, body.seed)

    @r.get("/report")
    def report(lang: str = "hinglish", t: Tenant = Depends(shop)):
        return {"text": office.report(t, lang if lang in counter._LANGS else "hinglish")}

    @r.get("/chat")
    def chat(thread_id: str, t: Tenant = Depends(shop)):
        return office.chat(t.id, thread_id)

    @r.post("/followed")
    def followed(body: dict, t: Tenant = Depends(shop)):
        office.followed(t, str(body.get("thread_id", ""))[:200])
        return {"ok": True}

    @r.post("/reminded/{invoice}")
    def reminded(invoice: int, t: Tenant = Depends(shop)):
        _try(lambda: payments.contacted(t.id, invoice, "WhatsApp"))
        return {"ok": True}

    @r.post("/paid/{invoice}")
    def paid(invoice: int, t: Tenant = Depends(shop)):
        """Everything this customer owes has been paid."""
        def settle():
            c = next((c for c in payments.customers(t.id) if c["id"] == invoice), None)
            if not c:
                raise LookupError("That entry is already settled.")
            for x in c["invoices"]:
                payments.record_payment(t.id, x["id"], x["left"], now_ist().date(), "Marked paid in the office")
        _try(settle)
        return {"ok": True}

    @r.post("/telegram")
    def telegram(t: Tenant = Depends(shop)):
        return {"url": _try(lambda: channels.telegram_link(t))}

    @r.post("/whatsapp")
    def whatsapp(body: dict, t: Tenant = Depends(shop)):
        return {"url": _try(lambda: channels.whatsapp_link(t, str(body.get("lang", "hi"))))}

    @r.post("/whatsapp/check")
    def whatsapp_check(t: Tenant = Depends(shop)):
        return {"connected": _try(lambda: kapso.check(t))}

    @r.post("/missed")
    def missed(body: CallIn, t: Tenant = Depends(shop)):
        """The owner adds a call by hand, for a shop whose phone doesn't report them."""
        phone = campaigns.normalize_phone(body.phone)
        if not phone:
            raise HTTPException(400, "That phone number doesn't look right. Use 10 digits.")
        return missed_calls.handle(t, {"caller": phone})

    @r.post("/missed/{call}/done")
    def called_back(call: int, t: Tenant = Depends(shop)):
        missed_calls.done(t.id, call)
        return {"ok": True}

    return r


# ---------- customers, with no login ----------
class Limit:
    """At most `most` in `seconds` for each name. Forgets names when there are too many."""

    def __init__(self, most: int, seconds: float):
        self.most, self.seconds, self.seen, self.lock = most, seconds, {}, threading.Lock()

    def ok(self, name: str) -> bool:
        now = time.monotonic()
        with self.lock:
            if len(self.seen) > 5000:
                self.seen = {k: v for k, v in self.seen.items() if v and now - v[-1] < self.seconds}
            hits = self.seen.setdefault(name, deque())
            while hits and now - hits[0] > self.seconds:
                hits.popleft()
            if len(hits) >= self.most:
                return False
            hits.append(now)
            return True


def _address(request: Request) -> str:
    """Who is calling. Online, every request comes from the host's proxy, which names the real caller first in this header.
    A caller can fake it, so the limits per visitor and per shop don't depend on it."""
    if kapso.address() and (named := request.headers.get("x-forwarded-for")):
        return named.split(",")[0].strip()[:60]
    return request.client.host if request.client else ""


def public_routes(handle: Callable) -> APIRouter:
    r = APIRouter()
    visitor, address, whole_shop, looks = Limit(15, 60), Limit(60, 60), Limit(900, 3600), Limit(240, 60)

    def shop(code: str) -> Tenant:
        tid = counter.by_code(code) if re.fullmatch(r"[A-Za-z0-9]{6,20}", code) else None
        t = tenancy.get(tid) if tid else None
        if not t or t.status != "active":
            raise HTTPException(404, "This shop link isn't active.")
        return t

    def page(name: str) -> FileResponse:
        return FileResponse(PAGES / name, media_type="text/html", headers={"Referrer-Policy": "no-referrer", "X-Frame-Options": "SAMEORIGIN", "Cache-Control": "no-cache"})

    @r.get("/launch", include_in_schema=False)
    def launch_page():
        return page("launch.html")

    @r.get("/office", include_in_schema=False)
    def office_page():
        return page("office.html")

    @r.get("/office-files/{name}", include_in_schema=False)
    def files(name: str):
        if name not in _FILES:
            raise HTTPException(404)
        return FileResponse(PAGES / name, media_type=_FILES[name], headers={"Cache-Control": "no-cache"})

    @r.get("/try/{code}", include_in_schema=False)
    def try_page(code: str):
        return page("try.html")

    @r.get("/try/{code}/info")
    def info(code: str):
        t = shop(code)
        p = counter.shop(t.id)["profile"]
        return {"name": t.name, "assistant": t.assistant_name or "Riya", "city": p["city"], "items": [i["name"] for i in p["items"] if not i.get("out")][:3],
                "topics": [x for x in setup_reader.TRADES[p["trade"]][3].split() if x in p["facts"]][:3], "booking": p["trade"] in counter.BY_BOOKING}

    @r.post("/try/{code}/say")
    def say(code: str, body: CustomerIn, request: Request):
        t = shop(code)
        if not (visitor.ok(body.visitor) and address.ok(_address(request)) and whole_shop.ok(t.id)):
            raise HTTPException(429, "Too many messages. Please wait a minute.")
        thread = f"{t.id}:web-{body.visitor}"
        handle(t, thread, body.text, {"source": "Website"}, None)
        return {"messages": office.chat(t.id, thread, body.after)}

    @r.get("/try/{code}/new")
    def new(code: str, visitor: str, request: Request, after: int = 0):
        t = shop(code)
        if not re.fullmatch(r"[A-Za-z0-9]{20,64}", visitor):
            raise HTTPException(400, "Bad visitor")
        if not looks.ok(_address(request)):
            raise HTTPException(429, "Please wait a minute.")
        return {"messages": office.chat(t.id, f"{t.id}:web-{visitor}", after)}

    return r
