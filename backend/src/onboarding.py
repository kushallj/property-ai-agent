"""Set up a new business in minutes, from whatever text the owner already has.

Paste a WhatsApp Business profile, a Google listing, a visiting card, a price list or a few lines typed in Hindi or
English. `read_business` pulls out what it can in plain code (no AI call, so it is instant, free and the same every
time): the business name, its trade, phone numbers, GSTIN, hours, city, address, UPI ID, links and priced items.
`create` turns that into a working account: the tenant, its team of agents, approved answers for the questions every
shop gets ("what are your timings", "where are you"), and the owner's number for approvals.

Progress is kept per account in `onboarding`, step by step, with the time each step finished, so the setup screen can
show the office filling up and how long the whole thing took.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Optional
from urllib.parse import quote

from src import business, tenancy
from src.util import db
from src.util.india import now_ist, parse_inr

STEPS = ("profile", "team", "whatsapp", "telegram", "test", "live")
OPTIONAL = {"telegram"}  # live needs WhatsApp or Telegram, not both


# ---------- the team each trade gets ----------
@dataclass(frozen=True)
class Agent:
    key: str
    name: str  # the persona's name, shown at the desk
    role_en: str
    role_hi: str
    does_en: str
    does_hi: str


_RECEPTION = Agent("reception", "Riya", "Reception", "रिसेप्शन", "Answers every WhatsApp and Telegram message, day and night, in Hindi, English or Hinglish.",
                   "हर WhatsApp और Telegram मैसेज का जवाब, दिन-रात, हिंदी, English या Hinglish में।")
_MISSED = Agent("missed_calls", "Arjun", "Missed calls", "मिस्ड कॉल", "Sends a WhatsApp to every caller you couldn't pick up, so no enquiry is lost.",
                "जो कॉल आप उठा नहीं पाए, उस ग्राहक को तुरंत WhatsApp भेजता है, ताकि कोई ग्राहक न छूटे।")
_ACCOUNTS = Agent("accounts", "Meera", "Payments", "पेमेंट", "Tells you who to remind or call about money owed, and matches bank credits to invoices.",
                  "बताती है किसे पेमेंट की याद दिलानी है या कॉल करना है, और बैंक में आए पैसे को बिल से मिलाती है।")
_CAMPAIGNS = Agent("campaigns", "Kabir", "Campaigns", "कैंपेन", "Sends your offers to customers who agreed, and stops for anyone who says STOP.",
                   "आपके ऑफ़र उन ग्राहकों को भेजता है जिन्होंने हाँ कहा है, और STOP कहने वालों को कभी नहीं।")
_MANAGER = Agent("manager", "Dev", "Morning brief", "सुबह की रिपोर्ट", "Sends you one WhatsApp at 8:30 every morning with what needs you today.",
                 "हर सुबह 8:30 बजे एक WhatsApp: आज आपको क्या देखना है।")

TEAMS: dict[str, tuple[Agent, ...]] = {
    "real_estate": (
        _RECEPTION,
        Agent("leads", "Zoya", "Lead scoring", "लीड स्कोरिंग", "Scores every buyer out of 100 on budget, timeline and loan, and alerts you to hot ones.",
              "हर खरीदार को बजट, समय और लोन के हिसाब से 100 में से नंबर देती है, और हॉट लीड पर आपको बताती है।"),
        Agent("visits", "Vikram", "Site visits", "साइट विज़िट", "Books site visits and video walkthroughs, after you reply YES on WhatsApp.",
              "साइट विज़िट और वीडियो टूर बुक करता है, आपके WhatsApp पर YES कहने के बाद ही।"),
        _MISSED, _CAMPAIGNS, _ACCOUNTS, _MANAGER),
    "garments": (
        _RECEPTION,
        Agent("catalogue", "Sana", "Catalogue and photos", "कैटलॉग और फ़ोटो", "Answers price, MOQ and stock from your own price list and sends product photos.",
              "आपकी अपनी रेट लिस्ट से रेट, MOQ और स्टॉक बताती है और प्रोडक्ट की फ़ोटो भेजती है।"),
        Agent("kyc", "Rohit", "Buyer GST check", "GST जाँच", "Collects wholesale buyers' firm and GST details before an order.",
              "ऑर्डर से पहले होलसेल खरीदार की फ़र्म और GST की जानकारी लेता है।"),
        _MISSED, _CAMPAIGNS, _ACCOUNTS, _MANAGER),
    "jewellery": (
        _RECEPTION,
        Agent("catalogue", "Sana", "Catalogue and photos", "कैटलॉग और फ़ोटो", "Answers from your own catalogue and sends photos of each piece.",
              "आपके अपने कैटलॉग से जवाब देती है और हर पीस की फ़ोटो भेजती है।"),
        _MISSED, _CAMPAIGNS, _ACCOUNTS, _MANAGER),
    "construction": (
        _RECEPTION,
        Agent("quotes", "Raghav", "Quote desk", "कोटेशन", "Gives your published rates and MOQ, and collects material, site, quantity and date for a quote.",
              "आपके रेट और MOQ बताता है, और कोटेशन के लिए माल, साइट, मात्रा और तारीख़ पूछता है।"),
        _MISSED, _ACCOUNTS, _MANAGER),
}


def team(trade: str) -> list[dict]:
    return [a.__dict__.copy() for a in TEAMS.get(trade, TEAMS["real_estate"])]


# ---------- reading what the owner pasted ----------
_TRADE_WORDS = {
    "real_estate": r"propert|real ?estate|realty|realtor|\bflats?\b|\bbhk\b|\bplots?\b|villa|apartment|builder|\brera\b|\brent(al)?\b|lease|"
                   r"broker|makaan|\bghar\b|फ्लैट|प्लॉट|प्रॉपर्टी|मकान|संपत्ति",
    "garments": r"kurti|saree|sari\b|lehenga|garment|fabric|cloth|apparel|boutique|textile|readymade|dupatta|jeans|shirt|suits?\b|ethnic|"
                r"hosiery|कपड़ा|कपड़े|साड़ी|कुर्ती|लहंगा",
    "jewellery": r"jewel|gold|silver|diamond|\brings?\b|necklace|earring|bangle|hallmark|ornament|gehne|mangalsutra|payal|सोना|चांदी|आभूषण|ज्वेलर्स|गहने",
    "construction": r"cement|\bsteel\b|\btmt\b|\bsand\b|bricks?|aggregate|construction|\brmc\b|plywood|\btiles\b|sariya|building material|"
                    r"सीमेंट|ईंट|सरिया|बजरी|रेत",
}
_NAME_WORDS = (r"\b(pvt|private|ltd|limited|llp|enterprises?|traders?|trading|jewell?ers|realty|properties|estates?|fashions?|textiles?|"
               r"builders?|developers?|associates|agency|agencies|emporium|creations?|collections?|house|mart|store|stores|"
               r"industries|exports?|infra|materials?|& sons|and sons)\b")
_ADDRESS_WORDS = (r"\b(road|rd\.?|marg|nagar|sector|market|bazaa?r|shop no|plot no|floor|near|opp\.?|opposite|gali|chowk|lane|colony|"
                  r"phase|block|complex|mall|plaza|street|st\.)\b|मार्ग|नगर|बाज़ार|बाजार|चौक|गली|सेक्टर")
CITIES = {
    "Delhi": ("delhi", "new delhi", "दिल्ली"), "Mumbai": ("mumbai", "bombay", "मुंबई"), "Bengaluru": ("bengaluru", "bangalore", "बेंगलुरु"),
    "Pune": ("pune", "पुणे"), "Hyderabad": ("hyderabad", "हैदराबाद"), "Chennai": ("chennai", "madras", "चेन्नई"),
    "Kolkata": ("kolkata", "calcutta", "कोलकाता"), "Ahmedabad": ("ahmedabad", "अहमदाबाद"), "Surat": ("surat", "सूरत"),
    "Jaipur": ("jaipur", "जयपुर"), "Lucknow": ("lucknow", "लखनऊ"), "Kanpur": ("kanpur", "कानपुर"), "Noida": ("noida", "नोएडा"),
    "Gurugram": ("gurugram", "gurgaon", "गुरुग्राम"), "Ghaziabad": ("ghaziabad", "गाज़ियाबाद", "गाजियाबाद"), "Faridabad": ("faridabad", "फरीदाबाद"),
    "Chandigarh": ("chandigarh", "चंडीगढ़"), "Ludhiana": ("ludhiana", "लुधियाना"), "Amritsar": ("amritsar", "अमृतसर"),
    "Indore": ("indore", "इंदौर"), "Bhopal": ("bhopal", "भोपाल"), "Nagpur": ("nagpur", "नागपुर"), "Nashik": ("nashik", "नासिक"),
    "Vadodara": ("vadodara", "baroda", "वडोदरा"), "Rajkot": ("rajkot", "राजकोट"), "Agra": ("agra", "आगरा"), "Varanasi": ("varanasi", "banaras", "वाराणसी"),
    "Patna": ("patna", "पटना"), "Ranchi": ("ranchi", "रांची"), "Bhubaneswar": ("bhubaneswar", "भुवनेश्वर"), "Guwahati": ("guwahati", "गुवाहाटी"),
    "Kochi": ("kochi", "cochin", "कोच्चि"), "Coimbatore": ("coimbatore", "कोयंबटूर"), "Visakhapatnam": ("visakhapatnam", "vizag", "विशाखापत्तनम"),
    "Meerut": ("meerut", "मेरठ"), "Dehradun": ("dehradun", "देहरादून"), "Jodhpur": ("jodhpur", "जोधपुर"), "Udaipur": ("udaipur", "उदयपुर"),
    "Thane": ("thane", "ठाणे"), "Navi Mumbai": ("navi mumbai", "नवी मुंबई"), "Mysuru": ("mysuru", "mysore", "मैसूर"), "Raipur": ("raipur", "रायपुर"),
}
_DAYS = {"monday": "Monday", "mon": "Monday", "tuesday": "Tuesday", "tue": "Tuesday", "wednesday": "Wednesday", "wed": "Wednesday",
         "thursday": "Thursday", "thu": "Thursday", "friday": "Friday", "fri": "Friday", "saturday": "Saturday", "sat": "Saturday",
         "sunday": "Sunday", "sun": "Sunday", "somvar": "Monday", "mangalvar": "Tuesday", "budhvar": "Wednesday", "guruvar": "Thursday",
         "shukravar": "Friday", "shanivar": "Saturday", "ravivar": "Sunday", "सोमवार": "Monday", "मंगलवार": "Tuesday", "बुधवार": "Wednesday",
         "गुरुवार": "Thursday", "शुक्रवार": "Friday", "शनिवार": "Saturday", "रविवार": "Sunday"}
_PHONE = re.compile(r"(?<![\d+])(?:\+?91[\s-]?|0)?([6-9]\d{4})[\s-]?(\d{5})(?!\d)")
_GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_UPI = re.compile(r"(?<![\w.@])([\w.-]{2,64}@(?:ok(?:axis|sbi|hdfcbank|icici)|ybl|ibl|axl|paytm|upi|apl|yapl|fbl|ptyes|ptsbi|ptaxis|pthdfc|"
                  r"icici|sbi|hdfcbank|axisbank|kotak|federal|indus|yesbank|idfcbank|aubank|rbl|jupiteraxis|freecharge|airtel|jio|slc))\b", re.I)
_URL = re.compile(r"\b(?:https?://)?(?:www\.)?([a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|in|co\.in|net|org|shop|store|biz|info|co))(/[^\s,]*)?", re.I)
_INSTA = re.compile(r"(?:instagram\.com/|insta(?:gram)?\s*[:\-]?\s*@?|ig\s*[:\-]\s*@?)([a-z0-9._]{2,30})", re.I)
_PINCODE = re.compile(r"(?<!\d)([1-9]\d{2}\s?\d{3})(?!\d)")
_PART = r"(?:(subah|सुबह|morning|dopahar|दोपहर|sham|shaam|शाम|evening|raat|रात|night)\s+)?"
_TIME = r"(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.|baje|बजे)?"
_HOURS = re.compile(_PART + _TIME + r"\s*(?:-|–|—|to|till|until|se|से)\s*" + _PART + _TIME, re.I)
_EVENING = ("dopahar", "दोपहर", "sham", "shaam", "शाम", "evening", "raat", "रात", "night")
_PRICE = re.compile(r"^\s*[-•*·]?\s*(?P<item>[^₹:\n]{2,60}?)\s*(?:[:\-–=@]|\bat\b)?\s*(?:₹|rs\.?|inr|rupees?)\s*(?P<price>[\d,]+(?:\.\d+)?"
                    r"(?:\s*(?:cr|crore|crores|l|lakh|lakhs|lac|k))?)\s*(?:(?:/|per)\s*(?P<unit>[a-z\u0900-\u097F]+))?", re.I | re.M)
_MOQ = re.compile(r"(?i)\b(?:moq|min(?:imum)?\.?(?:\s*order)?)\s*[:\-]?\s*(\d{1,6})")
_PRICE_AFTER = re.compile(r"^\s*[-•*·]?\s*(?P<item>[^₹:\n]{2,60}?)(?P<sep>\s*[:\-–=]\s*)(?P<price>\d[\d,]*(?:\.\d+)?\s*(?:cr|crore|crores|l|lakh|lakhs|lac)?)"
                          r"\s*(?:(?:/|per)\s*(?P<unit>[a-z]+))?\s*$", re.I | re.M)


def _clock(h: str, m: Optional[str], ampm: Optional[str], other_ampm: Optional[str] = None, closing: bool = False) -> Optional[str]:
    hour = int(h)
    minute = int(m) if m else 0
    if hour > 23 or minute > 59:
        return None
    mark = (ampm or "").lower().replace(".", "")
    if mark in ("baje", "बजे"):
        mark = ""
    if not mark and hour <= 12:
        # "10 to 8" in a shop means 10 AM to 8 PM
        mark = "pm" if closing and hour < 12 else "am" if not closing and hour >= 7 else ("pm" if hour < 7 else "am")
        if other_ampm and not closing and other_ampm.lower().startswith("a"):
            mark = "am"
    if mark == "pm" and hour < 12:
        hour += 12
    if mark == "am" and hour == 12:
        hour = 0
    suffix = "AM" if hour < 12 else "PM"
    shown = hour % 12 or 12
    return f"{shown}:{minute:02d} {suffix}"


def _hours(text: str) -> tuple[Optional[str], list[str]]:
    hours = None
    for m in _HOURS.finditer(text):
        p1, h1, m1, a1, p2, h2, m2, a2 = m.groups()
        if p1 and not a1:
            a1 = "pm" if p1.lower() in _EVENING and int(h1) < 12 else "am"
        if p2 and not a2:
            a2 = "pm" if p2.lower() in _EVENING and int(h2) < 12 else "am"
        if not (a1 or a2) and not re.search(r"(?i)time|timing|hours|open|khul|बजे|baje|am|pm|samay|समय", text[max(0, m.start() - 40):m.end() + 20]):
            continue  # "2-3 BHK" is not a time
        start, end = _clock(h1, m1, a1, a2), _clock(h2, m2, a2, closing=True)
        if start and end and start != end:
            hours = f"{start} to {end}"
            break
    closed = []
    for m in re.finditer(r"(?i)([a-z\u0900-\u097F]+)\s*(?:[:\-]\s*)?(?:closed|off|holiday|band|बंद|छुट्टी)", text):
        day = _DAYS.get(m.group(1).lower())
        if day and day not in closed:
            closed.append(day)
    for m in re.finditer(r"(?i)(?:closed|off|band|बंद)\s+(?:on\s+)?([a-z\u0900-\u097F]+)", text):
        day = _DAYS.get(m.group(1).lower())
        if day and day not in closed:
            closed.append(day)
    return hours, closed


def _trade(text: str) -> tuple[str, float, dict]:
    low = text.lower()
    scores = {k: len(re.findall(rx, low)) for k, rx in _TRADE_WORDS.items()}
    best = max(scores, key=lambda k: scores[k])
    total = sum(scores.values())
    if not total:
        return "real_estate", 0.0, scores
    return best, round(scores[best] / total, 2), scores


def _phones(text: str) -> list[str]:
    out = []
    for m in _PHONE.finditer(text):
        number = "+91" + m.group(1) + m.group(2)
        if number not in out:
            out.append(number)
    return out


def _city(text: str) -> Optional[str]:
    low = text.lower()
    hits = []
    for city, names in CITIES.items():
        for n in names:
            m = re.search(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", low)
            if m:
                hits.append((m.start(), -len(n), city))
    return min(hits)[2] if hits else None


def _lines(text: str) -> list[str]:
    return [ln.strip(" \t•*-·|") for ln in text.splitlines() if ln.strip(" \t•*-·|")]


def _name(lines: list[str]) -> Optional[str]:
    def plain(ln: str) -> bool:
        return (len(ln) <= 60 and not _PHONE.search(ln) and not _EMAIL.search(ln) and not _URL.search(ln) and "₹" not in ln
                and not re.search(_ADDRESS_WORDS, ln, re.I) and not re.search(r"(?i)\b(timing|hours|open|gst|call|whatsapp|address)\b", ln))
    for ln in lines[:8]:
        for part in (ln, ln.split(",")[0]):
            if re.search(_NAME_WORDS, part, re.I) and plain(part):
                return re.sub(r"\s{2,}", " ", part).strip(" ,.:")
    for ln in lines[:3]:
        if plain(ln) and len(ln.split()) <= 6:
            return ln.strip(" ,.:")
    return None


_LABEL = re.compile(r"(?i)^\s*(address|addr|office|shop|pata|पता|दुकान|ऑफ़िस)\s*[:\-]\s*")
# "2 and 3 BHK flats in Sector 62" describes what they sell, not where they sit
_OFFERING = re.compile(r"(?i)\b(\d\s*bhk|bhk|flats?|apartments?|villas?|plots? for|for sale|for rent|on rent|resale)\b|₹|\brs\.?\s*\d|फ्लैट|किराए|बिक्री")


def _address(lines: list[str], text: str, name: Optional[str] = None) -> Optional[str]:
    def clean(ln: str) -> Optional[str]:
        cleaned = _LABEL.sub("", ln)
        cleaned = _PHONE.sub("", cleaned).strip(" ,.")
        if name and cleaned.lower().startswith(name.lower() + ","):
            cleaned = cleaned[len(name) + 1:].strip(" ,.")
        return cleaned[:160] if len(cleaned) >= 8 else None

    for ln in lines:  # a line they labelled as the address wins
        label = _LABEL.match(ln)
        strong = label and re.match(r"(?i)address|addr|pata|पता", label.group(1))
        placed = re.search(_ADDRESS_WORDS, ln, re.I) or _PINCODE.search(_PHONE.sub(" ", ln))
        if label and (strong or placed) and not re.search(r"(?i)\b(timing|hours)\b", ln) and (found := clean(ln)):
            return found
    for ln in lines:
        if ((re.search(_ADDRESS_WORDS, ln, re.I) or _PINCODE.search(_PHONE.sub(" ", ln)))
                and not re.search(r"(?i)\b(timing|hours)\b", ln) and not _OFFERING.search(ln) and (found := clean(ln))):
            return found
    return None


def _items(text: str, trade: str) -> list[dict]:
    found, seen = [], set()
    # "Cement ₹380/bag, TMT Rs 62 per kg" holds two items
    marker = re.compile(r"(?i)₹|\brs\.?|\binr\b")
    text = "\n".join(re.sub(r"(?i)[,;]\s+(?=[^,;]*(?:₹|\brs\.?\s*\d|\binr\b))", "\n", ln) if len(marker.findall(ln)) > 1 else ln
                     for ln in text.splitlines())
    for rx in (_PRICE, _PRICE_AFTER):
        for m in rx.finditer(text):
            item = re.sub(r"\s{2,}", " ", m.group("item")).strip(" -:,.•*·")
            if (not item or len(item) < 2 or re.fullmatch(r"[\d\s.]+", item)
                    or re.search(r"(?i)\b(gst|gstin|phone|mobile|call|timing|timings|hours|address|whatsapp|pin|open|closed|samay)\b|समय|फ़ोन|फोन", item)):
                continue
            if rx is _PRICE_AFTER and item[-1].isdigit() and m.group("sep") in ("-", "–"):
                continue  # "9-7" is a range, not a price
            raw = m.group("price").replace(",", "").strip()
            price = parse_inr(raw) if re.search(r"(?i)[a-z]", raw) else int(float(raw)) if raw else None
            if rx is _PRICE_AFTER and not re.search(r"(?i)[a-z]", raw) and trade == "real_estate" and price and price < 1000:
                continue  # "Floors: 12" is not a price
            if not price or item.lower() in seen:
                continue
            seen.add(item.lower())
            line = text[text.rfind("\n", 0, m.start()) + 1:text.find("\n", m.end()) if text.find("\n", m.end()) >= 0 else len(text)]
            moq = _MOQ.search(line)
            found.append({"item": item[:60], "price": price, "unit": (m.group("unit") or "").lower() or None,
                          "moq": int(moq.group(1)) if moq else None})
            if len(found) >= 40:
                return found
    return found


def read_business(text: str) -> dict:
    """Everything that can be read from pasted text. Missing things are None or empty, never guessed."""
    text = (text or "")[:20000]
    lines = _lines(text)
    trade, confidence, scores = _trade(text)
    hours, closed = _hours(text)
    emails = _EMAIL.findall(text)
    upi = [u for u in _UPI.findall(text) if u not in emails]
    insta = _INSTA.search(text)
    sites = [m.group(1).lower() + (m.group(2) or "") for m in _URL.finditer(_EMAIL.sub(" ", text))
             if "instagram.com" not in m.group(1).lower() and "wa.me" not in m.group(1).lower()]
    gstin = _GSTIN.search(text.upper())
    return {
        "name": _name(lines),
        "trade": trade, "trade_confidence": confidence, "trade_scores": scores,
        "phones": _phones(text),
        "emails": emails[:3],
        "gstin": gstin.group(0) if gstin else None,
        "hours": hours, "closed_on": closed,
        "city": _city(text),
        "address": _address(lines, text, _name(lines)),
        "upi": upi[0] if upi else None,
        "website": sites[0] if sites else None,
        "instagram": insta.group(1).strip(".") if insta else None,
        "items": _items(text, trade),
        "language": "hi" if re.search(r"[\u0900-\u097F]", text) else "en",
    }


HINDI_DAYS = {"Monday": "सोमवार", "Tuesday": "मंगलवार", "Wednesday": "बुधवार", "Thursday": "गुरुवार", "Friday": "शुक्रवार",
              "Saturday": "शनिवार", "Sunday": "रविवार"}


def _sentence_list(days: list[str]) -> str:
    return days[0] if len(days) == 1 else ", ".join(days[:-1]) + " and " + days[-1]


def starter_answers(profile: dict, name: str) -> dict[str, str]:
    """Approved replies for the questions every business gets, worded in the business's voice.

    Each question is stored as `business.lookup` will look for it, so the reply costs no AI call and is always the same.
    """
    out: dict[str, str] = {}
    if profile.get("hours"):
        closed = profile.get("closed_on") or []
        hours = f"We're open {profile['hours']}" + (f", closed on {_sentence_list(closed)}" if closed else ", all days") + "."
        hi_days = [HINDI_DAYS[d] for d in closed]
        hi = (f"हम {profile['hours'].replace(' to ', ' से ')} तक खुले हैं"
              + (f", {' और '.join(hi_days)} को बंद।" if closed else ", हर दिन।"))
        for q in ("what are your timings", "what are your hours", "when are you open", "what time do you open", "timings", "shop timings",
                  "opening hours", "kab khulte ho", "dukaan kab khulti hai", "क्या समय है", "समय क्या है"):
            out[q] = f"{hours} {hi}"
    if profile.get("address") or profile.get("city"):
        where = ", ".join(x for x in (profile.get("address"), profile.get("city")) if x and (x != profile.get("city") or not profile.get("address")
                                                                                            or profile["city"].lower() not in profile["address"].lower()))
        maps = "https://maps.google.com/?q=" + quote(f"{name}, {where}")
        for q in ("where are you located", "where is your shop", "where is your office", "what is your address", "location",
                  "how do i reach you", "kahan hai", "address kya hai", "कहाँ है"):
            out[q] = f"{name} is at {where}. Map: {maps}"
    if profile.get("upi"):
        for q in ("how to pay", "how can we pay", "upi", "payment kaise karein", "do you take upi"):
            out[q] = f"You can pay {name} by UPI to {profile['upi']}. Please share the screenshot here after paying."
    if profile.get("website") or profile.get("instagram"):
        bits = []
        if profile.get("website"):
            bits.append("our website " + profile["website"])
        if profile.get("instagram"):
            bits.append("Instagram @" + profile["instagram"])
        for q in ("do you have a website", "what is your instagram", "instagram", "website"):
            out[q] = f"See more on {' and '.join(bits)}."
    return {business.normalize(q): a for q, a in out.items() if business.reusable(business.normalize(q))}


# ---------- creating the account and tracking progress ----------
def _now() -> str:
    return now_ist().isoformat(timespec="seconds")


def _row(tenant_id: str) -> Optional[dict]:
    with db.connect() as conn:
        r = conn.execute("SELECT * FROM onboarding WHERE tenant_id = ?", (tenant_id,)).fetchone()
    return dict(r) if r else None


def mark(tenant_id: str, step: str) -> dict:
    """Record a finished step once; the first time is kept. Live follows on its own once a channel and a test are done."""
    if step not in STEPS:
        raise ValueError(f"Unknown step {step}")
    opened = False
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")  # two steps finishing together must both be kept, and the office opens once
        row = conn.execute("SELECT steps, live_at, started_at FROM onboarding WHERE tenant_id = ?", (tenant_id,)).fetchone()
        if not row:
            raise KeyError(tenant_id)
        steps = json.loads(row["steps"] or "{}")
        steps.setdefault(step, _now())
        t = tenancy.get(tenant_id)
        if t and t.telegram_bot_token:  # connected earlier, when the step couldn't be ticked
            steps.setdefault("telegram", row["live_at"] or row["started_at"])
        if not row["live_at"] and "test" in steps and ("whatsapp" in steps or "telegram" in steps):
            steps.setdefault("live", _now())
            opened = True
        conn.execute("UPDATE onboarding SET steps = ?, live_at = coalesce(live_at, ?) WHERE tenant_id = ?",
                     (json.dumps(steps), steps.get("live") if opened else None, tenant_id))
    record = progress(tenant_id)
    if opened:
        _welcome(tenant_id, record["seconds"])
    return record


def _welcome(tenant_id: str, seconds: int) -> None:
    """The owner's first message from their new office, the moment it opens."""
    from src.util.notify import notify_broker
    t = tenancy.get(tenant_id)
    if t:
        mins, secs = divmod(seconds, 60)
        notify_broker(f"Your office is open! {t.assistant_name} and the team now answer {t.name}'s customers. Set up in {mins} min {secs} s.\n"
                      f"आपका ऑफ़िस खुल गया! अब {t.assistant_name} और टीम आपके ग्राहकों को जवाब देंगे।", t)


