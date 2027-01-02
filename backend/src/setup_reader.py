"""Turns what an owner says about their business into a shop profile: name, trade, place, hours, prices and policies.

Plain rules, no AI key, so it works in a client's shop with a weak connection and gives the same result every time. It
only keeps what was said. Policies are kept in the owner's own words. What is missing becomes at most three questions,
the ones that trade's customers ask most.
"""
from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
from typing import Optional
from urllib.parse import urljoin, urlsplit

import httpx

from src import words as w

MOST_ITEMS = 300

# topic: (question for the owner in English, in Hindi, words that mark it)
TOPICS = {
    "hours": ("When are you open?", "दुकान कब से कब तक खुली रहती है?",
              "timing|time|open|close|closed|khula|khuli|khulta|khulti|khulte|band|kab tak|kitne baje|hours|baje|समय|कितने बजे|छुट्टी|holiday"),
    "location": ("Where are you?", "आपका पता क्या है?",
                 "address|location|kahan|kaha|where|pata|map|landmark|directions|कहाँ|कहां|पता|located"),
    "delivery": ("Do you deliver? Where, and for how much?", "क्या आप डिलीवरी करते हैं? कहाँ तक, कितने में?",
                 "delivery|deliver|home delivery|ghar tak|bhejte|bhejoge|courier|shipping|transport|parcel|dispatch|पहुंचा|पहुँचा|डिलीवरी|कूरियर|भेजते|घर तक"),
    "payment": ("How can customers pay?", "ग्राहक पैसे कैसे दे सकते हैं?",
                "payment|upi|gpay|google pay|phonepe|paytm|card|cod|cash on delivery|emi|advance|online pay|पेमेंट|भुगतान|नकद"),
    "returns": ("Can customers return or exchange?", "क्या सामान वापस या बदल सकते हैं?",
                "return|exchange|refund|replace|replacement|wapas|vapas|badal|badli|वापस|बदल"),
    "minimum": ("What is the smallest order?", "कम से कम कितना ऑर्डर लेना होगा?",
                "minimum|moq|kam se kam|minimum order|कम से कम|न्यूनतम"),
    "booking": ("How do customers book?", "ग्राहक बुकिंग कैसे करें?",
                "booking|appointment|book|slot|walk in|number lagana|बुकिंग|अपॉइंटमेंट|demo class|trial class|site visit"),
    "gst": ("Do you give a GST bill?", "क्या आप GST बिल देते हैं?", "gst|tax|bill|invoice|pakka bill|बिल|जीएसटी"),
    "warranty": ("Is there a warranty or guarantee?", "क्या कोई वारंटी या गारंटी है?", "warranty|guarantee|guaranty|वारंटी|गारंटी"),
    "parking": ("Is there parking?", "क्या पार्किंग है?", "parking|पार्किंग"),
}
TOPIC_WORDS = {k: v[2].split("|") for k, v in TOPICS.items()}

