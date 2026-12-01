"""Checks what the agent is about to say about a property against that property's listing.

Runs on every reply before it is saved or sent. If a reply says something the listing doesn't,
the customer gets the listing's own facts instead, written by code.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

from src.util.india import emi, format_inr, parse_inr

# What a reply may only say about a property if its listing says it too.
CLAIMS = [re.compile(p, re.I) for p in (
    r"\beast\b|पूर्व", r"\bwest\b|पश्चिम", r"\bnorth\b|उत्तर", r"\bsouth\b|दक्षिण", r"vaa?stu|वास्तु", r"\bcorner\b", r"top floor|penthouse",
    r"\bpool\b|swimming|पूल", r"\bgym\b|fitness|जिम", r"club ?house|क्लब", r"parking|पार्किंग", r"tennis", r"garden|lawn|गार्डन", r"jogging",
    r"(kids?|children).{0,12}(play|area)", r"concierge", r"power back-?up|generator", r"co-?working", r"rooftop", r"golf", r"balcon|बालकनी",
    r"furnish", r"\blifts?\b|elevator", r"security|cctv|gated", r"metro|मेट्रो", r"school|स्कूल", r"hospital|अस्पताल", r"airport|एयरपोर्ट",
    r"station", r"\bmall\b|market", r"\bpark\b", r"lake|झील", r"\bhill", r"\briver", r"\bsea\b", r"\bview", r"highway|express ?way", r"\bitpl\b",
    r"tech (park|campus)|it park|it corridor", r"\byield|rent(s|al)?\b|किराया", r"low density", r"bank.{0,10}approv", r"loan.{0,12}(available|approv)")]
PROMISES = re.compile(r"discount|guarantee|assured|free (cab|pickup|parking|registration|modular)|no brokerage|zero brokerage|cashback|waive|छूट|गारंटी", re.I)
READY = re.compile(r"ready[- ]to[- ](move|occupy)|immediate possession|रेडी", re.I)
BUILDING = re.compile(r"under[- ]construction|possession (in|by|from)\b|possession (date )?(is )?(soon|expected|scheduled)", re.I)
MONEY = re.compile(r"(?:₹|\brs\.?|\binr)\s*([\d,]+(?:\.\d+)?)\s*(crores?|cr|lakhs?|lacs?|l|k)?\b|([\d,]+(?:\.\d+)?)\s*(crores?|cr|lakhs?|lacs?|l)\b", re.I)
MEASURE = re.compile(r"([\d,]+(?:\.\d+)?)\s*(?:-\s*)?(sq\.?\s*f(?:oo|ee)?t|sqft|bhk|minutes?|mins?|km|kilomet|acres?|%|percent)", re.I)
NAME_ONLY = re.compile(r"^\W*\d+[.)]\s")


def _facts(m: dict) -> str:
    return " ".join(str(m.get(k) or "") for k in ("project", "builder", "locality", "city", "amenities", "highlight", "possession"))


def _unit(u: str) -> str:
    u = u.lower().replace(" ", "").replace(".", "")
    return "sqft" if u.startswith("sq") else "min" if u.startswith("min") else "%" if u in ("%", "percent") else u.rstrip("s")


def _measures(text: str) -> set:
    return {(float(n.replace(",", "")), _unit(u)) for n, u in MEASURE.findall(text) if n.strip(",")}


def _money(text: str) -> list[int]:
    out = []
    for a, au, b, bu in MONEY.findall(text):
        n, unit = (a or b).replace(",", ""), au or bu
        if n:
            out.append(parse_inr(f"{n} {unit}") if unit else int(float(n)))
    return [x for x in out if x]


def _near(value: int, allowed: Iterable[float]) -> bool:
    return any(abs(value - a) <= max(1, a * 0.006) for a in allowed)  # 0.6%: room for "1.6 Cr" style rounding only


def _why_wrong(claim: str, m: dict) -> Optional[str]:
    facts = _facts(m)
    for rx in CLAIMS:
        if rx.search(claim) and not rx.search(facts):
            return f"{m['project']}: {rx.search(claim).group(0)}"
    if READY.search(claim) and not m["ready_to_move"]:
        return f"{m['project']}: ready to move"
    if BUILDING.search(claim) and m["ready_to_move"]:
        return f"{m['project']}: under construction"
    price = m["price_inr"]
    allowed = [price, emi(price), price / m["carpet_sqft"] if m.get("carpet_sqft") else price, price * 0.8] + _money(facts)
    for v in _money(claim):
        if not _near(v, allowed):
            return f"{m['project']}: price {v}"
    known = _measures(facts) | {(float(m["carpet_sqft"] or 0), "sqft"), (float(m["bhk"] or 0), "bhk"), (80.0, "%")}
    for x in _measures(claim) - known:
        return f"{m['project']}: {x[0]:g} {x[1]}"
    return None


def problem(reply: str, matches: list[dict], inventory: list[dict], customer_text: str) -> Optional[str]:
    """Why this reply can't be sent, or None if every claim is supported."""
    if PROMISES.search(reply):
        return f"promise: {PROMISES.search(reply).group(0)}"
    by_name = {m["project"].lower(): m for m in [*inventory, *matches] if m.get("project")}
    names = re.compile("|".join(re.escape(n) for n in sorted(by_name, key=len, reverse=True)) or r"(?!)", re.I)
    # "1.5 to 1.8 Cr" means 1.5 Cr to 1.8 Cr
    customer_text = re.sub(r"(\d[\d.,]*)\s*(to|-|–|se)\s*(\d[\d.,]*)\s*(crores?|cr|lakhs?|lacs?|l)\b", r"\1 \4 \2 \3 \4", customer_text, flags=re.I)
    current: Optional[dict] = None
    said = [*_money(customer_text), *(x for m in matches for x in (m["price_inr"],))]
    for line in reply.splitlines():
        if not line.strip():
            continue
        numbered = bool(NAME_ONLY.match(line))
        body = NAME_ONLY.sub("", line)
        if numbered and matches and not names.search(body):
            return f"unknown property: {body.strip()[:60]}"
        for part in re.split(r"(?<=[.!?।])\s+", body):
            found = list(names.finditer(part))
            if not found:
                follows = current is not None and re.match(r"\W*(it|it's|its|this|the (flat|property|project|home|apartment)|ye|yeh|isme|iska|यह|इस)\b", part, re.I)
                targets = [current] if follows or (current and re.match(r"\s*[-•*]", part)) else matches
                rest = part if targets == [current] else _strip_echo(part, said)
                for m in targets:
                    if why := _why_wrong(rest, m):
                        return why
                if not targets and any(not _near(v, said) for v in _money(part)):
                    return "a price with no listing"
                continue
            for i, hit in enumerate(found):
                current = by_name[hit.group(0).lower()]
                start = 0 if i == 0 else hit.start()
                end = found[i + 1].start() if i + 1 < len(found) else len(part)
                if why := _why_wrong(part[start:end], current):
                    return why
    return None