def save(tenant_id: str, **fields) -> None:
    allowed = {"kapso_customer_id", "setup_link_id", "setup_link_url", "telegram_code", "telegram_code_by", "telegram_code_until",
               "telegram_user", "language"}
    changes = {k: v for k, v in fields.items() if k in allowed}
    if changes:
        with db.connect() as conn:
            conn.execute(f"UPDATE onboarding SET {', '.join(f'{k} = ?' for k in changes)} WHERE tenant_id = ?", (*changes.values(), tenant_id))


def get(tenant_id: str) -> Optional[dict]:
    return _row(tenant_id)


def ensure(t: tenancy.Tenant) -> None:
    """A setup record for a shop opened from /launch, so it connects WhatsApp and Telegram with the same code as everyone else."""
    now = _now()
    with db.connect() as conn:
        conn.execute("INSERT OR IGNORE INTO onboarding (tenant_id, profile, steps, started_at, language) VALUES (?,?,?,?,'hi')",
                     (t.id, json.dumps({"name": t.name}, ensure_ascii=False), json.dumps({"profile": now, "team": now}), now))


def by_telegram_code(code: str) -> Optional[str]:
    if not code:
        return None
    with db.connect() as conn:
        r = conn.execute("SELECT tenant_id FROM onboarding WHERE telegram_code = ? AND telegram_code_until > ?", (code, _now())).fetchone()
    return r[0] if r else None