# id: (English, Hindi, words that suggest it, what its customers usually ask, most asked first)
TRADES = {
    "garments": ("Garments", "कपड़े", "kurti|kurta|saree|suit|shirt|jeans|kapda|kapde|garment|garments|textile|textiles|dupatta|lehenga|fabric|boutique|cotton|t shirt|fashion|vastralaya|कपड़ा|कपड़े",
                 "price minimum delivery returns payment hours location gst"),
    "jewellery": ("Jewellery", "ज्वेलरी", "jeweller|jewellers|jewellery|gold|silver|sona|chandi|ring|necklace|payal|chain|diamond|ज्वेलर्स|सोना|चांदी|पायल",
                  "price hours location returns payment gst delivery"),
    "grocery": ("Grocery", "किराना", "kirana|grocery|general store|atta|chawal|dal|chini|tel|ration|provision|masala|किराना|राशन",
                "price delivery hours payment minimum location"),
    "food": ("Restaurant", "रेस्टोरेंट", "restaurant|dhaba|cafe|sweets|mithai|bakery|pizza|burger|thali|paneer|biryani|samosa|cake|tiffin|dosa|momos|chai|hotel khana|रेस्टोरेंट|मिठाई|ढाबा|थाली",
             "price hours delivery location payment booking"),
    "salon": ("Salon", "सैलून", "salon|saloon|parlour|parlor|haircut|facial|beauty|spa|makeup|mehndi|waxing|threading|सैलून|पार्लर",
              "price booking hours location payment"),
    "clinic": ("Clinic", "क्लिनिक", "clinic|doctor|dr|dental|dentist|hospital|physiotherapy|pathology|lab|consultation|patient|क्लिनिक|डॉक्टर",
               "booking price hours location payment"),
    "coaching": ("Coaching", "कोचिंग", "coaching|classes|tuition|institute|academy|school|batch|course|student|neet|jee|spoken english|computer class|कोचिंग|ट्यूशन",
                 "price booking hours location payment"),
    "property": ("Property", "प्रॉपर्टी", "property|properties|flat|plot|bhk|builder|realty|real estate|broker|makaan|villa|प्रॉपर्टी|फ्लैट|प्लॉट",
                 "price location booking payment"),
    "hardware": ("Building material", "बिल्डिंग मटेरियल", "hardware|cement|steel|sariya|tiles|paint|paints|plywood|sanitary|pipe|bricks|eent|ret|balu|सीमेंट|सरिया|हार्डवेयर",
                 "price delivery minimum gst payment hours location"),
    "electronics": ("Electronics", "इलेक्ट्रॉनिक्स", "mobile|electronics|laptop|computer|repair|ac|fridge|tv|led|charger|cctv|battery|inverter|मोबाइल|इलेक्ट्रॉनिक्स",
                    "price warranty payment hours location delivery"),
    "auto": ("Garage", "गैराज", "garage|car|bike|service center|tyre|motors|automobile|auto parts|servicing|puncture|गैराज|गाड़ी",
             "price hours booking location warranty payment"),
    "travel": ("Travel", "ट्रैवल", "travel|travels|tour|tours|taxi|cab|hotel|resort|homestay|package|char dham|trek|ट्रैवल|टूर|होटल",
               "price booking payment location returns"),
    "other": ("Business", "व्यापार", "", "price hours location payment delivery"),
}

CITIES = """delhi mumbai pune bengaluru bangalore hyderabad chennai kolkata ahmedabad surat jaipur lucknow kanpur nagpur indore bhopal patna vadodara
ludhiana agra nashik faridabad meerut rajkot varanasi srinagar amritsar prayagraj allahabad ranchi coimbatore jabalpur gwalior vijayawada jodhpur madurai
raipur kota chandigarh guwahati dehradun haridwar rishikesh roorkee noida ghaziabad gurgaon gurugram thane tiruppur erode bareilly moradabad aligarh
saharanpur haldwani rudrapur mussoorie udaipur ajmer panipat sonipat karnal rohtak hisar mathura jhansi gorakhpur siliguri bhubaneswar cuttack visakhapatnam
mysore mysuru kochi goa jammu shimla solan jalandhar patiala bathinda tehri pauri kotdwar srinagar-garhwal almora nainital
दिल्ली मुंबई पुणे बेंगलुरु हैदराबाद चेन्नई कोलकाता अहमदाबाद सूरत जयपुर लखनऊ कानपुर नागपुर इंदौर भोपाल पटना आगरा मेरठ वाराणसी देहरादून हरिद्वार ऋषिकेश रुड़की नोएडा
गाजियाबाद गुड़गांव लुधियाना अमृतसर चंडीगढ़ हल्द्वानी मथुरा बरेली सहारनपुर""".split()
_CITY = {w.clean(c) for c in CITIES}

UNITS = {"kilo": "kg", "kg": "kg", "किलो": "kg", "gram": "g", "ग्राम": "g", "litre": "litre", "liter": "litre", "लीटर": "litre", "piece": "piece", "pc": "piece", "pcs": "piece",
         "pieces": "piece", "पीस": "piece", "nag": "piece", "dozen": "dozen", "darjan": "dozen", "दर्जन": "dozen", "metre": "metre", "meter": "metre", "मीटर": "metre", "packet": "packet",
         "पैकेट": "packet", "plate": "plate", "प्लेट": "plate", "box": "box", "bag": "bag", "bori": "bag", "बोरी": "bag", "month": "month", "mahina": "month", "mahine": "month", "महीना": "month",
         "महीने": "month", "day": "day", "din": "day", "night": "night", "raat": "night", "person": "person", "visit": "visit", "ton": "ton", "set": "set", "jodi": "pair", "pair": "pair",
         "sqft": "sq ft", "km": "km", "hour": "hour", "ghanta": "hour"}
