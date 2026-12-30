from datetime import date

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app_whatsapp import server
from src import services
from src.graph import create_graph
from src.graph_nodes.search_criteria_agent import Extraction
from src.grounding import budget_in, keep_stated, keep_supported, wrong_day
from src.runner import run_turn
from src.util import db, notify
from src.util.india import now_ist
from tests.test_agent import ScriptedModel, call, temp_db  # noqa: F401  (fixture)
from tests.test_multi_tenant import PLATFORM, add_broker, client, wa_message  # noqa: F401

SAID = "Hi, looking for a 3BHK in Whitefield, budget 1.5 to 1.8 Cr."


def test_facts_a_real_model_invented_are_dropped():
    """The exact output Qwen3 8B produced for SAID."""
    model = ScriptedModel(replies=[call("ToSearchAgent", {"request": SAID}), AIMessage(content="3 options")], extractions=[Extraction(
        city="Bengaluru", locality="Whitefield", bhk=3, min_budget="1.5 Cr", max_budget="1.8 Cr", ready_to_move=True, timeline="12",
        timeline_months=12, financing="ready", purpose="self_use", nri=False, wants_visit=True, visit_mode="video")])
    g = create_graph(llm=model)
    run_turn(g, "t", SAID)
    v = g.get_state({"configurable": {"thread_id": "t"}}).values
    assert not {"financing", "purpose", "wants_visit", "visit_mode", "timeline", "timeline_months", "nri"} & set(v["lead"])
    assert "ready_to_move" not in v["search_criteria"] and v["search_criteria"]["max_price"] == 18_000_000
    assert len(v["matches"]) == 3  # the invented ready-to-move filter had hidden one


@pytest.mark.parametrize("text,field,value", [("home loan sanctioned", "financing", "ready"), ("paying cash", "financing", "ready"),
    ("2 mahine mein chahiye", "timeline_months", 2), ("I am in Dubai", "nri", True), ("Sunday ko dekhna hai", "wants_visit", True)])
def test_facts_the_customer_did_say_are_kept(text, field, value):
    assert keep_supported({field: value}, text) == {field: value}


def test_needing_a_loan_is_not_a_sanctioned_loan():
    assert keep_supported({"financing": "ready"}, "I will need a home loan") == {"financing": "needs_loan"}


def test_wrong_day():
    today = date(2026, 12, 1)
    assert "2026-12-05" in wrong_day("Saturday 11 AM works", date(2026, 12, 11), today)  # what Qwen tried
    assert wrong_day("Saturday 11 AM works", date(2026, 12, 5), today) is None
    assert wrong_day("kal aa sakte hain", date(2026, 12, 3), today)
    assert wrong_day("anytime", date(2026, 12, 9), today) is None


def test_wrong_day_never_reaches_the_broker():
    from datetime import timedelta
    sat = now_ist() + timedelta(days=(5 - now_ist().weekday()) % 7 or 7)
    book = lambda d, i: call("book_site_visit", {"listing_id": "BLR-101", "start_time_ist": d.strftime("%Y-%m-%dT11:00"), "customer_name": "R"}, i)
    model = ScriptedModel(replies=[call("ToAppointmentAgent", {"request": "x"}), book(sat - timedelta(days=1), 2), book(sat, 3)], extractions=[])
    r = run_turn(create_graph(llm=model), "t", "Saturday 11 AM works")
    assert r.pending[0]["args"]["start_time_ist"].startswith(sat.strftime("%Y-%m-%d"))


def test_a_crash_is_never_silent(client, monkeypatch):
    add_broker(client, "Sharma", whatsapp_phone_number_id="111", broker_whatsapp="+919811100001")
    monkeypatch.setattr(server, "_graph", create_graph(llm=ScriptedModel(replies=[], extractions=[])))
    client.post("/webhook", json=wa_message("111", "919800004521", "Hi", "m1"))
    assert ("919800004521", server.LIMIT_REPLY) in notify.sent_log
    assert any(to == "+919811100001" and "couldn't answer" in x for to, x in notify.sent_log)


