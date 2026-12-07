"""Photo routes in the Python app. Shrinking and storage are tested in the Rust services."""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

import run
from app_whatsapp import server
from src.util import notify
from tests.test_agent import temp_db  # noqa: F401  (fixture)

H = {"X-API-Key": "k"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "k")
    monkeypatch.setenv("SERVICE_TOKEN", "s" * 40)
    calls = []
    monkeypatch.setattr(server.services, "call", lambda *a, **k: calls.append(a) or {"ok": True})
    c = TestClient(server.app)
    c.calls = calls
    return c


def test_upload_sends_the_file_itself_to_the_service(client):
    r = client.post("/photos/Cotton kurti", content=b"\xff\xd8jpegbytes", headers={**H, "Content-Type": "image/jpeg"})
    assert r.status_code == 200
    service, method, path, body = client.calls[0]
    assert (service, method, path, body) == ("knowledge", "POST", "/v1/default/photos/Cotton%20kurti", (b"\xff\xd8jpegbytes", "image/jpeg"))


@pytest.mark.parametrize("encoded", ["Cotton%20kurti", "Kurti%20%2F%20dupatta"])
def test_photo_upload_and_delete_keep_the_product_in_one_segment(client, encoded):
    assert client.post(f"/photos/{encoded}", content=b"image", headers=H).status_code == 200
    assert client.delete(f"/photos/{encoded}", headers=H).status_code == 200
    path = f"/v1/default/photos/{encoded}"
    assert [call[:3] for call in client.calls] == [
        ("knowledge", "POST", path), ("knowledge", "DELETE", path),
    ]


def test_upload_limits(client):
    assert client.post("/photos/x", content=b"", headers=H).status_code == 400
    assert client.post("/photos/x", content=b"0" * 15_000_001, headers=H).status_code == 413
    assert client.post("/photos/x", content=b"1").status_code == 401
    assert client.calls == []


def test_a_slash_in_a_product_name_cannot_reach_another_route(client):
    r = client.delete("/photos/a%2F..%2F..%2Fdocs", headers=H)
    # either refused outright, or passed on still encoded as one name
    assert r.status_code == 404 and client.calls == [] or client.calls[-1][2] == "/v1/default/photos/a%2F..%2F..%2Fdocs"


@pytest.mark.parametrize("path", ["/media/default/../../etc.jpg", "/media/Default/a.jpg", "/media/default/a.png", "/media/default/a b.jpg", "/media/x/%2e%2e.jpg"])
def test_media_only_serves_photo_names(client, path, monkeypatch):
    monkeypatch.setattr(server.httpx, "get", lambda *a, **k: pytest.fail("must not be fetched"))
    assert client.get(path).status_code == 404


def test_media_is_public_and_cached_forever(client, monkeypatch):
    seen = []

    class R:
        status_code, content = 200, b"jpeg"
    monkeypatch.setattr(server.httpx, "get", lambda url, **k: seen.append((url, k["headers"])) or R())
    r = client.get("/media/asha/cotton-kurti-0a1b.jpg")
    assert (r.status_code, r.content, r.headers["content-type"]) == (200, b"jpeg", "image/jpeg")
    assert "immutable" in r.headers["cache-control"]
    assert seen[0][0].endswith("/v1/media/asha/cotton-kurti-0a1b.jpg") and seen[0][1]["Authorization"] == "Bearer " + "s" * 40


def test_customers_get_the_photos_on_whatsapp(monkeypatch):
    monkeypatch.setenv("SERVICE_TOKEN", "s" * 40)
    monkeypatch.setattr(server.services, "turn", lambda *a: {"text": "Here is what it looks like:", "needs_human": False,
        "media": [{"url": "https://x/media/asha/a.jpg", "caption": "Cotton kurti"}], "trace": {"outcome": "photo"}})
    t = replace(server.tenancy.get("default"), business_type="garments")
    notify.sent_log.clear()
    r = server.handle_customer(t, "default:c", "kurti photo", {"phone": "+919800000000"}, "919800000000", "m1")
    assert r["media"][0]["caption"] == "Cotton kurti"
    assert notify.sent_log == [("919800000000", "Here is what it looks like:"), ("919800000000", "[image https://x/media/asha/a.jpg] Cotton kurti")]