_UNIT = "|".join(sorted(map(re.escape, {w.clean(u) for u in UNITS}), key=len, reverse=True))
_MONEY = r"(?:₹|rs\.?|inr|rupees?|rupaye|rupay|rupaiye|rupya|rupaya|/-|रुपये|रुपए|रुपया|रुपयों|रु\.?)"
_FILL = {w.sound(x) for x in """hai hain he h ka ki ke ko rate rates price prices daam dam kimat keemat bhav mrp cost costs and aur or the is are at for per hamare hamari humare yahan yaha
 paas milta milti milte mil jata jati jayega mein me se starting start from sirf only a an of hum bechte bechta bechti karte karta sell sells we our i have hain bhi also wala wali wale to just
 hota hoti charge charges fees fee ek rupaye rupees rs inr yeh ye woh vo uska iska jo ham log han ji main mera meri mere
 है हैं का की के को रेट दाम कीमत और हमारे यहां यहाँ पास मिलता मिलती मिलते में से सिर्फ हम बेचते बेचता करते भी वाला वाली एक ये यह वो चार्ज फीस मेरी मेरा तो""".split()} | {w.sound(u) for u in UNITS}
_LISTED = re.compile(rf"^(.{{2,60}}?)\s*(?:\.{{2,}}|[-–—:=\t|]|,(?=\s*₹)|(?=₹))+\s*(?:{_MONEY}\s*)?(\d+(?:\.\d{{1,2}})?)\s*(?:{_MONEY})?\s*(?:(?:per|/)?\s*({_UNIT}))?\s*$", re.I)
_TIMEY = re.compile(r"^\s*(?:baje|bje|am|pm|a\.m|p\.m|बजे|o'?clock|se\s+\d|to\s+\d|से\s+\d|-\s*\d{1,2}\s*(?:am|pm|baje|बजे)|:\d\d)", re.I)
_NOT_PRICE = re.compile(r"^\s*(?:%|percent|saal|years?|yrs?|sal|साल|din|days?|दिन|km|kms|लोग|log|people|staff|branches|customers?|students?|upar|above|ऊपर|se upar|se zyada|से ऊपर|bhk|inch|number)\b", re.I)
_PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?|0)?([6-9]\d{4}[\s-]?\d{5})(?!\d)")
_TIME = re.compile(r"(?<!\d)(\d{1,2})(?::(\d\d))?\s*(am|pm|baje|बजे)?\s*(?:se|to|till|until|-|–|से)\s*(?:lekar\s*)?(subah|dopahar|shaam|sham|raat|सुबह|दोपहर|शाम|रात)?\s*(\d{1,2})(?::(\d\d))?\s*(am|pm|baje|बजे)?", re.I)
_DAYS = (("Sunday", "sunday itvaar itwar ravivar रविवार इतवार संडे"), ("Monday", "monday somvar somwar सोमवार"), ("Tuesday", "tuesday mangalvar mangalwar मंगलवार"),
         ("Wednesday", "wednesday budhvar budhwar बुधवार"), ("Thursday", "thursday guruvar guruwar veervar गुरुवार"), ("Friday", "friday shukravar shukrawar शुक्रवार"),
         ("Saturday", "saturday shanivar shaniwar शनिवार"))
