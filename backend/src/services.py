"""Client for the Rust services. With SERVICES_TOKEN unset they are off and nothing else changes."""
from __future__ import annotations

import os
import re
from typing import Any, Optional
from urllib.parse import quote

import httpx


class ServiceError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


URLS = {"knowledge": "http://127.0.0.1:8101", "work": "http://127.0.0.1:8102", "assistant": "http://127.0.0.1:8103"}
MAX_AUDIO = 5_000_000


def enabled() -> bool:
    return len(os.getenv("SERVICE_TOKEN", "")) >= 32


def call(service: str, method: str, path: str, body: Any = None, timeout: float = 60) -> Any:
    if not enabled():
        raise ServiceError(503, "The business services are not switched on for this server")
    base = os.getenv(f"{service.upper()}_URL", URLS[service]).rstrip("/")
    args: dict = {"json": body} if body is not None and not isinstance(body, tuple) else {}
    headers = {"Authorization": f"Bearer {os.environ['SERVICE_TOKEN']}"}
    if isinstance(body, tuple):
        args["content"], headers["Content-Type"] = body
    try:
        r = httpx.request(method, base + path, headers=headers, timeout=timeout, **args)
    except httpx.HTTPError:
        raise ServiceError(503, f"The {service} service is not reachable") from None
    if r.status_code >= 400:
        detail = r.json().get("detail") if "json" in r.headers.get("content-type", "") else None
        raise ServiceError(r.status_code if r.status_code in (400, 404) else 503, detail or f"The {service} service failed")
    return r.json()


def health() -> dict:
    if not enabled():
        return {"enabled": False, "services": {}}
    out = {}
    for name, url in URLS.items():
        try:
            ok = httpx.get(os.getenv(f"{name.upper()}_URL", url).rstrip("/") + "/health", timeout=3).status_code == 200
        except httpx.HTTPError:
            ok = False
        out[name] = "up" if ok else "down"
    return {"enabled": True, "services": out}


def turn(kind: str, tenant: str, sender: str, text: str, message_id: str, trade: Optional[str] = None) -> dict:
    """`trade` is the client's business type; it picks the services' rules pack (garments when missing)."""
    body = {"from": sender, "text": text, "message_id": message_id}
    if trade:
        body["trade"] = trade
    return call("assistant", "POST", f"/v1/{quote(tenant)}/{kind}", body, timeout=90)


def transcribe(audio: bytes, mime: str) -> str:
    return call("assistant", "POST", "/v1/transcribe", (audio, mime), timeout=90)["text"]


def whatsapp_voice(media_id: str, token: Optional[str]) -> tuple[bytes, str]:
    """Download a voice note from Meta. The token only ever goes to Meta's own hosts."""
    if not token or not re.fullmatch(r"\d{1,40}", media_id or ""):
        raise ServiceError(400, "That voice note can't be read")
    auth = {"Authorization": f"Bearer {token}"}
    try:
        with httpx.Client(timeout=20) as c:
            meta = c.get(f"https://graph.facebook.com/{os.getenv('WHATSAPP_API_VERSION', 'v21.0')}/{media_id}", headers=auth).raise_for_status().json()
            url = httpx.URL(meta["url"])
            if url.scheme != "https" or not url.host.endswith((".fbsbx.com", ".facebook.com", ".whatsapp.net")):
                raise ServiceError(400, "That voice note can't be read")
            if int(meta.get("file_size", 0)) > MAX_AUDIO:
                raise ServiceError(400, "Please keep voice notes under 2 minutes.")
            audio = c.get(url, headers=auth).raise_for_status().content
    except (httpx.HTTPError, KeyError, ValueError):
        raise ServiceError(503, "The voice note couldn't be downloaded") from None
    return audio, meta.get("mime_type", "audio/ogg").split(";")[0]
