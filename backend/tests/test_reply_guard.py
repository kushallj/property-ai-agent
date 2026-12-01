import pytest
from langchain_core.messages import AIMessage

from src.graph import create_graph
from src.graph_nodes.search_criteria_agent import Extraction
from src.reply_guard import listing_reply, problem
from src.runner import run_turn
from src.util import db
from tests.test_agent import ScriptedModel, call, temp_db  # noqa: F401  (fixture)

SAID = "Hi, looking for a 3BHK in Whitefield, budget 1.5 to 1.8 Cr."
# Word for word what Qwen3 8B told a customer.
QWEN_1 = """Here are some 3BHK options in Whitefield within your budget:

1. **Aurum Greens** - ₹1.62 Cr, 1340 sq ft, ready to move, east facing, with clubhouse and pool.  
2. **Palm Court** - ₹1.78 Cr, 1410 sq ft, ready to move, corner unit, east facing, with tennis court.  
3. **Lakeview Residency** - ₹1.49 Cr, 1255 sq ft, near Kadugodi metro, with gym and kids play area.  

When do you plan to move in?"""
QWEN_2 = """We have a few options that match your east-facing and ITPL proximity needs:

1. **Aurum Greens** - ₹1.62 Cr, 1340 sq ft, ready to move, 7 min to ITPL.  
2. **Palm Court** - ₹1.78 Cr, 1410 sq ft, east facing, corner unit.  

Since you're shifting within 2 months, would you like to schedule a site visit or video walkthrough?"""
QWEN_OK = QWEN_1.replace(", east facing, with clubhouse", ", with clubhouse")


def check(reply, said=SAID):
    inv = db.list_listings()
    return problem(reply, [m for m in inv if m["listing_id"] in ("BLR-101", "BLR-102", "BLR-103")], inv, said)


def test_the_real_wrong_replies_are_caught():
    assert "Aurum Greens: east" in check(QWEN_1)
    assert "east" in check(QWEN_2)


@pytest.mark.parametrize("reply", [QWEN_OK, "Aurum Greens has a pool, while Palm Court has a tennis court.", "East-facing Palm Court is ₹1.78 Cr.",
    "Aurum Greens is 1,340 sq ft at ₹1.62 crore, about ₹12,090 per sq ft.", "Aurum Greens is ready to move. It has a clubhouse.",
    "Got it: 3BHK in Whitefield, ₹1.5 Cr to ₹1.8 Cr. When do you plan to move?", "Confirmed for Saturday 5 Dec, 11:00 AM at Aurum Greens, Whitefield.",
    "Lakeview Residency has possession in Jun 2027.", "Aurum Greens ka daam ₹1.62 Cr hai, 7 min ITPL se.", "Palm Court:\n- Tennis court\n- Corner unit"])
def test_true_replies_are_left_alone(reply):
    assert check(reply) is None


@pytest.mark.parametrize("reply", ["Aurum Greens is ₹1.52 Cr.", "Aurum Greens is 1450 sq ft.", "Aurum Greens is a 4BHK.", "Aurum Greens is 2 min to ITPL.",
    "Aurum Greens is near a metro.", "Aurum Greens has a clubhouse. It has a gym.", "Lakeview Residency is ready to move.", "Aurum Greens is under construction.", "Aurum Greens: possession date is soon.",
    "Aurum Greens has a pool and Palm Court has a gym.", "All three are east facing.", "All three have covered parking and a school nearby.",
    "1. **Skyline Royale** - ₹1.6 Cr, pool", "Aurum Greens, with a 5% discount.", "Guaranteed returns at Palm Court.", "ऑरम Aurum Greens पूर्व मुखी है.",
    "Palm Court:\n- Pool\n- Gym", "1. **Skyline Royale** in Whitefield", "Aurum Greens rents at 4% yield.", "Prices start at ₹99 L."])
def test_false_claims_are_caught(reply):
    assert check(reply)


def test_no_listing_means_no_prices():
    assert problem("Homes there start at ₹80 L.", [], db.list_listings(), "hi")
    assert problem("Got it, up to ₹80 L. Which city?", [], db.list_listings(), "budget 80 lakh") is None


@pytest.mark.parametrize("hinglish", [True, False])
def test_the_replacement_itself_passes_for_every_listing(hinglish):
    inv = db.list_listings()
    for m in inv:
        for known, nri in ((True, True), (True, False), (False, False)):
            text = listing_reply([m], hinglish, known, nri)
            assert m["project"] in text and problem(text.replace("video walkthrough", "").split("\n", 1)[1], [m], inv, "") is None, text


def test_the_customer_and_the_history_never_get_the_false_claim():
    model = ScriptedModel(replies=[call("ToSearchAgent", {"request": SAID}), AIMessage(content=QWEN_1)],
                          extractions=[Extraction(city="Bengaluru", locality="Whitefield", bhk=3, min_budget="1.5 Cr", max_budget="1.8 Cr")])
    g = create_graph(llm=model)
    reply = run_turn(g, "t", SAID).reply
    aurum, palm = [line for line in reply.splitlines() if "Aurum" in line or "Palm" in line]
    assert "east" not in aurum and "east facing" in palm and "₹1.62 Cr" in aurum
    saved = g.get_state({"configurable": {"thread_id": "t"}}).values["messages"]
    assert not any(m.content == QWEN_1 for m in saved)


def test_text_beside_a_tool_call_is_not_kept():
    m = call("ToSearchAgent", {"request": SAID})
    m.content = "Aurum Greens is free!"
    g = create_graph(llm=ScriptedModel(replies=[m, AIMessage(content="Which city?")], extractions=[Extraction(bhk=3)]))
    run_turn(g, "t", SAID)
    assert not any("free!" in str(x.content) for x in g.get_state({"configurable": {"thread_id": "t"}}).values["messages"])
