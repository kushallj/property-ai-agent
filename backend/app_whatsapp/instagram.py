"""Instagram Login webhook and durable, per-business DM queue."""
import hashlib
import hmac
import json
import logging
import os
import random
import threading
import time

import httpx
from fastapi import HTTPException, Request, Response

from src import tenancy
from src.util import db

log = logging.getLogger(__name__)


def accounts():
    settings = json.loads(os.getenv("INSTAGRAM_ACCOUNTS") or "{}")
    return {k: v for k, v in settings.items() if k.isdigit() and v.get("tenant")}


async def callback(request: Request):
    if request.method == "GET":
        query = request.query_params
        token = os.getenv("INSTAGRAM_VERIFY_TOKEN")
        if (token and query.get("hub.mode") == "subscribe"
                and hmac.compare_digest(query.get("hub.verify_token", "").encode(), token.encode())):
            return Response(query.get("hub.challenge", ""), media_type="text/plain")
        raise HTTPException(403, "Verification failed")
    secret = os.getenv("INSTAGRAM_APP_SECRET")
    if not secret:
        raise HTTPException(503, "Instagram is disconnected")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 1024 * 1024:
            raise HTTPException(413, "Event too large")
        raw.extend(chunk)
    signature = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, request.headers.get("x-hub-signature-256", "")):
        raise HTTPException(401, "Invalid signature")
    payload = json.loads(raw)
    if payload.get("object") != "instagram":
        return {"accepted": 0}
    count = 0
    settings = accounts()
    for entry in payload.get("entry", []):
        account = str(entry.get("id", ""))
        if account not in settings:
            continue
        config = settings[account]
        tenant = tenancy.get(config["tenant"])
        if not tenant or tenant.status != "active":
            continue
        with db.connect() as conn:
            for event in entry.get("messaging", []):
                msg = event.get("message") or {}
                sender = str(event.get("sender", {}).get("id", ""))
                received = int(event.get("timestamp") or 0) // 1000
                content = (msg.get("text") or "").strip()
                if (sender == account or not sender.isdigit() or msg.get("is_echo") or not msg.get("mid")
                        or str(event.get("recipient", {}).get("id")) != account
                        or not time.time() - 86400 < received <= time.time() + 300):
                    continue
                auto = config.get("auto_reply") is True and config.get("token") and 0 < len(content) <= 1500
                count += conn.execute("""INSERT OR IGNORE INTO instagram_inbox
                    (tenant,mid,account,sender,message,received,state) VALUES(?,?,?,?,?,?,?)""",
                    (tenant.id, msg["mid"], account, sender, content[:1500] or "Attachment",
                     received, "waiting" if auto else "review")).rowcount
    return {"accepted": count}


def process_one(handle_customer):
    now = int(time.time())
    with db.connect() as conn:
        conn.execute("""UPDATE instagram_inbox SET state='review'
            WHERE state IN ('working','sending') AND due<=?""", (now,))
        event = conn.execute("""UPDATE instagram_inbox SET state='working',due=?,attempts=attempts+1
            WHERE rowid=(SELECT rowid FROM instagram_inbox WHERE state='waiting' AND due<=?
            ORDER BY received,rowid LIMIT 1) RETURNING *""", (now + 300, now)).fetchone()
    if not event:
        return False
    config = accounts().get(event["account"], {})
    tenant = tenancy.get(event["tenant"])
    state, due, reply = "review", 0, event["reply"]
    try:
        if (not tenant or tenant.status != "active" or config.get("tenant") != tenant.id
                or config.get("auto_reply") is not True or not config.get("token")
                or now - event["received"] >= 86400 - 300):
            return True
        if not reply:
            contact = f"ig-{event['account']}-{event['sender']}"
            result = handle_customer(tenant, f"{tenant.id}:{contact}", event["message"],
                                     {"name": contact, "source": "Instagram"}, None, "ig-" + event["mid"])
            reply = result["reply"]
            if not reply or len(reply) > 1000 or result.get("needs_human") or result.get("approval_code") or result.get("media"):
                return True
        with db.connect() as conn:
            conn.execute("UPDATE instagram_inbox SET state='sending',reply=? WHERE tenant=? AND mid=?",
                         (reply, tenant.id, event["mid"]))
        response = httpx.post(f"https://graph.instagram.com/v27.0/{event['account']}/messages",
                              headers={"Authorization": "Bearer " + config["token"]},
                              json={"recipient": {"id": event["sender"]}, "message": {"text": reply}}, timeout=12)
        if response.is_success and response.json().get("message_id"):
            state = "sent"
        elif response.status_code == 429 and event["attempts"] < 5:
            retry = response.headers.get("retry-after", "")
            due = now + max(int(retry) if retry.isdigit() else 0, int(random.uniform(15, 30) * 2 ** event["attempts"]))
            state = "waiting"
    except Exception:
        log.warning("Instagram reply needs review for tenant %s", event["tenant"])
    finally:
        with db.connect() as conn:
            conn.execute("UPDATE instagram_inbox SET state=?,due=?,reply=? WHERE tenant=? AND mid=?",
                         (state, due, reply, event["tenant"], event["mid"]))
    return True


def start(handle_customer):
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                if process_one(handle_customer):
                    continue
            except Exception:
                log.exception("Instagram worker interrupted")
            stop.wait(3)

    threading.Thread(target=loop, name="instagram", daemon=True).start()
    return stop