_NAME = tuple(re.compile(p, re.I) for p in (
    r"(?:shop|store|business|company|firm|clinic|restaurant|salon|dukaan|dukan|institute|school|hotel|showroom|office|दुकान|कंपनी|क्लिनिक|फर्म|शोरूम)\s*(?:ka|ki|का|की)?\s*(?:naam|name|नाम)\s*(?:is|hai|है)?\s*[:\-]?\s*(.{2,60}?)(?=\s+(?:hai|है|and|aur|और|mein|in|at|में)\b|\s+(?:hai|है)|[,.।\n]|$)",
    r"(?:called|known as|naam hai|नाम है|this is|welcome to)\s+(.{2,60}?)(?=\s+(?:and|aur|in|at|from|mein|hai|we)\b|\s+(?:में|है|और)|[,.।\n]|$)",
    r"(?:meri|hamari|humari|मेरी|हमारी|my|our)\s+(?:dukaan|dukan|shop|store|दुकान|company|firm|clinic|business)\s+(?:hai\s+|है\s+|is\s+)?(.{2,50}?)(?=\s+(?:mein|me|in|at|hai|se|naam)\b|\s+(?:में|है|नाम)|[,.।\n]|$)",
    r"^(?:hum|ham|main|hello|namaste|i am from|we are|हम|नमस्ते)[, ]+(.{2,50}?)\s+(?:se|hain|से|हैं|,|\.)",
    r"([^\d\W][\w&'. ]{1,40}?)\s+(?:naam|नाम)\s+(?:hai|है)"))
_FIRM = re.compile(r"\b((?:[A-Z][\w&']*\s+){1,4}(?:Store|Stores|Traders|Textiles|Jewellers|Clinic|Classes|Academy|Salon|Sweets|Restaurant|Enterprises?|Properties|Realty|"
                   r"Garments|Fashion|Mart|Kirana|Hardware|Electronics|Motors|Travels|Hotel|Cafe|Boutique|Industries|Studio|Foods?|Bakery|Collection|Institute|Steels?|Paints))\b")


def _sentences(text: str) -> list[str]:
    return [" ".join(s.split()) for s in re.split(r"[।\n;!]+|(?<!\brs)(?<!\d)\.(?=\s|$)|(?<=\d)\.(?=\s|$)", text, flags=re.I) if s.strip()]


def _clock(hour: str, minute: Optional[str], mark: Optional[str], part: Optional[str], closing: bool) -> str:
    h, mark = int(hour), (mark or "").casefold()
    if mark not in ("am", "pm"):
        part = w.sound(part or "")
        pm = part in {w.sound(x) for x in ("dopahar", "shaam", "sham", "raat", "दोपहर", "शाम", "रात")} or (closing and not part and h < 12)
        mark = "pm" if pm or h == 12 else "am"
    return f"{h % 12 or 12}{':' + minute if minute and minute != '00' else ''} {mark}"


def _hours(text: str) -> tuple[str, str]:
    """('9 am to 9 pm', 'Sunday')."""
    when = ""
    for m in _TIME.finditer(text):
        h1, h2 = int(m[1]), int(m[5])
        before = re.search(r"(subah|dopahar|shaam|sham|raat|सुबह|दोपहर|शाम)\W*$", text[:m.start()], re.I)
        if (m[3] or m[7] or before or m[4]) and 1 <= h1 <= 12 and 1 <= h2 <= 12:
            when = f"{_clock(m[1], m[2], m[3], before and before[1], False)} to {_clock(m[5], m[6], m[7], m[4], True)}"
            break
    if not when and re.search(r"\b24\s*(?:x|/|\*)?\s*7\b|24 (?:hours|ghante|घंटे)", text, re.I):
        when = "24 hours"
    closed = ""
    for s in _sentences(text):
        for part in re.split(r",|\baur\b|और|\band\b", s):
            if w.has(w.sounds(part), "closed", "band", "chutti", "holiday", "off", "बंद", "छुट्टी"):
                closed = closed or next((day for day, names in _DAYS if w.has(w.sounds(part), *names.split())), "")
    return when, closed


