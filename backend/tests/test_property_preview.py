from fastapi.testclient import TestClient

from app_whatsapp import server
from src import property_leads, property_search, services, tenancy
from src.util import db
from src.util.lead_scoring import score_lead
from tests.test_agent import temp_db  # noqa: F401  (fixture)


def test_property_preview_uses_the_authenticated_brokers_inventory(temp_db, monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "platform-test-key")
    broker, key = tenancy.create("Pune broker", tenant_id="pune-broker")
    db.replace_listings(
        broker.id,
        "listing_id,project,city,locality,bhk,carpet_sqft,price_inr,ready_to_move\n"
        "mine,Green Park,Pune,Baner,3,1200,9800000,yes\n"
        "fractional,Fractional area,Pune,Baner,3,1200.5,9800000,yes\n"
        "incomplete,Needs a price,Pune,Baner,3,1200,,yes\n",
    )
    calls = []
    monkeypatch.setattr(server.services, "call", lambda *args, **kwargs: calls.append(args) or {"matches": []})
    client = TestClient(server.app)
    path = "/listings/rust-preview"
    criteria = {"city": "Pune", "bhk": 3, "max_price": 10_000_000}
    assert client.post(path, json=criteria).status_code == 401
    response = client.post(path, json=criteria, headers={"X-API-Key": key, "X-Tenant": "default"})
    assert response.status_code == 200
    assert response.json()["skipped_listings"] == 2
    [(service, method, route, payload)] = calls
    assert (service, method, route) == ("assistant", "POST", "/v1/pune-broker/property/search")
    assert [row["listing_id"] for row in payload["listings"]] == ["mine"]


def test_per_broker_shadow_pilot_and_fallback(monkeypatch, caplog):
    monkeypatch.setenv("SERVICE_TOKEN", "s" * 40)
    monkeypatch.setenv("PROPERTY_RUST_SHADOW", "shadow")
    monkeypatch.setenv("PROPERTY_RUST_PILOTS", "pilot")
    baseline = ([{"listing_id": "python"}], "baseline")
    row = {"listing_id": "rust", "builder": "Builder"}
    calls = []
    monkeypatch.setattr(db, "search_listings", lambda criteria, tenant_id: baseline)

    def rust(tenant_id, criteria, *, live):
        assert live
        calls.append(tenant_id)
        if criteria.get("offline"):
            raise services.ServiceError(503, "offline")
        return {"matches": [{"listing_id": "rust"}], "note": "rust note"}, {"rust": row}

    monkeypatch.setattr(property_search, "rust_search", rust)
    with caplog.at_level("INFO", logger=property_search.__name__):
        assert property_search.search({}, "shadow") == baseline
    assert "same_order=False" in caplog.text
    assert property_search.search({}, "pilot") == ([row], "rust note")
    assert property_search.search({"offline": True}, "pilot") == baseline
    assert property_search.search({}, "other") == baseline
    assert calls == ["shadow", "pilot", "pilot"]


def test_fractional_carpet_area_falls_back_to_python_in_live_search(temp_db, monkeypatch):
    monkeypatch.setenv("SERVICE_TOKEN", "s" * 40)
    monkeypatch.setenv("PROPERTY_RUST_PILOTS", "default")
    db.replace_listings(
        "default",
        "listing_id,project,city,locality,bhk,carpet_sqft,price_inr,ready_to_move\n"
        "fractional,Fractional area,Pune,Baner,3,1200.5,9800000,yes\n",
    )

    def unexpected_call(*args, **kwargs):
        raise AssertionError("fractional carpet area must not be sent to Rust")

    monkeypatch.setattr(services, "call", unexpected_call)
    matches, _ = property_search.search({"city": "Pune", "bhk": 3, "max_price": 10_000_000}, "default")
    assert [(row["listing_id"], row["carpet_sqft"]) for row in matches] == [("fractional", 1200.5)]


def test_lead_score_rollout_preserves_explanations_and_keeps_contact_details_local(monkeypatch, caplog):
    monkeypatch.setenv("SERVICE_TOKEN", "s" * 40)
    monkeypatch.setenv("PROPERTY_RUST_SHADOW", "shadow")
    lead = {"phone": "+910000000000", "name": "Test Buyer", "timeline_months": 4, "financing": "needs_loan"}
    criteria = {"city": "Pune", "max_price": 10_000_000, "ready_to_move": False}
    matches = [{"listing_id": "private-listing"}]
    baseline = score_lead(lead, criteria, matches, 3, "above budget")
    rust = {**baseline, "next_action": "same score, distinctly routed"}
    calls = []

    def service_call(service, method, path, payload, *, timeout):
        calls.append(path)
        assert (service, method, timeout) == ("assistant", "POST", 5)
        assert payload["has_name"] and payload["has_phone"]
        assert payload["has_purpose_or_readiness"] and payload["above_budget"]
        assert payload["budget"] == "₹1 Cr" and payload["match_count"] == 1
        assert not {"name", "phone", "matches"} & payload.keys()
        if path.endswith("/offline/property/score"):
            raise services.ServiceError(503, "offline")
        return baseline if "/shadow/" in path else rust

    monkeypatch.setenv("PROPERTY_RUST_PILOTS", "pilot,offline")
    monkeypatch.setattr(services, "call", service_call)
    with caplog.at_level("INFO", logger=property_leads.__name__):
        assert property_leads.score("shadow", lead, criteria, matches, 3, "above budget") == baseline
    assert "same_score=True" in caplog.text
    assert property_leads.score("pilot", lead, criteria, matches, 3, "above budget") == rust
    assert property_leads.score("offline", lead, criteria, matches, 3, "above budget") == baseline
    assert property_leads.score("other", lead, criteria, matches, 3, "above budget") == baseline
    assert len(calls) == 3
