import csv
import hashlib
import hmac
import io
import json
import time

import httpx

from app_whatsapp import instagram, server
from src import business, services
from src.util import db
from tests.test_agent import temp_db  # noqa: F401
from tests.test_multi_tenant import add_broker, client  # noqa: F401


def test_answers_need_approval_and_are_isolated(client, monkeypatch):
    tenant, key = add_broker(client, "One")
    other, _ = add_broker(client, "Two")
    question = "What are your opening hours?"
    monkeypatch.setattr(server, "_customer_turn", lambda *args: {"reply": "Weekdays only"})
    assert client.post("/chat", headers=key, json={"thread_id": "t", "message": question}).status_code == 200
    assert business.lookup(tenant, question) is None
    assert client.get("/answers", headers=key).json()[0]["active"] == 0
    assert client.post("/answers", headers=key, json={"question": question, "answer": "Mon to Fri"}).is_success
    reply = client.post("/chat", headers=key, json={"thread_id": "u", "message": " WHAT are your opening HOURS "}).json()
    assert reply["cached"] and reply["reply"] == "Mon to Fri"
    assert business.lookup(other, question) is None
    assert not business.reusable("where is my order")
    assert db.get_usage(tenant)["ai_turns"] == 0
    revision = client.get("/catalogue", headers=key).json()["revision"]
    body = {"revision": revision, "name": "House", "price": 1500000, "listing_id": "a",
            "bhk": 2, "city": "Pune", "locality": "Baner", "carpet_sqft": 900, "possession": "Ready"}
    assert client.post("/catalogue", headers=key, json=body).is_success
    assert client.post("/catalogue", headers=key, json=body).status_code == 409
    assert db.get_listing("a", tenant)["price_inr"] == 1500000
    from src.graph_nodes.database_query_node import describe
    assert "900 sq ft" in describe(db.get_listing("a", tenant))
    assert business.lookup(tenant, question) is None


def test_storefront_preserves_unedited_and_private_columns(client, monkeypatch):
    _, key = add_broker(client, "Shop", business_type="garments")
    seen = []
    monkeypatch.setattr(services, "call", lambda *args, **kw: seen.append(args[3]) or {"entries": 2})
    payload = {"id": "price-list", "title": "Price list", "csv": "item,price,moq,cost\nHat,200,10,99\nShirt,500,30,311"}
    assert client.post("/knowledge", headers=key, json=payload).is_success
    data = client.get("/catalogue", headers=key).json()
    assert "cost" not in str(data)
    body = {"revision": data["revision"], "name": "Hat", "price": 250, "moq": 20}
    assert client.post("/catalogue", headers=key, json=body).is_success
    assert "Hat,250,20,99" in seen[-1]["csv"] and "Shirt,500,30,311" in seen[-1]["csv"]


def test_prospect_export(client, monkeypatch):
    _, key = add_broker(client, "Agency")
    _, other = add_broker(client, "Other")
    calls = []
    def search(q, page):
        calls.append((q, page))
        return [{"href": "https://shop.test/?utm_source=abc", "title": "=bad", "body": "Delhi"},
                {"url": "https://shop.test/#top"}, {"url": "javascript:alert(1)"}]
    monkeypatch.setattr(business, "web_search", search)
    payload = {"name": "Delhi", "query": '"fashion" OR "retailer" -jobs'}
    row = client.post("/research", headers=key, json=payload).json()
    assert row["added"] == 1
    assert client.post("/research", headers=key, json=payload).json()["added"] == 0
    assert calls == [(payload["query"], 1), (payload["query"], 2)]
    path = f"/research/{row['id']}/export.csv"
    assert client.get(path, headers=other).status_code == 404
    data = list(csv.DictReader(io.StringIO(client.get(path, headers=key).text.lstrip("\ufeff"))))
    assert len(data) == 1 and data[0]["business_or_page"] == "'=bad"
    assert data[0]["consent"] == "unverified"
    assert client.post(f"/research/{row['id']}/daily?enabled=true", headers=key).is_success
    with db.connect() as conn:
        conn.execute("UPDATE prospect_lists SET next_search=0")
    assert business.refresh_one() and not business.refresh_one()
    assert calls[-1][1] == 3