def _items(text: str) -> list[dict]:
    """Every "name ... price", with or without punctuation between them, as in dictated speech."""
    text = _PHONE.sub(" . ", text)
    listed = []
    for line in text.split("\n"):
        m = _LISTED.match(line.strip())
        if m and not w.has(w.sounds(m[1]), "timing", "phone", "call", "contact", "gst", "delivery", "minimum", "address") and len(re.findall(r"[^\W\d_]", m[1])) >= 2:
            unit = UNITS.get(w.clean(m[3] or "").casefold(), "")
            listed.append({"name": m[1].strip(" *•")[:60], "price": float(m[2]) if "." in m[2] else int(m[2]), "unit": unit})
            text = text.replace(line, " ", 1)
    number = re.compile(rf"(?P<cur>{_MONEY}\s*)?(?<![\w.])(?P<n>\d+(?:\.\d{{1,2}})?)(?P<cur2>\s*{_MONEY})?"
                        rf"(?:\s*(?:per|/|ka|ki|ke|ek|का|की|प्रति|a|each)?\s*(?P<unit>{_UNIT})(?![\w\u0900-\u097f])(?!\s*(?:{_MONEY}|\d)))?", re.I)
    out: dict[str, dict] = {" ".join(w.sounds(i["name"])): i for i in listed[:MOST_ITEMS]}
    start = 0
    for m in number.finditer(text):
        before, after = text[start:m.start()], text[m.end("n"):]
        sure = bool(m["cur"] or m["cur2"])
        line = before.rsplit("\n", 1)[-1]
        line = re.split(r"[,;।:|]\s*(?=\S)|\.\s+", line)[-1] if re.search(r"[,;।|]|\.\s", line) and re.split(r"[,;।:|]|\.\s+", line)[-1].strip(" -–:=") else line
        start = m.end()
        if _TIMEY.match(after) or _NOT_PRICE.match(after) or re.search(r"(?:subah|raat|shaam|सुबह|रात|शाम|से|minimum|kam se kam|upto|below|under|above|since|sector|block|plot|no\.?|number|gali|road|pin)\s*$", line.strip(), re.I) and not sure:
            continue
        price = float(m["n"])
        if not 1 <= price <= 1_000_000_000 or (not sure and price < 5):
            continue
        parts = [p for p in re.findall(r"[^\s,;:=|()\[\]\"“”]+", line) if re.search(r"\w", p)]
        while parts and w.sound(parts[-1]) in _FILL:
            unit_before = parts.pop()
            if not m["unit"] and w.clean(unit_before).casefold() in UNITS:
                out_unit = UNITS[w.clean(unit_before).casefold()]
                m_unit = out_unit
                break
        else:
            m_unit = UNITS[w.clean(m["unit"]).casefold()] if m["unit"] else ""
        name: list[str] = []
        while parts and len(name) < 5 and w.sound(parts[-1].strip(".-–")) not in _FILL:
            name.insert(0, parts.pop().strip(".-–*•"))
        title = " ".join(x for x in name if x)
        heard = w.sounds(title)
        if not title or not len(re.findall(r"[^\W\d_]", title)) >= 2 or len(title) > 60:
            continue
        policy = any(w.has(heard, *TOPIC_WORDS[t]) for t in ("delivery", "payment", "returns", "minimum", "hours", "location", "gst", "warranty"))
        if policy or w.has(heard, "upar", "above", "kam se", "kam", "कम", "free", "discount", "off", "order", "ऊपर", "saal", "phone", "call", "contact"):
            continue
        key = " ".join(heard)
        out[key] = {"name": title[:1].upper() + title[1:], "price": int(price) if price == int(price) else price, "unit": m_unit}
        if len(out) >= MOST_ITEMS:
            break
    return list(out.values())


def _name(text: str) -> str:
    for pattern in _NAME:
        for m in pattern.finditer(text):
            got = re.sub(r"^(?:ka |ki |hai |is |the name |naam |नाम )+", "", m[1].strip(" -:\"'“”"), flags=re.I).strip()
            heard = w.sounds(got)
            if got and len(heard) <= 6 and not re.fullmatch(r"[\d\W]+", got) and not all(s in _FILL for s in heard) and not _CITY & set(w.tokens(got)[:1]):
                return got[:60]
    m = _FIRM.search(text)
    return m[1].strip()[:60] if m else ""


