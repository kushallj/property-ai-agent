import re
from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableConfig
from langgraph.prebuilt import tools_condition

from src.util.appointment_tools import safe_tools, sensitive_tool_names, sensitive_tools
from src.grounding import requested_days, wrong_day
from src import property_visits, trace
from src.tenancy import DEFAULT
from src.util.create_node import HANDOVER, ack_tool_calls, message_text
from src.util.general_tools import CompleteOrEscalate
from src.util.india import now_ist, parse_ist
from src.util.prompts import appointment_agent_prompt
from src.util.state import State


def booking_conflict(state: State, config: RunnableConfig) -> str | None:
    """Checked before the broker is asked, so nobody is shown a date the customer didn't choose."""
    said = next((message_text(m) for m in reversed(state["messages"]) if isinstance(m, HumanMessage)), "")
    for tc in state["messages"][-1].tool_calls:
        when = tc["args"].get("start_time_ist") or tc["args"].get("new_start_time_ist")
        if when or tc["name"] in ("book_site_visit", "reschedule_appointment"):
            try:
                if not (isinstance(when, str) and re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d", when)):
                    raise ValueError  # a bare date would mean midnight
                booked, today = parse_ist(when).date(), now_ist().date()
                weekdays, tomorrow = requested_days(said)
                tenant_id = (config.get("configurable") or {}).get("tenant") or DEFAULT
                why = property_visits.conflict(
                    tenant_id, "day",
                    {"booked": booked.isoformat(), "today": today.isoformat(), "weekdays": weekdays, "tomorrow": tomorrow},
                    lambda: wrong_day(said, booked, today),
                )
            except ValueError:
                why = "The time must look like 2026-12-05T11:00."
            if why:
                return why
    return None


def reject_wrong_day(state: State, config: RunnableConfig) -> dict:
    why = booking_conflict(state, config)
    trace.note("booking", "rejected", why or "")
    return {"messages": [ToolMessage(content=f"Not booked. {why} Check availability for that date and try again.", tool_call_id=tc["id"])
                         for tc in state["messages"][-1].tool_calls]}


MAX_REJECTIONS = 2


def rejections(state: State) -> int:
    """Wrong bookings already refused since the customer last wrote."""
    n = 0
    for m in reversed(state["messages"]):
        if isinstance(m, HumanMessage):
            break
        n += isinstance(m, ToolMessage) and message_text(m).startswith("Not booked.")
    return n


def hand_over(state: State, config: RunnableConfig) -> dict:
    """A model that keeps getting it wrong is stopped, and a person takes over."""
    trace.note("booking", "handed_over", booking_conflict(state, config) or "")
    return {"messages": [*ack_tool_calls(state["messages"][-1], "Not booked. A person will handle this."), AIMessage(content=HANDOVER)]}


def build_appointment_agent(llm):
    prompt = ChatPromptTemplate.from_messages([("system", appointment_agent_prompt), ("placeholder", "{messages}")])
    return prompt | llm.bind_tools(safe_tools + sensitive_tools + [CompleteOrEscalate])


def route_appointment_tools(state: State, config: RunnableConfig) -> Literal[
    "__end__", "leave_specialized_agent", "safe_appointment_tools", "sensitive_appointment_tools", "reject_wrong_day", "hand_over"
]:
    if tools_condition(state) == "__end__":
        return "__end__"
    names = [tc["name"] for tc in state["messages"][-1].tool_calls]
    if CompleteOrEscalate.__name__ in names:
        return "leave_specialized_agent"
    if booking_conflict(state, config):
        return "hand_over" if rejections(state) >= MAX_REJECTIONS else "reject_wrong_day"
    if any(n in sensitive_tool_names for n in names):
        return "sensitive_appointment_tools"
    return "safe_appointment_tools"