def test_instagram_drafts(client, monkeypatch):
    tenant, key = add_broker(client, "Studio")
    monkeypatch.setenv("POSTIZ_ACCOUNTS", json.dumps({tenant: {"key": "test", "integration": "one"}}))
    post = {"caption": "Browse new designs. DM me for sizes.", "image": "https://example.org/hat.jpg"}
    assert client.post("/instagram/check", headers=key, json=post).json()["visible"] == post["caption"]
    draft = client.post("/instagram", headers=key, json=post).json()
    calls = []
    def send(self, url, **kwargs):
        calls.append(kwargs["json"])
        result = [{"postId": "saved"}] if url == "posts" else {"id": "m", "path": post["image"]}
        return httpx.Response(200, json=result, request=httpx.Request("POST", "https://example.org"))
    original = httpx.Client.post
    def intercept(self, url, **kwargs):
        if url in ("posts", "upload-from-url"):
            return send(self, url, **kwargs)
        return original(self, url, **kwargs)
    monkeypatch.setattr(httpx.Client, "post", intercept)
    path = f"/instagram/{draft['id']}/postiz"
    assert client.post(path, headers=key).status_code == 200
    assert calls[-1]["type"] == "draft" and calls[-1]["posts"][0]["integration"]["id"] == "one"
    assert client.post(path, headers=key).status_code == 409


def test_signed_instagram_dm(client, monkeypatch):
    tenant, key = add_broker(client, "Studio")
    monkeypatch.setenv("INSTAGRAM_APP_SECRET", "test")
    monkeypatch.setenv("INSTAGRAM_ACCOUNTS", json.dumps({"123": {"tenant": tenant, "token": "fake", "auto_reply": True}}))
    event = {"sender": {"id": "222"}, "recipient": {"id": "123"}, "timestamp": int(time.time()*1000),
             "message": {"mid": "abc", "text": "Hi"}}
    raw = json.dumps({"object": "instagram", "entry": [{"id": "123", "messaging": [event]}]}).encode()
    sig = {"X-Hub-Signature-256": "sha256=" + hmac.new(b"test", raw, hashlib.sha256).hexdigest()}
    assert client.post("/instagram/webhook", content=raw).status_code == 401
    for count in [1, 0]:
        assert client.post("/instagram/webhook", headers=sig, content=raw).json()["accepted"] == count
    sent = []
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: sent.append(kw["json"]) or httpx.Response(200, json={"message_id": "m"}))
    assert instagram.process_one(lambda *a: {"reply": "Hello"})
    assert not instagram.process_one(None)
    assert sent == [{"recipient": {"id": "222"}, "message": {"text": "Hello"}}]
    assert client.get("/instagram", headers=key).json()["inbox"][0]["state"] == "sent"


def test_construction_feed_exposes_only_reviewed_data(client, monkeypatch):
    monkeypatch.setenv("STELLRONE_READ_TOKEN", "test-feed")
    _, key = add_broker(client, "Stellrone", business_type="construction")
    revision = client.get("/catalogue", headers=key).json()["revision"]
    data = {"revision": revision, "name": "Roof sheet", "price": 75, "unit": "sq ft", "moq": 100}
    assert client.post("/catalogue", headers=key, json=data).is_success
    business.learn("stellrone", "What are your hours?", {"reply": "Needs review"})
    assert client.get("/stellrone/approved", headers=key).status_code == 401
    result = client.get("/stellrone/approved", headers={"Authorization": "Bearer test-feed"}).json()
    assert not result["answers"] and "75 per sq ft" in result["materials"]["roof sheet"]


def test_search_retries_transient_failures(monkeypatch):
    monkeypatch.setenv("SEARXNG_URL", "https://search.example")
    responses = iter([httpx.Response(503), httpx.Response(429, headers={"Retry-After": "2"}),
                      httpx.Response(200, json={"results": [{"url": "https://example.org"}]})])
    delays = []
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: next(responses))
    monkeypatch.setattr(business.time, "sleep", delays.append)
    assert business.web_search("Delhi", 1)[0]["url"] == "https://example.org"
    assert 0 < delays[0] <= 0.5 and delays[1] == 2
    assert business.search_terms('Delhi ("boutique" OR apparel) -jobs') == ['Delhi "boutique" -jobs', 'Delhi apparel -jobs']