def forget_telegram_user(user_id: int) -> None:
    with db.connect() as conn:
        conn.execute("UPDATE onboarding SET telegram_user = NULL WHERE telegram_user = ?", (user_id,))


def by_telegram_user(user_id: int) -> Optional[str]:
    with db.connect() as conn:
        r = conn.execute("SELECT tenant_id FROM onboarding WHERE telegram_user = ? ORDER BY started_at DESC", (user_id,)).fetchone()
    return r[0] if r else None


def by_kapso_customer(customer_id: str) -> Optional[str]:
    if not customer_id:
        return None
    with db.connect() as conn:
        r = conn.execute("SELECT tenant_id FROM onboarding WHERE kapso_customer_id = ?", (customer_id,)).fetchone()
    return r[0] if r else None


def progress(tenant_id: str) -> dict:
    row = _row(tenant_id)
    if not row:
        raise KeyError(tenant_id)
    steps = json.loads(row["steps"] or "{}")
    t = tenancy.get(tenant_id)
    unstored = bool(t and t.telegram_bot_token and "telegram" not in steps)  # connected, but the step couldn't be ticked then
    if unstored:
        steps["telegram"] = row["live_at"] or row["started_at"]  # shown as done here, and stored by the next mark()
    started = datetime.fromisoformat(row["started_at"])
    end = datetime.fromisoformat(row["live_at"]) if row["live_at"] else now_ist()
    nxt = next((s for s in STEPS if s not in steps and s not in OPTIONAL and s != "live"), None)
    if nxt == "whatsapp" and "telegram" in steps:
        nxt = "test" if "test" not in steps else None
    if unstored and not row["live_at"]:
        nxt = "test"  # one more try of the assistant stores the step and opens the office
    return {"tenant": tenant_id, "steps": [{"step": s, "done_at": steps.get(s), "optional": s in OPTIONAL} for s in STEPS],
            "next": nxt, "live": bool(row["live_at"]), "started_at": row["started_at"], "live_at": row["live_at"],
            "seconds": max(0, int((end - started).total_seconds())), "language": row["language"] or "en",
            "profile": json.loads(row["profile"] or "{}"), "team": team(t.business_type if t else "real_estate"),
            "whatsapp_link": row["setup_link_url"], "whatsapp_connected": bool(t and t.whatsapp_ready()),
            "telegram_connected": bool(t and t.telegram_bot_token), "telegram_bot": t.telegram_bot_username if t else None}


