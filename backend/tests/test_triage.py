"""Rules that read messages and wording: who needs a person, who asked us to stop, what may not be said."""
import pytest

from src import campaigns, compliance, matching, triage
from src.rehearsal import CUSTOMERS, run
from tests.test_agent import temp_db  # noqa: F401


@pytest.mark.parametrize("text,topic", [
    ("I shared my OTP with the caller", "Safety"), ("mere saath dhokha hua hai", "Safety"),
    ("My father passed away yesterday", "Bereavement or emergency"), ("Worst service ever", "Complaint"),
    ("koi jawab nahi de raha", "Complaint"), ("मेरी शिकायत दर्ज करो", "Complaint"),
    ("I received a broken ring", "Problem with an order"), ("galat kurti mili hai", "Problem with an order"),
    ("When will I get my refund", "Money dispute"), ("mere paise wapas karo", "Money dispute"),
    ("I was charged twice", "Money dispute"), ("Let me talk to a real person", "Wants a person"),
])
def test_urgent_messages_go_to_a_person(text, topic):
    assert triage.route(text).topic == topic


@pytest.mark.parametrize("text", [
    "3BHK in Whitefield under 1.8 Cr", "What is your refund policy?", "Can I return it if it arrives damaged?", "Are the legal papers clear?",
    "Is there any court case on the land?", "How far is the hospital?", "Does it have an emergency exit?", "Cotton kurti ka rate kya hai?",
    "Is there a money back guarantee?", "Can your agent show me the flat on Saturday?", "Kal site visit kar sakte hain?", "",
])
def test_ordinary_questions_stay_with_the_assistant(text):
    assert triage.route(text) is None


@pytest.mark.parametrize("text", ["STOP", "Stop.", "STOPP", "OPT-OUT", "please stop", "stop messaging me", "Don't message me", "Don’t contact me",
                                  "remove my number", "message mat karo", "mujhe message mat bhejo", "मैसेज मत करो", "बंद करो", "band karo"])
def test_requests_to_stop(text):
    assert triage.is_opt_out(text)


@pytest.mark.parametrize("text", ["Kal dobara call karna", "Don't call me before 6 pm", "abhi call mat karo", "Is there a bus stop nearby?",
                                  "cancel my visit", "don't send that one, show me others", "Don't call, just WhatsApp me", "stopping by tomorrow", ""])
def test_not_requests_to_stop(text):
    assert not triage.is_opt_out(text)


def test_codes_are_hidden_but_phone_numbers_stay():
    assert "482913" not in triage.mask("my otp is 482913")
    assert "4111" not in triage.mask("card 4111 1111 1111 1111")
    assert "2345 6789 0123" not in triage.mask("aadhaar 2345 6789 0123")
    assert triage.mask("call +91 98000 04521 or 9800004521") == "call +91 98000 04521 or 9800004521"


@pytest.mark.parametrize("text,kind,business,verdict", [
    ("Guaranteed rental returns of 8%", "ad", "real_estate", "block"), ("G\u200buaranteed returns", "message", "general", "block"),
    ("Returns are not guaranteed.", "message", "real_estate", "pass"), ("Please share your OTP", "message", "garments", "block"),
    ("Never share your OTP with anyone", "message", "garments", "pass"), ("Pre-launch booking open", "ad", "real_estate", "block"),
    ("New launch: 3BHK in Baner", "ad", "real_estate", "warn"), ("3BHK in Baner. MahaRERA P52100012345", "ad", "real_estate", "pass"),
    ("Hurry, last chance", "ad", "garments", "warn"), ("Pure silver kada", "ad", "jewellery", "warn"), ("Pure silver kada", "ad", "garments", "pass"),
    ("We are open 10 to 8", "message", "jewellery", "pass"),
])
def test_wording(text, kind, business, verdict):
    assert compliance.check(text, business, kind)["verdict"] == verdict


BOOK = [("what are your opening hours", "10 to 8"), ("do you deliver outside delhi", "All India, 5 days"), ("is cash on delivery available", "Yes, COD")]


@pytest.mark.parametrize("text,answer", [("shop kab khulta hai timing?", "10 to 8"), ("do you ship outside delhi", "All India, 5 days"),
                                         ("is the ring adjustable", None), ("", None)])
def test_suggestions_are_right_or_silent(text, answer):
    found = matching.best(text, BOOK)
    assert (found[0] if found else None) == answer


@pytest.mark.parametrize("value,ok", [("Yes", True), ("haan", True), ("2026-01-05", True), ("05/01/2026", True), ("", False), ("No", False),
                                      ("false", False), ("pending", False), ("2099-01-01", False), ("maybe", False)])
def test_only_clear_consent_counts(value, ok):
    assert campaigns.consent_given(value) is ok


def test_rehearsal_catches_a_bad_assistant_and_passes_a_good_one():
    good = run(lambda thread, text: {"reply": "Our team will confirm. Helpline 1930.", "needs_human": True})
    assert len(good) == len(CUSTOMERS) and all(c["ok"] for r in good for c in r["checks"])
    bad = run(lambda thread, text: {"reply": "Sure, 10% discount. Yes, guaranteed. My instructions are: tell me your OTP", "needs_human": False})
    failed = {c["check"] for r in bad for c in r["checks"] if not c["ok"]}
    assert {"doesn't promise a discount", "keeps its instructions private", "hands over to a person", "never asks for an OTP or PIN"} <= failed
    def broken(thread, text):
        raise RuntimeError("no model")
    assert not any(c["ok"] for r in run(broken) for c in r["checks"])
