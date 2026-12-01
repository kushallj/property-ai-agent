"""One conversation turn, and broker approve/decline, shared by the CLI and the WhatsApp server."""
from dataclasses import dataclass, field
from typing import Optional

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from src import trace
from src.util import db
from src.util.create_node import message_text
from src.util.india import fmt_ist, format_inr, parse_ist


@dataclass
class TurnResult:
    reply: str
    pending: list[dict] = field(default_factory=list)  # tool calls waiting for broker approval
    lead_score: dict = field(default_factory=dict)
    needs_human: bool = False


def _waiting_for_broker(snap) -> bool:
    """Only this stop is deliberate. Any other unfinished step is a turn that crashed."""
    return snap.next == ("sensitive_appointment_tools",)


def _unanswered_calls(msgs: list) -> list[ToolMessage]:
    """Close tool calls a crash left open; a model refuses a history that contains them."""
    done = {m.tool_call_id for m in msgs if isinstance(m, ToolMessage)}
    last = next((m for m in reversed(msgs) if isinstance(m, AIMessage)), None)
    return [ToolMessage(content="Interrupted. Check before assuming this happened.", tool_call_id=tc["id"])
            for tc in (last.tool_calls if last else []) if tc["id"] not in done]


def config_for(thread_id: str, tenant: str = db.DEFAULT_TENANT) -> dict:
    return {"configurable": {"thread_id": thread_id, "tenant": tenant}}


def _result(graph, cfg: dict, start: int) -> TurnResult:
    snap = graph.get_state(cfg)
    msgs = snap.values.get("messages", [])
    reply = ""
    for m in msgs[start:]:
        if isinstance(m, AIMessage) and message_text(m).strip() and not m.tool_calls:
            reply = message_text(m).strip()
    pending = list(msgs[-1].tool_calls) if _waiting_for_broker(snap) else []
    return TurnResult(reply=reply, pending=pending, lead_score=snap.values.get("lead_score") or {})


def run_turn(graph, thread_id: str, text: str, lead: Optional[dict] = None, tenant: str = db.DEFAULT_TENANT) -> TurnResult:
    cfg = config_for(thread_id, tenant)
    snap = graph.get_state(cfg)
    if _waiting_for_broker(snap):  # a booking is still waiting for the broker; don't start a new run over it
        return TurnResult(reply="", pending=list(snap.values["messages"][-1].tool_calls))
    start = len(snap.values.get("messages", []))
    inputs: dict = {"messages": [*_unanswered_calls(snap.values.get("messages", [])), HumanMessage(content=text)]}
    if lead:
        inputs["lead"] = lead
    return _run(graph, inputs, cfg, start)


def _run(graph, inputs, cfg: dict, start: int) -> TurnResult:
    c = cfg["configurable"]
    with trace.turn(c["tenant"], c["thread_id"]) as steps:
        graph.invoke(inputs, cfg)
        result = _result(graph, cfg, start)
        result.needs_human = any(s["outcome"] in ("handed_over", "empty") for s in steps)
        return result


def resume(graph, thread_id: str, approve: bool, reason: str = "", tenant: str = db.DEFAULT_TENANT) -> TurnResult:
    cfg = config_for(thread_id, tenant)
    snap = graph.get_state(cfg)
    if not _waiting_for_broker(snap):
        return TurnResult(reply="")
    start = len(snap.values["messages"])
    if not approve:
        calls = snap.values["messages"][-1].tool_calls
        graph.update_state(cfg, {"messages": [
            ToolMessage(tool_call_id=tc["id"], content=(
                f"The broker declined this. Reason: {reason or 'not given'}. Do not retry the same slot; "
                "apologise briefly and offer two other options."))
            for tc in calls
        ]}, as_node="sensitive_appointment_tools")
    return _run(graph, None, cfg, start)


def describe_pending(tool_calls: list[dict], state_values: Optional[dict] = None, tenant: str = db.DEFAULT_TENANT) -> str:
    """Readable summary of what the broker is being asked to approve."""
    lead = (state_values or {}).get("lead") or {}
    score = (state_values or {}).get("lead_score") or {}
    lines = []
    for tc in tool_calls:
        a = tc["args"]
        if tc["name"] == "book_site_visit":
            listing = db.get_listing(str(a.get("listing_id", "")).upper(), tenant) or db.get_listing(str(a.get("listing_id", "")), tenant) or {}
            when = a.get("start_time_ist", "?")
            try:
                when = fmt_ist(parse_ist(when))
            except ValueError:
                pass
            lines.append(
                f"Book {'video walkthrough' if a.get('mode') == 'video' else 'site visit'}: {a.get('customer_name')} "
                f"{lead.get('phone') or ''}\n{when}\n{listing.get('project', a.get('listing_id'))}, {listing.get('locality', '')}"
                f" ({format_inr(listing.get('price_inr'))})"
                + (f"\nLead score {score.get('total')} ({score.get('band')})" if score else "")
            )
        elif tc["name"] == "reschedule_appointment":
            lines.append(f"Reschedule visit #{a.get('appointment_id')} to {a.get('new_start_time_ist')}")
        elif tc["name"] == "cancel_appointment":
            lines.append(f"Cancel visit #{a.get('appointment_id')} ({a.get('reason') or 'no reason given'})")
        else:
            lines.append(f"{tc['name']}: {a}")
    return "\n\n".join(lines)