def create(profile: dict, owner_whatsapp: Optional[str] = None, assistant_name: Optional[str] = None, name: Optional[str] = None,
           trade: Optional[str] = None, language: str = "en", sample_listings: bool = False) -> tuple[tenancy.Tenant, str, dict]:
    """Make the account in one go. Returns the tenant, their API key (shown once) and the progress record."""
    name = (name or profile.get("name") or "").strip()
    if not name:
        raise ValueError("A business name is needed. Type it at the top of the text, or fill in the name box.")
    trade = trade or profile.get("trade") or "real_estate"
    if trade not in tenancy.BUSINESS_TYPES:
        raise ValueError(f"trade must be one of: {', '.join(tenancy.BUSINESS_TYPES)}")
    profile = clean_profile(profile)
    owner = owner_whatsapp or (profile.get("phones") or [None])[0]
    if owner:
        from src.campaigns import normalize_phone
        digits = normalize_phone(owner)
        if not digits:
            raise ValueError("The owner's WhatsApp number doesn't look right. Use 10 digits, or + and the country code.")
        owner = "+" + digits
    started = time.monotonic()
    # A name in Hindi script has no letters for a web-safe id, so the id then comes from the trade and the phone number.
    base = None if re.search(r"[a-z0-9]", name.lower()) else f"{trade.replace('_', '-')}-{(owner or '')[-4:] or 'shop'}".strip("-")
    t, key = tenancy.create(name, tenancy._slug(base) if base else None, business_type=trade, assistant_name=(assistant_name or "Riya").strip() or "Riya", broker_whatsapp=owner,
                            ai_monthly_limit=300, notes="Set up with the quick start")
    now = _now()
    answers = starter_answers(profile, t.name)
    try:
        _seed(t, trade, profile, answers, now, language)
    except Exception:  # no half-made account: the next try gets the same id
        with db.connect() as conn:
            conn.execute("DELETE FROM answers WHERE tenant = ?", (t.id,))
            conn.execute("DELETE FROM materials WHERE tenant = ?", (t.id,))
            conn.execute("DELETE FROM tenants WHERE id = ?", (t.id,))
        raise
    if sample_listings and trade == "real_estate":
        db.load_listings(tenant_id=t.id)
    record = progress(t.id)
    record["answers_ready"] = len(answers)
    record["setup_ms"] = round((time.monotonic() - started) * 1000)
    return t, key, record


