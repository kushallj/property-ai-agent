"""Traces, bounded retries and crash recovery."""
import json
import sqlite3
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app_whatsapp import server
from src import trace
from src.graph import create_graph
from src.graph_nodes.search_criteria_agent import Extraction
from src.runner import resume, run_turn
from src.util import db, notify
from src.util.create_node import HANDOVER
from src.util.india import now_ist
from tests.test_agent import ScriptedModel, call, next_saturday_iso, temp_db  # noqa: F401  (fixture)

EX = dict(city="Bengaluru", locality="Whitefield", bhk=3, min_budget="1.5 Cr", max_budget="1.8 Cr")
ASK = "3BHK in Whitefield, 1.5 to 1.8 Cr"


def book(when, i):
    return call("book_site_visit", {"customer_name": "Asha", "listing_id": "BLR-101", "start_time_ist": when, "mode": "site"}, i)


def wrong(n):
    sat = next_saturday_iso()[1]
    from datetime import datetime
    return [book((datetime.fromisoformat(sat) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"), i) for i in range(n)]


def all_steps(tenant="default"):
    return [s for t in trace.recent(tenant) for s in t["steps"]]


def test_a_model_that_keeps_booking_the_wrong_day_is_stopped_and_a_person_told():
    model = ScriptedModel(replies=[call("ToAppointmentAgent", {"request": "visit"}), *wrong(10)], extractions=[])
    r = run_turn(create_graph(llm=model), "default:t", "Saturday 11 am visit please")
    assert (r.reply, r.needs_human, r.pending) == (HANDOVER, True, [])
    assert len(model.seen) == 4  # routing, then three attempts: never ten
    assert [s["outcome"] for s in all_steps()] == ["rejected", "rejected", "handed_over"]


def test_the_conversation_still_works_after_a_hand_over():
    model = ScriptedModel(replies=[call("ToAppointmentAgent", {"request": "visit"}), *wrong(3), AIMessage(content="Sure, how can I help?")])
    g = create_graph(llm=model)
    run_turn(g, "default:t", "Saturday 11 am visit please")
    assert run_turn(g, "default:t", "hello").reply == "Sure, how can I help?"
    well_formed(model.seen[-1])


def test_rejections_from_an_earlier_message_do_not_count():
    model = ScriptedModel(replies=[call("ToAppointmentAgent", {"request": "visit"}), *wrong(2), AIMessage(content="Which time?"),
                                   call("ToAppointmentAgent", {"request": "visit"}, 7), *[m.model_copy(update={"id": None}) for m in wrong(1)], book(next_saturday_iso()[1], 8)])
    g = create_graph(llm=model)
    run_turn(g, "default:t", "Saturday 11 am visit please")
    r = run_turn(g, "default:t", "Saturday 11 am only")
    assert r.pending and not r.needs_human


def test_one_correction_is_still_allowed():
    model = ScriptedModel(replies=[call("ToAppointmentAgent", {"request": "visit"}), *wrong(2), book(next_saturday_iso()[1], 9)])
    r = run_turn(create_graph(llm=model), "default:t", "Saturday 11 am visit please")
    assert r.pending and not r.needs_human


def test_three_empty_answers_become_a_hand_over_not_silence():
    r = run_turn(create_graph(llm=ScriptedModel(replies=[AIMessage(content="")] * 3)), "default:t", "hi")
    assert r.reply == HANDOVER and r.needs_human


class Flaky(ScriptedModel):
    fail_at: int = -1
    n: int = 0

    def _generate(self, *a, **k):
        self.n += 1
        if self.n == self.fail_at:
            raise ConnectionError("model is down")
        return super()._generate(*a, **k)


def well_formed(messages):
    """Every tool call is answered exactly once, straight after it was made."""
    open_calls = []
    for m in messages:
        if isinstance(m, ToolMessage):
            assert m.tool_call_id in open_calls, "answer without a question"
            open_calls.remove(m.tool_call_id)
        else:
            assert not open_calls, f"unanswered: {open_calls}"
            open_calls = [tc["id"] for tc in getattr(m, "tool_calls", [])]
    assert not open_calls


@pytest.mark.parametrize("fail_at", [1, 2, 3, 4])
def test_one_model_failure_never_silences_the_customer_for_good(fail_at):
    """Before this rule, a crash in the middle of a turn was mistaken for 'waiting for the broker'."""
    model = Flaky(fail_at=fail_at, replies=[call("ToSearchAgent", {"request": "a"}), call("ToAppointmentAgent", {"request": "v"}, 2),
                  call("check_availability", {"date": next_saturday_iso()[0]}, 3), AIMessage(content="Which time suits you?")], extractions=[Extraction(**EX)] * 2)
    g = create_graph(llm=model)
    with pytest.raises(ConnectionError):
        run_turn(g, "default:t", ASK)
    model.replies = [AIMessage(content="Namaste, how can I help?")]
    r = run_turn(g, "default:t", "hello?")
    assert r.reply == "Namaste, how can I help?" and not r.pending
    well_formed(model.seen[-1])
    assert all_steps()[-1] == {"step": "turn", "outcome": "failed", "why": "ConnectionError"}


def test_a_database_crash_between_a_tool_call_and_its_answer_is_recovered(monkeypatch):
    """The one place a tool call can be left open. Models refuse a history that contains one."""
    from src.graph_nodes import database_query_node as q
    real = q.search

    def broken(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(q, "search", broken)
    model = ScriptedModel(replies=[call("ToSearchAgent", {"request": "a"})], extractions=[Extraction(**EX)])
    g = create_graph(llm=model)
    with pytest.raises(sqlite3.OperationalError):
        run_turn(g, "default:t", ASK)
    monkeypatch.setattr(q, "search", real)
    model.replies = [AIMessage(content="Hello again.")]
    assert run_turn(g, "default:t", "hello?").reply == "Hello again."
    well_formed(model.seen[-1])


def test_a_real_approval_still_waits_and_resumes():
    model = ScriptedModel(replies=[call("ToAppointmentAgent", {"request": "visit"}), book(next_saturday_iso()[1], 1), AIMessage(content="Confirmed.")])
    g = create_graph(llm=model)
    lead = {"phone": "+919800000000"}
    assert run_turn(g, "default:t", "Saturday 11 am visit please", lead).pending
    assert run_turn(g, "default:t", "hello?").pending, "must not start a new run over a waiting booking"
    assert resume(g, "default:t", True).reply == "Confirmed."


def test_replaced_replies_are_recorded_without_the_customers_words():
    model = ScriptedModel(replies=[call("ToSearchAgent", {"request": "a"}), AIMessage(content="Aurum Greens is east facing.")], extractions=[Extraction(**EX)])
    run_turn(create_graph(llm=model), "default:t", ASK + " my secret is 4111-2222")
    t = trace.recent("default")[0]
    assert t["steps"] == [{"step": "reply", "outcome": "replaced", "why": "Aurum Greens: east"}]
    assert t["contract"] == trace.contract_version() and t["ms"] >= 0
    assert "secret" not in json.dumps(t) and "4111" not in json.dumps(t)


def test_passed_replies_are_recorded_too():
    run_turn(create_graph(llm=ScriptedModel(replies=[AIMessage(content="Namaste")])), "default:t", "hi")
    assert all_steps() == [{"step": "reply", "outcome": "passed", "why": ""}]


def test_a_trace_that_cannot_be_saved_does_not_cost_the_reply(monkeypatch):
    with db.connect() as c:
        c.execute("DROP TABLE turn_traces")
        c.execute("CREATE TABLE turn_traces (id INTEGER, tenant_id TEXT, created_at TEXT)")
    assert run_turn(create_graph(llm=ScriptedModel(replies=[AIMessage(content="Namaste")])), "default:t", "hi").reply == "Namaste"


def test_old_traces_are_deleted():
    trace.save("default", "t", "c", [], 1)
    with db.connect() as c:
        c.execute("UPDATE turn_traces SET created_at = ?", ((now_ist() - timedelta(days=91)).isoformat(),))
    trace.save("default", "t", "new", [], 1)
    assert [t["contract"] for t in trace.recent("default")] == ["new"]


def test_the_contract_version_follows_the_rules(tmp_path, monkeypatch):
    import shutil
    from pathlib import Path
    src = Path(trace.__file__).parent
    (tmp_path / "util").mkdir()
    for f in ("grounding.py", "reply_guard.py", "util/prompts.py"):
        shutil.copy(src / f, tmp_path / f)
    monkeypatch.setattr(trace, "__file__", str(tmp_path / "trace.py"))
    seen = {trace.contract_version()}
    for f in ("grounding.py", "reply_guard.py", "util/prompts.py"):
        (tmp_path / f).write_bytes((tmp_path / f).read_bytes() + b"\n# changed")
        seen.add(trace.contract_version())
    assert len(seen) == 4


def test_the_broker_is_told_and_one_broker_never_sees_anothers_traces(monkeypatch):
    trace.save("other", "other:t", "c", [{"step": "reply", "outcome": "passed", "why": ""}], 1)
    assert trace.recent("default") == [] and len(trace.recent("other")) == 1
    monkeypatch.setattr(server, "graph", lambda: G)
    G = create_graph(llm=ScriptedModel(replies=[AIMessage(content="")] * 3))
    notify.sent_log.clear()
    r = server.handle_customer(server.tenancy.get("default"), "default:x", "help me", {"name": "Asha"}, None)
    assert r["reply"] == HANDOVER
    assert any("handed this customer to you" in str(m) for m in notify.sent_log)


def test_a_malformed_booking_time_is_rejected_not_crashed():
    model = ScriptedModel(replies=[call("ToAppointmentAgent", {"request": "v"}), book(20261205, 1), book(next_saturday_iso()[0], 2), book(["x"], 3)])
    assert run_turn(create_graph(llm=model), "default:t", "Saturday visit").needs_human


def test_pilot_checks_the_visit_day_before_approval_and_slot_again_after_approval(monkeypatch):
    from src import services

    monkeypatch.setenv("SERVICE_TOKEN", "s" * 40)
    monkeypatch.setenv("PROPERTY_RUST_PILOTS", "default")
    saturday = next_saturday_iso()[1]
    seen = []

    def check(service, method, route, payload, *, timeout):
        assert (service, method, timeout) == ("assistant", "POST", 5)
        seen.append(route)
        if route.endswith("/visit-day"):
            assert payload["weekdays"] == [5] and not payload["tomorrow"]
            return {"conflict": None if payload["booked"] == saturday[:10] else "The customer said Saturday."}
        assert route.endswith("/visit-slot")
        assert payload["occupied"][0]["start"].startswith(saturday)
        raise services.ServiceError(503, "offline")  # the fallback must still detect the conflict

    monkeypatch.setattr(services, "call", check)
    model = ScriptedModel(replies=[call("ToAppointmentAgent", {"request": "visit"}), *wrong(1),
                                   book(saturday, 8), AIMessage(content="That slot is taken.")])
    graph = create_graph(llm=model)
    result = run_turn(graph, "default:t", "Saturday visit")
    assert result.pending[0]["args"]["start_time_ist"] == saturday
    assert db.list_appointments() == []
    assert all(route.endswith("/visit-day") for route in seen)
    db.add_appointment(thread_id="another", customer_name="Earlier buyer", customer_phone=None,
                       listing_id="BLR-101", start_ist=saturday + ":00+05:30", duration_min=45, mode="site")
    resume(graph, "default:t", approve=True)
    assert seen[-1].endswith("/visit-slot")
    assert len(db.list_appointments()) == 1
    assert any("That slot is already booked" in str(message) for message in model.seen[-1])


def test_slot_suggestions_batch_calendar_reads_and_reuse_snapshot_on_fallback(monkeypatch):
    from datetime import datetime, timezone

    from src import services
    from src.util import appointment_tools as visits
    from src.util.india import IST

    monkeypatch.setenv("SERVICE_TOKEN", "s" * 40)
    monkeypatch.setenv("PROPERTY_RUST_PILOTS", "default")
    monkeypatch.setenv("PROPERTY_RUST_SHADOW", "default")
    monkeypatch.setattr(visits, "now_ist", lambda: datetime(2026, 12, 12, 10, tzinfo=IST))
    db.add_appointment(thread_id="other", customer_name="Existing buyer", listing_id="BLR-101",
                       start_ist="2026-12-12T11:00:00+05:30", duration_min=45, mode="site")
    reads = []

    def busy(start, end):
        reads.append((start.isoformat(), end.isoformat()))
        return [(datetime(2026, 12, 12, 6, 30, tzinfo=timezone.utc),
                 datetime(2026, 12, 12, 7, 15, tzinfo=timezone.utc))]

    def unavailable(service, method, path, payload, *, timeout):
        assert (service, method, timeout) == ("assistant", "POST", 5)
        assert path == "/v1/default/property/visit-availability"
        assert payload["occupied"] == [
            {"start": "2026-12-12T11:00:00", "end": "2026-12-12T11:45:00"},
            {"start": "2026-12-12T12:00:00", "end": "2026-12-12T12:45:00"},
        ]
        return {"starts": ["2026-12-13T10:00:00"]}  # reject a malformed service result

    monkeypatch.setattr(visits.google_calendar, "busy_periods", busy)
    monkeypatch.setattr(services, "call", unavailable)
    assert visits.check_availability.invoke({"date": "2026-12-12"}) == (
        "Free slots on Sat 12 Dec 2026 (IST): 13:00, 14:00, 15:00, 16:00, 17:00, 18:00"
    )
    assert reads == [("2026-12-12T11:00:00+05:30", "2026-12-12T18:45:00+05:30")]


def test_traces_need_a_key(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "k")
    c = TestClient(server.app)
    trace.save("default", "default:t", "c", [{"step": "reply", "outcome": "passed", "why": ""}], 1)
    trace.save("other", "other:t", "c", [], 1)
    assert c.get("/traces").status_code == 401
    body = c.get("/traces", headers={"X-API-Key": "k"}).json()
    assert [t["tenant_id"] for t in body["turns"]] == ["default"]
    assert body["summary"]["versions"][0]["outcomes"] == {"reply: passed": 1}


def test_garment_turns_are_traced_too(monkeypatch):
    from dataclasses import replace
    t = replace(server.tenancy.get("default"), business_type="garments")
    monkeypatch.setattr(server.services, "turn", lambda *a: {"text": "From our price list: x", "needs_human": True,
        "trace": {"contract": "abc", "outcome": "replaced", "why": "kurti: discount", "sources": ["cat"]}})
    server.handle_customer(t, "default:g", "my secret", {"phone": "+91"}, None, "m")
    x = trace.recent("default")[0]
    assert x["contract"] == "abc" and x["steps"] == [{"step": "reply", "outcome": "replaced", "why": "kurti: discount", "sources": ["cat"]}]
    assert "secret" not in json.dumps(x)