def test_services_off_changes_nothing_and_says_so(client):
    _, key = add_broker(client, "Shop", business_type="garments")
    assert client.get("/plan", headers=key).status_code == 503
    assert client.post("/platform/tenants", headers=PLATFORM, json={"name": "Clinic", "business_type": "doctor"}).status_code == 400


def test_garment_shop_routes_customers_and_owner(client, monkeypatch):
    monkeypatch.setenv("SERVICE_TOKEN", "x" * 32)
    tid, key = add_broker(client, "Shop", business_type="garments", whatsapp_phone_number_id="111", broker_whatsapp="+919811100001")
    seen, trades = [], []
    monkeypatch.setattr(services, "turn", lambda *a, **kw: seen.append(a) or trades.append(kw.get("trade")) or {"text": "Kurti is 450", "needs_human": False})
    client.post("/webhook", json=wa_message("111", "919800004521", "kurti price", "m1"))
    client.post("/webhook", json=wa_message("111", "919811100001", "plan", "m2"))
    assert [(k, t, x) for k, t, _, x, _ in seen] == [("customer", tid, "kurti price"), ("owner", tid, "plan")]
    assert [a[4] for a in seen] == ["m1", "m2"] and db.get_usage(tid)["ai_turns"] == 1
    assert trades == ["garments", "garments"], "the services get the client's trade"
    monkeypatch.setattr(services, "whatsapp_voice", lambda i, tok: (b"x", "audio/ogg"))
    monkeypatch.setattr(services, "transcribe", lambda *a: "start campaign 2")
    voice = wa_message("111", "919811100001", "", "m3")
    voice["entry"][0]["changes"][0]["value"]["messages"][0].update(type="audio", audio={"id": "55"})
    client.post("/webhook", json=voice)
    assert seen[-1][3] == "start campaign 2" and any("I heard" in x for _, x in notify.sent_log)


@pytest.mark.parametrize("url", ["https://evil.example/x", "http://lookaside.fbsbx.com/x", "https://fbsbx.com.evil.example/x"])
def test_voice_token_is_never_sent_elsewhere(monkeypatch, url):
    class C:
        def __init__(self, **k): self.n = 0
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def get(self, u, headers):
            self.n += 1
            assert self.n == 1, "token sent to an untrusted host"
            return self
        def raise_for_status(self): return self
        def json(self): return {"url": url}
    monkeypatch.setattr(services.httpx, "Client", C)
    with pytest.raises(services.ServiceError):
        services.whatsapp_voice("55", "tok")


CR, L = 10_000_000, 100_000


@pytest.mark.parametrize("text,want", [
    (SAID, (1.5 * CR, 1.8 * CR)), ("80L-1.2 Cr", (80 * L, 1.2 * CR)), ("50-60 lakh tak", (50 * L, 60 * L)), ("under 80 lakhs", (56 * L, 80 * L)),
    ("around 1.5 Cr", (1.35 * CR, 1.65 * CR)), ("at least 1 Cr", (1 * CR, 1.2 * CR)), ("50 लाख से 60 लाख", (50 * L, 60 * L)),
    ("shift in 2 months, 3 lifts", None), ("Saturday 11 AM", None)])
def test_budget_is_read_from_the_customers_words(text, want):
    assert budget_in(text) == want


