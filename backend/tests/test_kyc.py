"""Buyer KYC routes in the Python app. The KYC rules themselves are tested in the Rust services."""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

import run
from app_whatsapp import server
from tests.test_agent import temp_db  # noqa: F401  (fixture)

H = {"X-API-Key": "k"}
ROW = {"customer": "+919800000000", "step": "done", "check": "verified", "gstin": "27AAPFU0939F1ZV", "state": "Maharashtra",
       "firm": "=HYPERLINK(\"x\")", "registration": {"legal_name": "ASHA TEXTILES PVT LTD", "trade_name": "", "status": "Active", "address": ""},
       "name_mismatch": False, "address": "12 Ring Road, Surat", "city": "Surat", "transport": "VRL", "updated": "2026-12-02"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "k")
    calls = []
    monkeypatch.setattr(server.services, "call", lambda *a, **k: calls.append(a) or ([ROW] if a[1] == "GET" else {"deleted": a[2]}))
    c = TestClient(server.app)
    c.calls = calls
    return c


def test_kyc_needs_the_shops_key(client):
    assert client.get("/kyc").status_code == 401
    assert client.get("/kyc.csv").status_code == 401
    assert client.delete("/kyc/x").status_code == 401
    assert client.calls == []


def test_kyc_list_and_delete_go_to_this_shop_only(client):
    assert client.get("/kyc", headers=H).json() == [ROW]
    assert client.calls[-1][:3] == ("assistant", "GET", "/v1/default/kyc")
    client.delete("/kyc/+919800000000", headers=H)
    assert client.calls[-1][:3] == ("assistant", "DELETE", "/v1/default/kyc/%2B919800000000")


def test_kyc_export_is_safe_to_open_in_excel(client):
    r = client.get("/kyc.csv", headers=H)
    assert r.headers["content-type"].startswith("text/csv") and "buyer-kyc.csv" in r.headers["content-disposition"]
    lines = r.text.splitlines()
    assert lines[0].startswith("customer,firm,gstin")
    assert "'=HYPERLINK" in lines[1], "a formula in a firm name must not run in Excel"
    assert "'+919800000000" in lines[1] and "ASHA TEXTILES PVT LTD" in lines[1]
    cells = next(__import__("csv").reader([lines[1]]))
    assert cells[5] == "no", "name mismatch reads yes or no"
    assert all(c == "" or c[0] != "'" or c[1:2] in "=+-@" for c in cells), f"no stray quote on plain or empty cells: {cells}"


def test_the_owner_gets_the_specific_kyc_note(monkeypatch):
    monkeypatch.setenv("SERVICE_TOKEN", "s" * 40)
    monkeypatch.setattr(server.services, "turn", lambda *a: {"text": "Dhanyavaad", "needs_human": True, "trace": {"outcome": "kyc"},
        "owner_note": "KYC done for +91: Asha Textiles 27AAPFU0939F1ZV, Surat. GST verified on the portal."})
    told = []
    monkeypatch.setattr(server, "notify_broker", lambda text, t: told.append(text))
    t = replace(server.tenancy.get("default"), business_type="garments")
    server.handle_customer(t, "default:c", "VRL, Surat", {"phone": "+919800000000"}, None, "m1")
    assert told[0].startswith("KYC done for +91: Asha Textiles") and "+919800000000" in told[0]


def test_kyc_completion_is_only_acknowledged_after_owner_delivery(monkeypatch):
    monkeypatch.setenv("SERVICE_TOKEN", "s" * 40)
    monkeypatch.setattr(server.services, "turn", lambda *a: {
        "text": "Details saved", "needs_human": True, "trace": {"outcome": "kyc"},
        "owner_note": "KYC done", "kyc_completion_id": "kyc-event",
    })
    replies = iter([False, True])
    monkeypatch.setattr(server, "notify_broker", lambda *a: next(replies))
    calls = []
    monkeypatch.setattr(server.services, "call", lambda *a, **k: calls.append(a))
    t = replace(server.tenancy.get("default"), business_type="garments")
    lead = {"phone": "+919800000000"}
    server.handle_customer(t, "default:c", "VRL, Surat", lead, None, "m1")
    assert not calls
    server.handle_customer(t, "default:c", "Thanks", lead, None, "m2")
    assert calls == [("assistant", "POST", "/v1/default/kyc-completion/ack", {
        "customer": lead["phone"], "request_id": "kyc-event",
    })]


def test_gst_service_settings_reach_only_the_assistant(tmp_path):
    for n in run.NAMES:
        run.program(tmp_path, n).write_bytes(b"")
    env = {"PATH": "p", "ADMIN_API_KEY": "a", "SVC_LLM_URL": "u", "SVC_LLM_MODEL": "m", "GST_VERIFY_URL": "https://gsp/{gstin}", "GST_VERIFY_KEY": "secret"}
    by = {s.name: s.env for s in run.plan(env, tmp_path)[1]}
    assert by["assistant"]["GST_VERIFY_KEY"] == "secret"
    assert "GST_VERIFY_KEY" not in by["knowledge"] and "GST_VERIFY_KEY" not in by["work"]


def test_the_dashboard_has_the_kyc_section():
    page = TestClient(server.app).get("/admin").text
    assert "Buyer KYC" in page and "Export CSV" in page
