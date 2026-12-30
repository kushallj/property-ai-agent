"""Checks the wording of campaigns, posts and replies before they go out.

Rules, not legal advice: a pass means none of these rules fired. "block" stops the send until the wording changes;
"warn" is for the owner to look at.

What the rules rest on:
- Consumer Protection Act 2019 and the 2022 guidelines on misleading advertisements; the ASCI code: no promise that
  can't be proved, no false urgency.
- RERA Act 2016: section 3 (no advertising or booking before a project is registered) and section 11(2) (ads must show
  the RERA registration number and the authority's website).
- BIS hallmarking rules: purity claims need the hallmark to back them.
"""
from __future__ import annotations

import re
import unicodedata

NOTE = "Automated check, not legal advice."
MAX_CHARS = 20_000
_LOOKALIKES = str.maketrans("аеорсухіјѕԁАВЕКМНОРСТХοαρν", "aeopcyxijsdABEKMHOPCTXoapv")

_NEGATED = re.compile(r"\b(not|no|never|don'?t|doesn'?t|isn'?t|aren'?t|can'?t|cannot|avoid|beware of|without|nahi)\b[\s\w'-]{0,24}$", re.I)


def _rx(*parts: str) -> re.Pattern:
    return re.compile("|".join(parts), re.I)


# rule, severity, business types (None = all), title, how to fix it, pattern
RULES = (
    ("PROMISED_RETURN", "block", None, "Promises a return or profit",
     "Remove the promise. Nobody can guarantee rent, resale value or profit.",
     _rx(r"\b(guarantee[ds]?|assured|fixed|sure[- ]?shot|pakka)\s+(\w+\s+){0,2}(returns?|rent(al)?s?|income|profits?|appreciation|yield)\b",
         r"\b(returns?|rent(al)?s?|income|profits?|appreciation)\s+(\w+\s+){0,2}(guarantee[ds]?|assured|pakka)\b",
         r"\bdouble (your|the) money\b", r"\bpais[ae] (double|dugna)\b", r"\brisk[- ]?free (investment|returns?)\b",
         r"गारंटी\w*\s*(रिटर्न|किराया|मुनाफा)", r"पैसा\s*(डबल|दुगना)")),
    ("PROMISED_LOAN", "block", None, "Promises loan approval",
     "Say that the bank decides, for example “Home loan help available, subject to bank approval”.",
     _rx(r"\b(guarantee[ds]?|assured|100\s*%|sure)\s+(home\s+)?(loan|approval|sanction)\b", r"\bloan\s+(approval\s+)?(guarantee[ds]?|pakka)\b")),
    ("ASKS_FOR_SECRET", "block", None, "Asks for an OTP, PIN or password",
     "Remove it. Never ask a customer for a secret code.",
     _rx(r"\b(share|send|tell|give|enter|provide|bhej\w*|batao|bataiye)\b[^.\n?]{0,35}\b(otp|upi pin|pin|cvv|password)\b(?!\s*code)")),
    ("BEFORE_RERA", "block", ("real_estate",), "Takes bookings before RERA registration",
     "A project can't be advertised or booked before it is registered with RERA.",
     _rx(r"\bpre[- ]?launch\b[^.\n]{0,40}\b(book\w*|offer|price|rate|discount|open)\b", r"\b(rera)\s+(pending|awaited|applied|under process)\b")),
    ("FALSE_URGENCY", "warn", None, "Pressure to hurry",
     "Keep it only if the deadline is real, and say the date.",
     _rx(r"\blast chance\b", r"\bhurry\b", r"\bonly today\b", r"\bjaldi (karo|karein|kijiye)\b", r"\bdon'?t miss\b",
         r"\b(limited|few) (time|period|units?|pieces?)( left| only| offer)?\b", r"जल्दी\s*कर")),
    ("SUPERLATIVE", "warn", None, "Claims to be the best, first or cheapest",
     "Remove it, or name the source and date that prove it.",
     _rx(r"\bno\.?\s*1\b", r"#\s*1\b", r"\bnumber one\b", r"\bbest (price|rate|quality|deal|builder|project|in)\b", r"\b(cheapest|lowest price)\b",
         r"\bsabse (sasta|accha|achha)\b", r"सबसे\s*(सस्ता|अच्छा)")),
    ("PURITY", "warn", ("jewellery",), "Makes a purity or hallmark claim",
     "Make sure every piece in the message carries the BIS hallmark or a certificate you can show.",
     _rx(r"\b(916|925|22\s?k(t|arat)?|24\s?k(t|arat)?|hallmark(ed)?|pure (gold|silver)|certified diamonds?)\b")),
)
_RERA_NUMBER = re.compile(r"\b(maha)?rera\b[^\n]{0,40}\d{3,}|\b(P\d{11}|PRM/KA/|UPRERAPRJ|RAJ/P/)", re.I)
_PROJECT_AD = re.compile(r"\b(bhk|new (launch|project)|launch\w*|possession|carpet area|towers?|villas?|plots?|flats?|apartments?)\b", re.I)


def _prepare(text: str) -> str:
    """Hidden characters and look-alike letters can't split a phrase the rules look for."""
    text = unicodedata.normalize("NFKC", str(text or "")[:MAX_CHARS]).replace("’", "'")
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf").translate(_LOOKALIKES)


def check(text: str, business_type: str = "real_estate", kind: str = "message") -> dict:
    """kind: 'ad' (campaign or public post) or 'message' (a reply to one customer).

    Returns {"verdict": pass|warn|block, "findings": [{rule, severity, title, fix, excerpt}], "note"}.
    """
    text = _prepare(text)
    findings = []
    for rule, severity, types, title, fix, pattern in RULES:
        if types and business_type not in types:
            continue
        for m in pattern.finditer(text):
            if severity == "block" and (_NEGATED.search(text[max(0, m.start() - 40):m.start()]) or re.search(r"\b(not|never|nahi)\b", m.group(0), re.I)):
                continue  # "returns are not guaranteed", "never share your OTP"
            findings.append({"rule": rule, "severity": severity, "title": title, "fix": fix, "excerpt": m.group(0)[:80]})
            break
    if kind == "ad" and business_type == "real_estate" and _PROJECT_AD.search(text) and not _RERA_NUMBER.search(text):
        findings.append({"rule": "RERA_NUMBER", "severity": "warn", "title": "No RERA number",
                         "fix": "An ad for a project must show its RERA number and the RERA website.", "excerpt": ""})
    severities = {f["severity"] for f in findings}
    verdict = "block" if "block" in severities else "warn" if severities else "pass"
    return {"verdict": verdict, "findings": findings, "note": NOTE}


def blocked(text: str, business_type: str, kind: str = "message") -> str:
    """Why this wording can't go out, or an empty string."""
    stops = [f for f in check(text, business_type, kind)["findings"] if f["severity"] == "block"]
    return " ".join(f"{f['title']} (“{f['excerpt']}”). {f['fix']}" for f in stops)