def test_budget_never_drifts_between_messages():
    """The exact drift Qwen produced: 1.5-1.8 Cr became 1.35-1.65 Cr."""
    later = "We want to shift within 2 months, home loan sanctioned. My wife works at ITPL and we want east facing."
    model = ScriptedModel(replies=[call("ToSearchAgent", {"request": "a"}), AIMessage(content="ok"), call("ToSearchAgent", {"request": "b"}, 2), AIMessage(content="ok")],
        extractions=[Extraction(city="Bengaluru", locality="Whitefield", bhk=3, min_budget="1.5 Cr", max_budget="1.8 Cr"),
                     Extraction(city="Bengaluru", locality="Whitefield", bhk=2, min_budget="1.35 Cr", max_budget="1.65 Cr", timeline_months=2)])
    g = create_graph(llm=model)
    run_turn(g, "t", SAID)
    run_turn(g, "t", later)
    v = g.get_state({"configurable": {"thread_id": "t"}}).values
    c = v["search_criteria"]
    assert (c["min_price"], c["max_price"], c["bhk"]) == (15_000_000, 18_000_000, 3)
    assert "BLR-103" in [m["listing_id"] for m in v["matches"]]  # Palm Court, the east-facing one


def test_customer_can_still_change_their_mind():
    now = {"max_price": 18_000_000, "bhk": 3, "locality": "Whitefield"}
    assert keep_stated({"bhk": 2, "max_price": 1}, [SAID, "actually 2BHK under 90 lakh"], now) == {"bhk": 2, "min_price": 6_300_000, "max_price": 9_000_000}
    assert keep_stated({"locality": "Hebbal"}, [SAID, "ok"], now) == {}
    assert keep_stated({"locality": "Hebbal"}, [SAID, "what about hebbal?"], now) == {"locality": "Hebbal"}


def test_jewellery_shop_uses_the_services_with_its_own_trade(client, monkeypatch):
    monkeypatch.setenv("SERVICE_TOKEN", "x" * 32)
    tid, key = add_broker(client, "Silveram", business_type="jewellery", whatsapp_phone_number_id="222", broker_whatsapp="+917766911777")
    calls = []
    monkeypatch.setattr(services, "turn", lambda *a, **kw: calls.append((a[0], a[3], kw.get("trade"))) or
                        {"text": "The Peacock Ring is ₹12,999.", "needs_human": False})
    client.post("/webhook", json=wa_message("222", "919800004521", "peacock ring price", "j1"))
    client.post("/webhook", json=wa_message("222", "917766911777", "plan", "j2"))
    assert calls == [("customer", "peacock ring price", "jewellery"), ("owner", "plan", "jewellery")]
    me = client.get("/me", headers=key).json()
    assert me["business_type"] == "jewellery"


def test_jewellery_catalogue_needs_no_minimum_order(client, monkeypatch):
    from app_whatsapp import owner
    monkeypatch.setenv("SERVICE_TOKEN", "x" * 32)
    tid, key = add_broker(client, "Silveram", business_type="jewellery")
    saved = {}
    def fake_call(service, method, path, body=None, timeout=60):
        if method == "POST" and path.endswith("/docs"):
            saved["csv"] = body["csv"]
            return {"chunks": 1}
        return []
    monkeypatch.setattr(services, "call", fake_call)
    monkeypatch.setattr(owner.services, "call", fake_call)
    csv = "item,price,category,description\nSilver Kada,999,Kada & bangles,Patterned bangles\n"
    assert client.post("/knowledge", headers=key, json={"id": "price-list", "title": "Catalogue", "csv": csv}).status_code == 200
    cat = client.get("/catalogue", headers=key).json()
    assert cat["items"] == [{"name": "Silver Kada", "price": "999", "moq": None}]
    r = client.post("/catalogue", headers=key, json={"name": "Silver Kada", "price": 1099, "revision": cat["revision"]})
    assert r.status_code == 200, r.text
    assert "Silver Kada,1099,Kada & bangles,Patterned bangles" in saved["csv"] and "moq" not in saved["csv"]
    new = client.get("/catalogue", headers=key).json()
    r = client.post("/catalogue", headers=key, json={"name": "Shiv Locket", "price": 4999, "revision": new["revision"]})
    assert r.status_code == 200, r.text
    assert "Shiv Locket,4999" in saved["csv"]