def _place(text: str) -> tuple[str, str]:
    """(the place as they said it, the city)."""
    for s in _sentences(text):
        found = [t for t in re.findall(r"[\w\u0900-\u097f-]+", s) if w.clean(t).casefold() in _CITY]
        if not found:
            continue
        city, at = found[-1], s.rfind(found[-1])
        m = re.search(r"(?:address|pata|पता|located (?:in|at)|\bin|\bat|near|hai|है|:)\s+((?:(?!\b(?:in|at|hai)\b).){2,80})$", s[:at].rstrip(" ,-"), re.I)
        area = (m[1] if m else "").strip(" ,:-") if m and len(w.tokens(m[1])) <= 9 else ""
        if not area:
            bits = re.findall(r"[^\s,]+", s[:at])
            area = " ".join(bits[-2:]) if len(bits) >= 2 and not ({w.sound(b) for b in bits[-2:]} & _FILL) and "," in s[:at] else ""
        if not area:  # "in Indore, near Palasia square" or "Indore mein Palasia chauraha ke paas"
            m = re.match(r"[\s,]*((?:near|opposite|opp|behind|beside|next to)\b[^,.]{2,60})", s[at + len(city):], re.I) \
                or re.match(r"[\s,]*(?:(?:mein|me|में)\s)?\s*([^,.\d]{2,60}?\s(?:ke paas|ke pass|ke saamne|ke samne|ke peeche|के पास|के सामने|के पीछे))", s[at + len(city):], re.I)
            area = m[1].strip() if m else ""
        return (f"{area}, {city}" if area else city), city
    return "", ""


def _facts(text: str) -> dict[str, str]:
    """What they said about each topic, in their words."""
    out: dict[str, str] = {}
    for s in _sentences(text):
        for part in ([s] if len(s) < 90 else [p for p in re.split(r",|\s(?:aur|and|और)\s", s) if p.strip()]):
            heard = w.sounds(part)
            for topic in ("delivery", "payment", "returns", "minimum", "booking", "gst", "warranty", "parking"):
                if topic not in out and len(heard) >= 2 and w.has(heard, *TOPIC_WORDS[topic]):
                    out[topic] = _around(part, topic) if len(heard) > 14 else part.strip(" ,.-")[:300]
    return out


def _around(part: str, topic: str) -> str:
    """The few words near the topic, when people speak without pausing."""
    said = part.split()
    at = next((i for i, x in enumerate(said) if w.has(w.sounds(x), *TOPIC_WORDS[topic])), 0)
    return " ".join(said[max(0, at - 3):at + 6]).strip(" ,.-")


def trade_of(text: str) -> str:
    heard = w.sounds(text)
    scores = {k: sum(w.has(heard, x) for x in v[2].split("|")) for k, v in TRADES.items() if v[2]}
    best = max(scores, key=scores.get)
    return best if scores[best] else "other"


def gaps(profile: dict, most: int = 3) -> list[dict]:
    """The questions worth asking now: what this trade's customers ask most and the shop can't answer yet."""
    asks = TRADES.get(profile.get("trade"), TRADES["other"])[3].split()
    out = []
    if not profile.get("name"):
        out.append({"topic": "name", "en": "What is your business called?", "hi": "आपके बिज़नेस का नाम क्या है?"})
    for topic in asks:
        if topic == "price":
            if not profile.get("items"):
                out.append({"topic": "price", "en": "What do you sell, and at what price?", "hi": "आप क्या बेचते हैं, और किस दाम पर?"})
        elif topic not in profile.get("facts", {}):
            out.append({"topic": topic, "en": TOPICS[topic][0], "hi": TOPICS[topic][1]})
    return out[:most]


def ready(profile: dict) -> dict:
    """How many of the usual questions in this trade the assistant can answer now."""
    asks = TRADES.get(profile.get("trade"), TRADES["other"])[3].split()
    have = sum(bool(profile.get("items")) if t == "price" else t in profile.get("facts", {}) for t in asks)
    return {"answers": have, "of": len(asks)}


