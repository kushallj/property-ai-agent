"""Telegram customers get the same service as WhatsApp ones; counts and webhooks behave after review fixes."""
import hashlib
import hmac
import json
import time
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app_whatsapp import server
from src import inbox, kapso, onboarding, team_office, telegram_bots, tenancy, today
from src.runner import TurnResult
from src.util import db, notify
from src.util.india import IST
from tests.test_agent import temp_db  # noqa: F401  (fixture)
from tests.test_onboarding import PLATFORM, FakeTelegram, setup_shop


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "platform-secret")
    monkeypatch.setenv("PUBLIC_URL", "https://agents.example.in")
    for k in ("KAPSO_API_KEY", "OPENAI_API_KEY", "MISSED_CALL_TEMPLATE"):
        monkeypatch.delenv(k, raising=False)
    return TestClient(server.app)


@pytest.fixture
def tg(monkeypatch):
    fake = FakeTelegram()
    monkeypatch.setattr(telegram_bots.httpx, "post", fake.post)
    return fake


def test_telegram_customer_hears_the_owners_decision(client, temp_db, tg, monkeypatch):
    t, _ = tenancy.create("Singh Properties", business_type="real_estate", broker_whatsapp="+919811022334")
    tenancy.update(t.id, telegram_bot_token="55:bot")
    db.add_approval("AB12", f"{t.id}:tg-777", "Site visit Saturday 11 AM", t.id)
    monkeypatch.setattr(server, "graph", lambda: None)
    monkeypatch.setattr(server, "resume", lambda *a, **kw: TurnResult(reply="Your visit on Saturday at 11 AM is confirmed."))
    out = server.handle_decision(tenancy.get(t.id), "AB12", True)
    assert out["customer_told"]
    assert tg.calls[-1] == ("55:bot", "sendMessage", {"chat_id": "777", "text": "Your visit on Saturday at 11 AM is confirmed."})


def test_owner_is_told_when_the_customer_could_not_be_reached(client, temp_db, monkeypatch):
    t, _ = tenancy.create("Singh Properties", business_type="real_estate", broker_whatsapp="+919811022334")
    db.add_approval("CD34", f"{t.id}:web-1", "Site visit", t.id)
    monkeypatch.setattr(server, "graph", lambda: None)
    monkeypatch.setattr(server, "resume", lambda *a, **kw: TurnResult(reply="Confirmed for Saturday."))
    notify.sent_log.clear()
    server.route_inbound(t.id, "919811022334", "YES CD34", None)
    assert notify.sent_log[-1] == ("919811022334", "Confirmed. Please tell the customer yourself: Confirmed for Saturday.")


def test_each_telegram_conversation_is_its_own_customer_for_the_services(client, temp_db, monkeypatch):
    t, _ = tenancy.create("Kanak Jewellers", business_type="jewellery")
    seen = []
    monkeypatch.setattr(server.services, "turn", lambda kind, tenant, sender, *a, **kw: seen.append(sender) or
                        {"text": "Hello", "needs_human": False, "trace": {}})
    for chat in ("tg-1", "tg-2"):
        server.handle_customer(t, f"{t.id}:{chat}", "Silver payal hai?", {"name": "Rahul", "source": "Telegram"}, reply_to=None)
    assert seen == ["tg-1", "tg-2"]


def test_owner_can_answer_a_telegram_customer_from_the_inbox(client, temp_db, tg):
    t, _ = tenancy.create("Kanak Jewellers", business_type="jewellery")
    t = tenancy.update(t.id, telegram_bot_token="55:bot")
    inbox.add(t, f"{t.id}:tg-88", "Worst service, I want a refund", {"name": "Asha"}, "Complaint", "They're upset", urgent=True)
    chat = inbox.conversations(t)[0]
    assert chat["can_reply"] and chat["blocked"] == ""
    assert inbox.reply(t, chat["thread_id"], chat["last_id"], "Sorry Asha, I'm calling the courier now.")["outcome"] == "sent"
    assert tg.calls[-1][2] == {"chat_id": "88", "text": "Sorry Asha, I'm calling the courier now."}
    tenancy.update(t.id, telegram_bot_token="")
    inbox.add(t, f"{t.id}:tg-89", "Hello?", {}, "Unsure", "x")
    assert "isn't connected" in inbox.conversations(tenancy.get(t.id))[0]["blocked"]