def test_the_photo_store_gets_its_address_and_only_its_own_keys():
    env = {"PATH": "p", "ADMIN_API_KEY": "a", "SVC_LLM_URL": "u", "SVC_LLM_MODEL": "m", "RENDER_EXTERNAL_URL": "https://app.onrender.com/",
           "R2_BUCKET": "b", "R2_SECRET_ACCESS_KEY": "secret", "R2_ACCESS_KEY_ID": "id", "R2_ACCOUNT_ID": "acc", "R2_PUBLIC_URL": "https://pub"}
    by = {n: run.child_env(n, env, "t" * 64) for n in run.NAMES}
    assert by["knowledge"]["PUBLIC_URL"] == "https://app.onrender.com"
    assert by["knowledge"]["R2_SECRET_ACCESS_KEY"] == "secret"
    assert not any(k.startswith("R2_") for n in ("work", "assistant") for k in by[n])
    assert run.child_env("knowledge", {**env, "PORT": "9", "RENDER_EXTERNAL_URL": ""}, "t")["PUBLIC_URL"] == "http://127.0.0.1:9"


def test_the_dashboard_has_the_photo_section():
    page = TestClient(server.app).get("/admin").text
    assert "Product photos" in page and "Use in campaign" in page


def test_a_photo_whatsapp_refuses_is_handed_to_the_broker(monkeypatch):
    monkeypatch.setenv("SERVICE_TOKEN", "s" * 40)
    monkeypatch.setattr(server.services, "turn", lambda *a: {"text": "Here is what it looks like:", "needs_human": False,
        "media": [{"url": "https://x/a.jpg", "caption": "Cotton kurti"}], "trace": {}})
    monkeypatch.setattr(server, "send_whatsapp_image", lambda *a: False)
    monkeypatch.setattr(server, "send_whatsapp", lambda *a: True)
    told = []
    monkeypatch.setattr(server, "notify_broker", lambda text, t: told.append(text))
    ready = replace(server.tenancy.get("default"), business_type="garments", whatsapp_phone_number_id="1", whatsapp_token="x")
    server.handle_customer(ready, "default:c", "kurti photo", {"phone": "+919800000000"}, "919800000000", "m1")
    assert len(told) == 1 and "Cotton kurti" in told[0] and "+919800000000" in told[0]
    told.clear()  # without a WhatsApp number nothing was really sent, so there is nothing to report
    server.handle_customer(replace(ready, whatsapp_phone_number_id=None, whatsapp_token=None), "default:c", "kurti photo", {}, "91", "m2")
    assert told == [] or "WhatsApp" not in told[0]


def test_the_longest_photo_name_is_served(client, monkeypatch):
    class R:
        status_code, content = 200, b"jpeg"
    monkeypatch.setattr(server.httpx, "get", lambda *a, **k: R())
    # the case CodeRabbit found: an 80-character name, a hyphen and a 20-character hash
    longest = "a" * 80 + "-" + "1" * 20 + ".jpg"
    assert client.get(f"/media/asha/{longest}").status_code == 200


def test_shrinking_a_photo_does_not_hold_up_other_requests(client, monkeypatch):
    """The upload runs in a worker thread. Called on the event loop it would stall WhatsApp webhooks."""
    import asyncio
    where = []

    def call(*a, **k):
        try:
            asyncio.get_running_loop()
            where.append("event loop")
        except RuntimeError:
            where.append("worker thread")
        return {"ok": True}
    monkeypatch.setattr(server.services, "call", call)
    assert client.post("/photos/Kurti", content=b"jpeg", headers=H).status_code == 200
    assert where == ["worker thread"]