def read(text: str, answers: Optional[dict] = None) -> dict:
    """`answers` holds replies to the gap questions, by topic."""
    text = w.digits(text)[:20_000]
    facts = _facts(text)
    when, closed = _hours(text)
    place, city = _place(text)
    items, name = _items(text), _name(text)
    phone = _PHONE.search(text)
    for topic, said in (answers or {}).items():
        said = w.digits(str(said)).strip()[:600]
        if not said:
            continue
        if topic == "name":
            name = said[:60]
        elif topic == "price":
            items = list({tuple(w.sounds(i["name"])): i for i in [*items, *_items(said)]}.values())
        elif topic == "hours":
            when2, closed2 = _hours(said)
            when, closed = when2 or when, closed2 or closed
            facts["hours"] = said if not when2 else ""
        elif topic == "location":
            place, city = said[:200], _place(said)[1] or city
        elif topic in TOPICS:
            facts[topic] = said[:300]
    if when:
        facts["hours"] = when + (f", closed on {closed}" if closed else "")
    elif closed and not facts.get("hours"):
        facts["hours"] = f"Closed on {closed}"
    if place:
        facts["location"] = place
    facts = {k: v for k, v in facts.items() if v}
    trade = trade_of(" ".join([text, *(i["name"] for i in items)]))
    profile = {"name": name, "trade": trade, "city": city, "phone": "91" + re.sub(r"\D", "", phone[1]) if phone else "", "items": items, "facts": facts}
    return {**profile, "gaps": gaps(profile), "ready": ready(profile), "trade_name": {"en": TRADES[trade][0], "hi": TRADES[trade][1]}}


# ---------- a website ----------
def _public(host: str) -> bool:
    """Only addresses on the open internet, so a link can't reach this server's own network."""
    try:
        found = socket.getaddrinfo(host, None)
    except OSError:
        return False
    return bool(found) and all(ipaddress.ip_address(a[4][0].split("%")[0]).is_global for a in found)


def website(url: str) -> str:
    """The page as text the reader understands. Prices marked up for search engines come first."""
    url = url if re.match(r"https?://", url, re.I) else "https://" + url
    with httpx.Client(timeout=10, follow_redirects=False, headers={"User-Agent": "Mozilla/5.0 (compatible; ShopSetup/1.0)"}) as client:
        for _ in range(4):
            parts = urlsplit(url)
            if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or not _public(parts.hostname):
                raise ValueError("That link can't be opened. Use the business's public website.")
            with client.stream("GET", url) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers.get("location", ""))
                    continue
                if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
                    raise ValueError(f"The website didn't give a page (status {r.status_code}). Paste the details instead.")
                body = bytearray()
                for chunk in r.iter_bytes():
                    body.extend(chunk)
                    if len(body) > 3_000_000:
                        break
            return page_text(body.decode(r.encoding or "utf-8", "replace"))
    raise ValueError("That link keeps redirecting. Paste the details instead.")


def page_text(page: str) -> str:
    lines: list[str] = []

    def walk(x) -> None:
        if isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            kind = str(x.get("@type", ""))
            if x.get("name") and re.search(r"Business|Store|Organization|Restaurant|Clinic|Hotel|Dentist|Salon|School", kind):
                lines.insert(0, f"Shop name is {x['name']}.")
                a = x.get("address")
                if isinstance(a, dict):
                    lines.append("Address: " + ", ".join(str(a[k]) for k in ("streetAddress", "addressLocality") if a.get(k)) + ".")
            offer = x.get("offers")
            offer = offer[0] if isinstance(offer, list) and offer else offer
            if x.get("name") and isinstance(offer, dict) and (offer.get("price") or offer.get("lowPrice")):
                lines.append(f"{x['name']}, ₹{offer.get('price') or offer.get('lowPrice')}")
            for v in x.values():
                if isinstance(v, (dict, list)):
                    walk(v)
    for block in re.findall(r"(?is)<script[^>]+ld\+json[^>]*>(.*?)</script>", page):
        try:
            walk(json.loads(block))
        except ValueError:
            continue
    title = re.search(r"(?is)<meta[^>]+og:site_name[^>]+content=[\"']([^\"']+)", page) or re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    if title and not any(x.startswith("Shop name") for x in lines):
        lines.insert(0, f"Shop name is {re.split(r'[|–—:-]', html.unescape(title[1]).strip())[0].strip()}.")
    body = re.sub(r"(?is)<(script|style|noscript|svg|head)[^>]*>.*?</\1>", " ", page)
    body = re.sub(r"(?i)</(p|div|li|h\d|tr|section|a|span|td)>|<br[^>]*>", "\n", body)
    body = html.unescape(re.sub(r"<[^>]+>", " ", body))
    lines += [x for x in (" ".join(l.split()) for l in body.split("\n")) if 2 < len(x) < 200]
    return "\n".join(dict.fromkeys(lines))[:20_000]