def test_saved_answers_count_as_replies_and_the_setup_chat_does_not(client, temp_db):
    body, key = setup_shop(client)
    t = tenancy.get(body["tenant"])
    client.post(f"/platform/onboarding/{t.id}/try", headers=PLATFORM, json={"message": "What are your timings?"})
    assert team_office.view(t)["desks"][0]["today"] == 0  # the operator's test isn't a customer
    client.post("/chat", headers=key, json={"thread_id": "wa-919800004521", "message": "What are your timings?"})
    assert team_office.view(t)["desks"][0]["today"] == 1


def test_expired_saved_answers_are_listed_to_check_again(client, temp_db):
    body, _ = setup_shop(client)
    t = tenancy.get(body["tenant"])
    with db.connect() as conn:
        conn.execute("UPDATE answers SET updated=? WHERE tenant=?", (int(time.time()) - 31 * 86400, t.id))
    waiting = {w["title"]: w["count"] for w in today.brief(t, datetime.now(IST))["waiting"]}
    assert waiting["Saved answers to check again"] >= 10
    t = tenancy.update(t.id, whatsapp_phone_number_id="1112223334", whatsapp_token="tok")
    assert team_office.view(t)["desks"][0]["line_en"].endswith("0 saved answers ready")


def test_a_kapso_event_that_failed_is_handled_on_redelivery(client, temp_db, monkeypatch):
    monkeypatch.setenv("KAPSO_API_KEY", "kapso-key")
    monkeypatch.setenv("KAPSO_WEBHOOK_SECRET", "wh-secret")
    body, _ = setup_shop(client)
    tenancy.update(body["tenant"], whatsapp_phone_number_id="123456789", whatsapp_provider="kapso")
    msg = {"message": {"id": "wamid.r1", "from": "919800004521", "type": "text", "text": {"body": "What are your timings?"}},
           "conversation": {}, "phone_number_id": "123456789"}
    raw = json.dumps(msg).encode()
    headers = {"X-Webhook-Signature": hmac.new(b"wh-secret", raw, hashlib.sha256).hexdigest(), "X-Webhook-Event": "whatsapp.message.received",
               "X-Idempotency-Key": "evt-r", "Content-Type": "application/json"}
    calls = {"n": 0}
    real = kapso.messages

    def flaky(event, payload):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("database locked")
        return real(event, payload)
    monkeypatch.setattr(kapso, "messages", flaky)
    posted = []
    monkeypatch.setattr(notify.httpx, "post", lambda url, json=None, **kw: posted.append(json) or
                        httpx.Response(200, json={"messages": [{"id": "w"}]}, request=httpx.Request("POST", url)))
    with pytest.raises(RuntimeError):
        client.post("/webhook/kapso", content=raw, headers=headers)
    assert client.post("/webhook/kapso", content=raw, headers=headers).json() == {"status": "ok"}
    assert len(posted) == 1
    assert client.post("/webhook/kapso", content=raw, headers=headers).json() == {"status": "repeat"}


def test_setup_link_is_reused_while_the_owner_has_not_used_it(client, temp_db, monkeypatch):
    from tests.test_onboarding import FakeKapso
    monkeypatch.setenv("KAPSO_API_KEY", "kapso-key")
    fake = FakeKapso()
    monkeypatch.setattr(kapso.httpx, "request", fake.request)
    body, _ = setup_shop(client)
    first = client.post(f"/platform/onboarding/{body['tenant']}/whatsapp-link", headers=PLATFORM, json={}).json()
    second = client.post(f"/platform/onboarding/{body['tenant']}/whatsapp-link", headers=PLATFORM, json={}).json()
    assert first["url"] == second["url"] and second.get("reused")
    assert sum(1 for m, url, *_ in fake.calls if m == "POST" and url.endswith("/setup_links")) == 1
