"""Reads a customer's message with plain rules: does a person have to answer it, and did they ask us to stop?

No AI call. A wrong "a person should look" costs the owner a minute; an assistant arguing with someone who was
defrauded or bereaved costs the customer. English, Hinglish and Hindi.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Optional


def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text or ""))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    return " ".join(text.replace("’", "'").casefold().split())


@dataclass(frozen=True)
class Route:
    topic: str
    why: str


# "What if it arrives damaged?" and "refund policy?" are ordinary questions, not problems.
_HYPOTHETICAL = re.compile(r"\b(if|in case|agar|policy|policies)\b|अगर")
# topic, why a person is needed, is a hypothetical fine for the assistant?, pattern. The first match wins.
_RULES = [(topic, why, skip, re.compile(pattern)) for topic, why, skip, pattern in (
    ("Safety", "They may be the target of fraud, or have shared a secret code.", False,
     r"\b(fraud|scam|scammed|scammer|dhokh?a|phishing|hacked)\b|धोखा|फ्रॉड|"
     r"\b(shared|gave|told|sent|bata diya|de diya)\b.{0,25}\b(otp|cvv|pin|password)\b|"
     r"\b(otp|cvv|upi pin|password)\b.{0,30}\b(shared|asked|asking|maang\w*|mang\w*|de diya|bata diya)\b|"
     r"money (was |has been |got )?stolen"),
    ("Bereavement or emergency", "Someone has died or been hurt. A person should reply with care.", False,
     r"passed away|\b(died|demise|dehant)\b|\bmet with an accident\b|\bhad an accident\b|medical emergency|"
     r"(it'?s|this is) an emergency|nahi rahe\b|guzar ga(ye|yi|ya)|मृत्यु|देहांत|दुर्घटना"),
    ("Complaint", "They are unhappy, or mention a complaint or legal step.", False,
     r"\bcomplain(t|ts|ing)?\b|consumer (court|forum)|legal (notice|action)|\bshikaya?t\b|शिकायत|"
     r"\b(worst|pathetic|useless|cheated|cheating|misled|harass\w*|frustrated|disappointed|bakwas)\b|"
     r"(bad|poor|terrible|rude) (service|experience|support|staff|behaviou?r)|"
     r"(nobody|no one|no body|koi).{0,20}\b(repl\w*|respond\w*|answer\w*|pick\w*|jawab)\b"),
    ("Problem with an order", "Something they received is wrong or damaged.", True,
     r"\b(wrong|damaged|broken|defective|torn|tuta|toota|phata|kharab|galat)\b.{0,30}"
     r"\b(received|got|came|arrived|nikl[ai]|mil[ai]|aay[ai]|bheja|sent|delivered)\b|"
     r"\b(received|got|sent|delivered|mil[ai])\b.{0,30}\b(wrong|damaged|broken|defective|torn)\b|खराब|टूटा"),
    ("Money dispute", "They are asking for money back or dispute a charge. Check the records first.", True,
     r"\b(want|need|give|where|when|my|mera|still|process|not|no)\b.{0,25}\brefund\b|"
     r"\brefund\b.{0,25}\b(not|nahi|pending|karo|kar do|chahiye|kab)\b|"
     r"\bmoney back\b(?! guarantee)|\bpais[ae] (wapas|vapas|kat)|(पैसे|पैसा) (वापस|कट)|रिफंड|"
     r"(deducted|debited|charged) (twice|two times|again|extra|wrong\w*)|\bdouble (payment|charge\w*)\b|\bovercharged\b"),
    ("Wants a person", "They asked for a person.", False,
     r"\b(talk|speak|connect|transfer|chat)( me)?( to| with)? (a |an |the |your |some )?"
     r"(human|real person|person|manager|owner|supervisor|someone|somebody|advisor|agent)\b|"
     r"\b(real person|insaan|human being)\b|(kisi|manager|owner|malik) se baat|इंसान|मैनेजर से बात"),
)]


def route(text: str) -> Optional[Route]:
    """The reason a person must answer this message, or None when the assistant may try."""
    t = clean(text)
    for topic, why, skip_hypothetical, pattern in _RULES:
        if pattern.search(t) and not (skip_hypothetical and _HYPOTHETICAL.search(t)):
            return Route(topic, why)
    return None


# ---------- opt-outs ----------
_STOP_EXACT = {"stop", "unsubscribe", "stop promotions", "stop messages", "opt out", "optout", "band karo", "no more messages",
               "बंद करो", "रुको", "मैसेज बंद करो"}
_STOP_PHRASE = re.compile(
    r"\b(stop|quit) (messaging|texting|contacting|spamming|sending|calling)\b|"
    r"\b(don'?t|do not|never) (message|text|contact|whatsapp|spam|call|send)( me)?\b|"
    r"\b(remove|delete) (my|this) number\b|\btake me off\b|\bunsubscribe me\b|"
    r"\b(message|msg|whatsapp|call|sms|phone) (mat|na|nahi) (kar\w*|bhej\w*)\b|\bmat (bhejo|bhejna|karo)\b|"
    r"\b(message|msg|messages|msgs) band (karo|kar do|kijiye)\b|"
    r"(मैसेज|मेसेज|कॉल|फोन|फ़ोन) मत (कर|भेज)|(मैसेज|मेसेज|कॉल) बंद कर")
# "Don't call me before 6", "don't call, just WhatsApp" and "don't send that one" are not requests to stop messages.
_NOT_STOP = re.compile(r"\b(before|after|until|till|now|today|tonight|abhi|aaj|baje|am|pm|later|tomorrow|kal|instead|just|only|"
                       r"that one|this one|location|photo|photos|video|brochure)\b|\?$|अभी|आज|बजे|कल")


def is_opt_out(text: str) -> bool:
    t = clean(text)
    letters = " ".join(re.sub(r"[^\w\u0900-\u097f]+", " ", t).split())
    if letters in _STOP_EXACT or re.fullmatch(r"sto+p+( (it|please|pls|now|this|all))?|(please|pls) stop", letters):
        return True
    return len(t) <= 200 and bool(_STOP_PHRASE.search(t)) and not _NOT_STOP.search(t)


# ---------- private details ----------
_CODES = re.compile(r"(\b(?:otp|cvv|pin|password|code)\b\D{0,12})\d{3,8}\b|(?<![\d+])(?:\d[ -]?){11,18}\d(?!\d)", re.I)
_PRIVATE = (
    (re.compile(r"(?:https?://|www\.)\S+", re.I), "[link]"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*"), "[email]"),
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b|\b\d{2}[A-Z]{5}\d{4}[A-Z]\w{3}\b", re.I), "[number]"),
    (re.compile(r"(?<!\d)\+?\d(?:[\s-]?\d){4,}(?!\d)"), "[number]"),
    (re.compile(r"(?i)\b(my name is|this is|mera naam|i am|i'm) (?-i:[A-Z][a-z]+(?: [A-Z][a-z]+)?)"), r"\1 [name]"),
)


def _hide(m: re.Match) -> str:
    if m.group(1):
        return m.group(1) + "••••"
    digits = re.sub(r"\D", "", m.group(0))
    # 12 digits starting 91 is an Indian mobile number, which the owner needs to see
    return m.group(0) if len(digits) == 12 and re.match(r"91[6-9]", digits) else "••••"


def mask(text: str) -> str:
    """Hide OTPs, card and Aadhaar numbers. Nobody here needs them, so they are never stored."""
    return _CODES.sub(_hide, text or "")


def redact(text: str, *names: str) -> str:
    """Take out whatever identifies a customer, before a message is kept to learn from."""
    for pattern, label in _PRIVATE:
        text = pattern.sub(label, text)
    for name in names:
        for part in re.findall(r"[^\W\d_]{3,}", name or ""):
            text = re.sub(rf"(?i)\b{re.escape(part)}\b", "[name]", text)
    return text.strip()


# ---------- what the customer is told while a person takes over ----------
_HINGLISH = re.compile(r"\b(hai|hain|nahi|mera|meri|mujhe|karo|kya|aap|kab|diya|gaya|gayi|baat|chahiye|wapas|raha|rahe)\b")


def language(text: str) -> str:
    if re.search(r"[\u0900-\u097f]", text or ""):
        return "hi"
    return "hinglish" if _HINGLISH.search(clean(text)) else "en"


_HOLD = {
    "en": "Thank you for telling us. I've passed this to the team at {firm}, and a person will get back to you.",
    "hinglish": "Batane ke liye dhanyavaad. Maine yeh {firm} ki team ko bhej diya hai, hamari team aapse khud baat karegi.",
    "hi": "बताने के लिए धन्यवाद। मैंने यह {firm} की टीम को भेज दिया है, हमारी टीम आपसे खुद बात करेगी।",
}
_SAFETY = {
    "en": " Please don't share any OTP, PIN or password with anyone, including us. If money has left your account, "
          "call your bank's official number now, or the cyber crime helpline 1930.",
    "hinglish": " Koi bhi OTP, PIN ya password kisi ke saath share na karein, hamare saath bhi nahi. Agar account se paise "
                "gaye hain to abhi apne bank ke official number ya cyber crime helpline 1930 par call karein.",
    "hi": " कोई भी OTP, PIN या पासवर्ड किसी को न बताएं, हमें भी नहीं। अगर खाते से पैसे गए हैं तो अभी अपने बैंक के "
          "आधिकारिक नंबर या साइबर क्राइम हेल्पलाइन 1930 पर कॉल करें।",
}
_SORRY = {
    "en": "We are very sorry to hear this. I've told the team at {firm}, and a person will get back to you.",
    "hinglish": "Yeh sunkar bahut dukh hua. Maine {firm} ki team ko bata diya hai, hamari team aapse khud baat karegi.",
    "hi": "यह सुनकर बहुत दुख हुआ। मैंने {firm} की टीम को बता दिया है, हमारी टीम आपसे खुद बात करेगी।",
}
_AGAIN = {
    "en": "Thank you. I've added this for the team.",
    "hinglish": "Dhanyavaad. Maine yeh bhi team ko bata diya hai.",
    "hi": "धन्यवाद। मैंने यह भी टीम को बता दिया है।",
}


def holding_reply(topic: str, text: str, firm: str, already_held: bool = False) -> str:
    lang = language(text)
    if topic == "Safety":  # the safety advice is worth repeating
        return _HOLD[lang].format(firm=firm) + _SAFETY[lang]
    if already_held:
        return _AGAIN[lang]
    return (_SORRY if topic == "Bereavement or emergency" else _HOLD)[lang].format(firm=firm)
