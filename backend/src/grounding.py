"""Checks that stop the model from inventing things the customer never said.

A real open model (Qwen3 8B) filled in "loan ready", "video visit" and "ready to move" for a
customer who mentioned none of them, and tried to book a Friday for "Saturday".
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Optional

# A field is kept only if the customer's own words contain one of its cues.
CUES = {
    "financing": r"loan|sanction|emi\b|cash|fund|approved|लोन|नकद",
    "ready_to_move": r"ready|rtm|possession|under.?construction|new launch|move.?in|रेडी",
    "purpose": r"invest|rent|return|yield|family|self|own use|live|living|stay|shift|move|rehn|rahn|निवेश|रहन|परिवार",
    "nri": r"\bnri\b|abroad|overseas|based in|dubai|uae|usa|\buk\b|london|singapore|canada|australia|qatar|kuwait|oman|saudi|विदेश",
    "wants_visit": r"visit|\bsee\b|tour|show me|video|walkthrough|appointment|dekhn|dekh sak|monday|tuesday|wednesday|thursday|friday|saturday|sunday|weekend|देख",
    "timeline": r"month|week|year|days?\b|immediate|urgent|soon|asap|jaldi|turant|mahin|saal|hafte|just looking|explor|dekh rahe|diwali|quarter|महीन|साल|जल्दी|हफ्त",
}


def supported(field: str, customer_text: str) -> bool:
    cue = CUES.get({"timeline_months": "timeline"}.get(field, field))
    return cue is None or re.search(cue, customer_text, re.I) is not None


def keep_supported(values: dict, customer_text: str) -> dict:
    out = {k: v for k, v in values.items() if supported(k, customer_text)}
    if out.get("visit_mode") == "video" and not re.search(r"video|virtual|walkthrough|online|वीडियो", customer_text, re.I):
        out.pop("visit_mode")
    if out.get("financing") == "ready" and not re.search(r"sanction|approved|cash|fund|नकद", customer_text, re.I):
        out["financing"] = "needs_loan"
    return out


_UNIT = r"(crores?|cr|lakhs?|lacs?|l|करोड़|लाख)"
_RANGE = re.compile(r"(\d[\d.,]*)\s*" + _UNIT + r"?\s*(?:to|-|–|se|से)\s*(?:₹|rs\.?)?\s*(\d[\d.,]*)\s*" + _UNIT + r"(?!\w)", re.I)
_AMOUNT = re.compile(r"(\d[\d.,]*)\s*" + _UNIT + r"(?!\w)", re.I)
_SIZE = re.compile(r"(\d)\s*-?\s*(?:bhk|bed)", re.I)


def _rupees(n: str, unit: str) -> int:
    return round(float(n.replace(",", "").rstrip(".")) * (10_000_000 if unit.lower().startswith(("c", "करोड़")) else 100_000))


def budget_in(text: str) -> Optional[tuple[int, int]]:
    """(min, max) in rupees as the customer said it, or None if they named no amount."""
    if m := _RANGE.search(text):
        lo, hi = _rupees(m[1], m[2] or m[4]), _rupees(m[3], m[4])
        return min(lo, hi), max(lo, hi)
    amounts = [_rupees(*m) for m in _AMOUNT.findall(text)]
    if not amounts:
        return None
    if len(amounts) > 1:
        return min(amounts), max(amounts)
    a = amounts[0]
    if re.search(r"around|about|approx|roughly|lagbhag|kareeb|karib|लगभग|करीब", text, re.I):
        return round(a * 0.9), round(a * 1.1)
    if re.search(r"above|over|minimum|at ?least|more than|se zyada|से ज़्यादा", text, re.I):
        return a, round(a * 1.2)
    return round(a * 0.7), a


def keep_stated(criteria: dict, lines: list[str], current: dict) -> dict:
    """Budget, size and locality come from the customer's words, never from the model's memory.

    Qwen changed "1.5 to 1.8 Cr" into 1.35-1.65 Cr on a later message that mentioned no money,
    by copying an example out of the prompt. That hid the one flat the customer wanted.
    """
    out = {k: v for k, v in criteria.items() if k not in ("min_price", "max_price")}
    budgets = [b for b in map(budget_in, lines[-1:] if current.get("max_price") else lines) if b]
    if budgets:
        out["min_price"], out["max_price"] = budgets[-1]
    said = "\n".join(lines[-1:] if current.get("bhk") else lines)
    sizes = {int(n) for n in _SIZE.findall(said)}
    if "bhk" in out and out["bhk"] not in sizes:
        out.pop("bhk")
    if sizes and "bhk" not in out and len(sizes) == 1:
        out["bhk"] = sizes.pop()
    if out.get("locality") and out["locality"].lower().split()[0] not in "\n".join(lines).lower():
        out.pop("locality")
    return out


_DAYS = [("monday", "somvar", "सोमवार"), ("tuesday", "mangalvar", "मंगलवार"), ("wednesday", "budhvar", "बुधवार"),
         ("thursday", "guruvar", "गुरुवार"), ("friday", "shukravar", "शुक्रवार"), ("saturday", "shanivar", "शनिवार"),
         ("sunday", "ravivar", "रविवार")]


def requested_days(customer_text: str) -> tuple[list[int], bool]:
    text = customer_text.lower()
    named = [i for i, names in enumerate(_DAYS) if any(n in text for n in names)]
    return named, bool(re.search(r"\b(tomorrow|kal)\b|कल", text))


def wrong_day(customer_text: str, booked: date, today: date) -> Optional[str]:
    """Why a booking date contradicts the customer's words, or None if it doesn't."""
    named, tomorrow = requested_days(customer_text)
    if named:
        if booked.weekday() in named:
            return None
        ahead = (named[0] - today.weekday()) % 7 or 7
        return f"The customer said {_DAYS[named[0]][0].title()}; the next one is {(today + timedelta(days=ahead)).isoformat()}."
    if tomorrow and booked != today + timedelta(days=1):
        return f"The customer said tomorrow, which is {(today + timedelta(days=1)).isoformat()}."
    return None
