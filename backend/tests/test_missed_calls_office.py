"""Missed call to WhatsApp, and the office view of the agents at their desks."""
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app_whatsapp import server
from src import campaigns, inbox, missed_calls, team_office, tenancy
from src.util import notify
from src.util.india import now_ist
from tests.test_agent import temp_db  # noqa: F401  (fixture)
from tests.test_onboarding import PLATFORM, SHOP, setup_shop


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "platform-secret")
    monkeypatch.setenv("PUBLIC_URL", "https://agents.example.in")
    for k in ("MISSED_CALL_TEMPLATE", "KAPSO_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    return TestClient(server.app)


@pytest.fixture
def connected(client, temp_db, monkeypatch):
    """A shop with WhatsApp connected; every send is captured instead of going to Meta."""
    body, key = setup_shop(client)
    t = tenancy.update(body["tenant"], whatsapp_phone_number_id="1112223334", whatsapp_token="tok")
    sent = []

    def post(url, json=None, headers=None, timeout=None):
        sent.append(json)
        return httpx.Response(200, json={"messages": [{"id": f"w{len(sent)}"}]}, request=httpx.Request("POST", url))
    monkeypatch.setattr(notify.httpx, "post", post)
    return t, key, sent


def call(client, t, token=None, **payload):
    return client.post(f"/missed-call/{t.id}", params={"token": token or missed_calls.token(t.id)}, json=payload)


def test_missed_call_needs_the_shops_own_token(client, connected):
    t, _, _ = connected
    assert call(client, t, token="nope", caller="9800004521").status_code == 401
    other, _ = setup_shop(client, text="Gupta Building Materials\nCement ₹380/bag")
    assert client.post(f"/missed-call/{t.id}", params={"token": missed_calls.token(other["tenant"])}, json={"caller": "9800004521"}).status_code == 401


def test_outside_the_window_without_a_template_only_the_owner_is_told(client, connected):
    t, _, sent = connected
    r = call(client, t, caller="098000 04521", status="no-answer").json()
    assert r == {"outcome": "owner_only", "phone": "+919800004521"}
    assert [m["to"] for m in sent] == ["919811022334"] and "call them back" in sent[0]["text"]["body"]
    assert call(client, t, caller="9800004521").json()["outcome"] == "skipped"  # once a day


def test_template_is_used_outside_the_window(client, connected, monkeypatch):
    t, _, sent = connected
    monkeypatch.setenv("MISSED_CALL_TEMPLATE", "missed_call_hi:hi")
    assert call(client, t, From="+919800004521").json()["outcome"] == "template"
    tpl = sent[0]
    assert tpl["type"] == "template" and tpl["template"]["name"] == "missed_call_hi" and tpl["template"]["language"]["code"] == "hi"
    assert tpl["template"]["components"][0]["parameters"][0]["text"] == t.name
    assert "sent them a WhatsApp" in sent[1]["text"]["body"]


def test_inside_the_window_the_assistant_writes_to_them(client, connected):
    t, _, sent = connected
    inbox.seen(t.id, "919800004521", now_ist() - timedelta(hours=2))
    assert call(client, t, caller_number="9800004521").json()["outcome"] == "messaged"
    assert sent[0]["to"] == "919800004521" and "Sorry we missed your call" in sent[0]["text"]["body"]


def test_answered_calls_and_opted_out_callers_are_left_alone(client, connected):
    t, _, sent = connected
    assert call(client, t, caller="9800004521", status="completed").json()["outcome"] == "ignored"
    campaigns.opt_out("919822233344", tenant_id=t.id)
    assert call(client, t, caller="9822233344").json()["outcome"] == "skipped"
    assert call(client, t).json()["outcome"] == "ignored"
    assert sent == []


def test_form_posts_from_phone_systems_work(client, connected):
    t, _, _ = connected
    r = client.post(f"/missed-call/{t.id}?token={missed_calls.token(t.id)}", data={"CallFrom": "09800004521", "DialCallStatus": "no-answer"})
    assert r.json()["outcome"] == "owner_only"


def test_owner_can_read_their_webhook_address(client, connected):
    t, key, _ = connected
    r = client.get("/missed-calls/setup", headers=key).json()
    assert r["webhook"] == missed_calls.webhook_url(t.id) and r["template"] is False


def test_office_shows_each_desk_and_today(client, connected):
    t, key, _ = connected
    client.post("/chat", headers=key, json={"thread_id": "wa-919800004521", "message": "What are your timings?"})
    call(client, t, caller="9800004521")
    assert client.get("/office/data").status_code == 401
    v = client.get("/office/data", headers=key).json()
    assert v["business"] == "Shree Balaji Fashions" and v["channels"]["whatsapp"]
    keys = [d["key"] for d in v["desks"]]
    assert keys == ["reception", "catalogue", "kyc", "missed_calls", "campaigns", "accounts", "manager"]
    missed = next(d for d in v["desks"] if d["key"] == "missed_calls")
    assert missed["line_en"] == "0 of 1 missed callers messaged" and missed["waiting"] == 1 and missed["state"] == "waiting"
    assert any(e["desk"] == "missed_calls" for e in v["feed"])
    assert v["unread"] == []
    assert client.get("/office").status_code == 200 and client.get("/start").status_code == 200


def test_office_says_when_no_channel_is_connected(client, temp_db):
    body, key = setup_shop(client, text=SHOP)
    reception = client.get("/office/data", headers=key).json()["desks"][0]
    assert reception["state"] == "off" and "Waiting for WhatsApp" in reception["line_en"]


def test_property_office_has_its_own_desks(temp_db):
    t, _ = tenancy.create("Singh Properties", business_type="real_estate")
    keys = [d["key"] for d in team_office.view(t)["desks"]]
    assert keys[:3] == ["reception", "leads", "visits"]


def test_a_bad_body_from_the_phone_system_is_a_400_not_a_crash(client, connected):
    t, _, _ = connected
    r = client.post(f"/missed-call/{t.id}", params={"token": missed_calls.token(t.id)}, content=b"{not json",
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 400