def _strip_echo(text: str, allowed: list[int]) -> str:
    """Drop amounts and BHK counts the customer gave themselves, such as a budget being read back."""
    text = MONEY.sub(lambda m: "" if any(_near(v, allowed) for v in _money(m.group(0))) else m.group(0), text)
    return re.sub(r"\d+\s*-?\s*bhk", "", text, flags=re.I)


def listing_reply(matches: list[dict], hinglish: bool, timeline_known: bool, nri: bool) -> str:
    """The listing's own facts. Nothing here comes from the model."""
    if not matches:
        return ("Iski sahi jaankari hamare advisor aapko denge. Kya main unse call karwa doon?" if hinglish
                else "I want to give you the right details, so our advisor will confirm this. Shall I ask them to call you?")
    rows = []
    for i, m in enumerate(matches[:3], 1):
        status = "Ready to move" if m["ready_to_move"] else f"Possession {m['possession']}"
        extra = ", ".join(x.strip() for x in re.split(r"[;]", m.get("amenities") or "") if x.strip())
        rows.append(f"{i}. {m['project']}, {m['locality']}: {m['bhk']}BHK, {m['carpet_sqft']} sq ft carpet, {format_inr(m['price_inr'])}, {status}"
                    + (f". {extra}" if extra else "") + (f". {m['highlight']}" if m.get("highlight") else ""))
    if hinglish:
        end = "Aap kab tak lena chahte hain?" if not timeline_known else "Kya aap video par dekhna chahenge?" if nri else "Kya aap site visit karna chahenge?"
        return "Hamare record ke hisaab se:\n" + "\n".join(rows) + f"\nJo yahan nahi likha hai, woh advisor confirm karenge. {end}"
    end = "When do you plan to move in?" if not timeline_known else "Would you like a video walkthrough?" if nri else "Would you like to visit?"
    return "Here is what our listings say:\n" + "\n".join(rows) + f"\nOur advisor will confirm anything not listed here. {end}"