def clean_profile(profile: dict) -> dict:
    """The profile as sent back by the setup page, with anything malformed dropped rather than trusted."""
    p = dict(profile or {})
    items = []
    for it in p.get("items") or []:
        if not isinstance(it, dict) or not str(it.get("item") or "").strip():
            continue
        try:
            price = int(it.get("price"))
            moq = int(it["moq"]) if it.get("moq") not in (None, "") else None
        except (TypeError, ValueError):
            continue
        if price <= 0 or (moq is not None and moq <= 0):
            continue
        items.append({"item": str(it["item"]).strip()[:60], "price": price, "unit": (str(it.get("unit") or "").strip()[:20] or None), "moq": moq})
    p["items"] = items[:40]
    for k in ("name", "hours", "address", "city", "upi", "website", "instagram", "gstin"):
        if p.get(k) is not None and not isinstance(p[k], str):
            p[k] = None
        elif p.get(k):
            p[k] = p[k].strip()[:160]
    p["closed_on"] = [d for d in p.get("closed_on") or [] if d in _DAYS.values()]
    p["phones"] = [x for x in p.get("phones") or [] if isinstance(x, str)][:5]
    return p


def _seed(t: tenancy.Tenant, trade: str, profile: dict, answers: dict, now: str, language: str) -> None:
    with db.connect() as conn:
        for q, a in answers.items():
            conn.execute("INSERT OR REPLACE INTO answers(tenant,question,answer,approved,seen,updated,kind) VALUES(?,?,?,1,1,?,'profile')",
                         (t.id, q, a, int(time.time())))
        if trade == "construction":  # published rates need a minimum order; items without one wait for the owner in /admin
            for it in profile.get("items") or []:
                if it.get("moq"):
                    conn.execute("INSERT OR REPLACE INTO materials VALUES(?,?,?,?,?)", (t.id, it["item"], it["price"], it["moq"], it.get("unit") or "unit"))
        conn.execute("INSERT INTO onboarding (tenant_id, profile, steps, started_at, language) VALUES (?,?,?,?,?)",
                     (t.id, json.dumps(profile, ensure_ascii=False), json.dumps({"profile": now, "team": now}), now,
                      "hi" if language == "hi" else "en"))


def items_csv(profile: dict, retail: bool) -> Optional[str]:
    """The priced items as the price-list CSV the catalogue expects (item, price, and moq for wholesale).

    A wholesale item without a minimum order in the text is left out rather than given a made-up one."""
    items = [it for it in profile.get("items") or [] if retail or it.get("moq")]
    if not items:
        return None
    rows = ["item,price" if retail else "item,price,moq"]
    for it in items:
        name = it["item"].replace('"', "'")
        rows.append(f'"{name}",{it["price"]}' + ("" if retail else f',{it["moq"]}'))
    return "\n".join(rows) + "\n"
