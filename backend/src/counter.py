"""Answers a shop's customers from what the owner has said, in Hindi, Hinglish or English. No AI key, no cost per reply.

It never guesses. A price, a policy or an opening time is given only if the owner gave it. Discounts, stock, orders and
anything unknown go to the owner, and one answer from the owner teaches it for the next customer.

`think` is the whole conversation logic and touches nothing, so the same code answers real customers and practice runs.
"""
from __future__ import annotations

import json
import math
import re
import secrets
import threading
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Optional

from src import setup_reader as reader
from src import triage
from src import words as w
from src.tenancy import Tenant
from src.util import db
from src.util.india import indian_grouping, now_ist

KEEP_DAYS = 60
BY_BOOKING = {"salon", "clinic", "coaching", "travel", "auto", "property"}
STAFF = {"reception": ("Riya", "रिया"), "sales": ("Arjun", "अर्जुन"), "accounts": ("Munim ji", "मुनीम जी"), "follow": ("Meera", "मीरा"), "calls": ("Kabir", "कबीर")}

# ---------- words customers use ----------
_L = lambda s: s.split("|")  # noqa: E731
PRICE = _L("price|rate|kitna|kitne|kitni|daam|bhav|kimat|keemat|cost|how much|charge|charges|fees|fee|mrp|कितना|कितने|कितनी|दाम|रेट|कीमत|भाव|फीस")
WANT = _L("chahiye|chaiye|chahie|want|need|lena hai|leni hai|lene hain|le lunga|le lungi|buy|kharidna|khareedna|karwana|karvana|karana hai|चाहिए|लेना है|लेनी है|करवाना|खरीदना")
ORDER = _L("order|bhej do|bhejo|bhej dijiye|bhijwa do|pack kar|pack karo|confirm|book|booking|appointment|slot|rakh do|likh lo|send me|deliver me|ऑर्डर|भेज दो|भेज दीजिए|भेजो|बुक|बुकिंग|पैक")
DISCOUNT = _L("discount|kam karo|kam kar|kam kijiye|kam hoga|kam ho|kam karenge|kam lagao|last price|final price|best price|last rate|final rate|best rate|offer|offers|concession|thoda kam|kuch kam|"
              "negotiable|bargain|sasta karo|sasta kar|कम करो|कम कर|कम होगा|थोड़ा कम|कुछ कम|डिस्काउंट|छूट|ऑफर")
STOCK = _L("stock|available|availability|in stock|ready stock|abhi milega|aaj milega|उपलब्ध|स्टॉक")
LIST = _L("price list|rate list|menu|catalogue|catalog|kya kya|kya milta|kya milega|what do you sell|what do you have|what all|all items|services|products|list|लिस्ट|मेन्यू|क्या क्या|क्या मिलता")
CHEAP = _L("sasta|sabse sasta|sasti|cheapest|lowest|सस्ता|सस्ती")
DETAIL = _L("color|colour|colors|colours|rang|size|sizes|photo|photos|pic|pics|picture|image|video|sample|design|designs|pattern|quality|original|brand|expiry|fresh|taza|material|weight|रंग|साइज|फोटो|क्वालिटी")
YES = _L("haan|han|haa|yes|yeah|ok|okay|confirm|kar do|bhej do|theek hai|thik hai|done|pakka|sure|ji haan|हाँ|हां|ठीक है|कर दो|भेज दो|पक्का|जी")
NO = _L("nahi|nahin|no|rehne do|cancel|mat bhejo|baad mein|later|नहीं|रहने दो|बाद में")
HELLO = _L("hi|hello|hey|namaste|namaskar|ram ram|good morning|good evening|good afternoon|salaam|sat sri akal|नमस्ते|नमस्कार|हेलो|राम राम")
THANKS = _L("thanks|thank you|dhanyavad|dhanyawad|shukriya|bye|great|nice|acha|accha|achha|धन्यवाद|शुक्रिया|अच्छा")
OPEN_NOW = _L("khula hai|khuli hai|khule ho|open now|abhi open|abhi khul|aaj khul|aaj open|open today|are you open|खुला है|खुली है|खुले हो")
HOW_LONG = _L("kitne din|kitna time|how many days|how long|kab tak|kab milega|when will|कितने दिन|कब तक|कब मिलेगा")
UNDER = re.compile(r"(?:under|below|within|less than|upto|up to)\s*(?:₹|rs\.?)?\s*(\d+)|(\d+)\s*(?:₹|rs\.?|rupaye|rupees|रुपये)?\s*(?:ke andar|ke under|tak ka|tak ki|tak me|se kam|से कम|के अंदर|तक का|तक की|तक में)", re.I)
# Everyday words that sound like goods ("tell" and "tel") or say nothing about what is wanted.
_SKIP = set("""tell me the is a an of for to do you your i am we us it its in on at by if so my can could would will shall any some please plz pls give send get have has had
 hai h ho hain ka ki ke ko kya ji bhai bhaiya sir madam mam didi uncle aunty aap ap aapke aapka aapki mujhe mujhko mere mera meri liye hum main mai mein me aur or and with from there
 kar karo karna karni do de dijiye dena batao bataiye bata btao batana wala wali wale yeh ye woh vo koi kuch bhi sab abhi aaj kal to toh na nahi se par pe this that these those how what
 which when where who why does did are was were be been per each only just also here milega milta milti milte mil hoga hogi hota hoti jaldi
 है हैं हो का की के को क्या जी भाई सर मैडम आप आपके आपका आपकी मुझे मेरे मेरा मेरी लिए हम मैं में और या के साथ से कर करो करना दो दे दीजिए बताओ बताइए बताना वाला वाली यह ये वो कोई कुछ भी सब अभी आज कल तो न पर मिलेगा मिलता होगा""".split())
_KNOWN = {w.sound(x) for group in (PRICE, WANT, ORDER, STOCK, LIST, CHEAP, YES, HELLO, THANKS) for p in group for x in p.split()} | {w.sound(x) for x in _SKIP} | reader._FILL
_HINGLISH = set("""hai hain nahi mera meri mujhe karo kya aap kab kitna kitne kitni chahiye wala wali batao bataiye kahan bhai bhaiya ji haan hoga milega bhej karna lena dukaan ke ka ki ko se aur
 namaste kaise rate daam kam theek abhi aaj kal ghar dijiye lunga lungi""".split())

# ---------- what it says ----------
_SAY = {
    "en": {"hello": "Hello! {me} here from {firm}. Ask me about {things}, timings or delivery.", "hello0": "Hello! {me} here from {firm}. How can I help?",
           "thanks": "You're welcome! Write any time.", "price": "{name} is {price}.", "out": "{name} ({price}) is finished right now.", "many": "We have:", "total": "{qty} {name} at {price} comes to {total}.",
           "sum": "Total {total}.", "confirm": "Reply \"yes\" to place the order.", "howmany": "How many do you need?", "ask": "I've asked the team at {firm}. Their answer will come right here.",
           "ask_detail": "I've asked the team at {firm} about the rest. Their answer will come right here.", "stock": "I've asked {firm} to check stock. Their answer will come right here.",
           "discount": "I can't change prices myself, so I've asked the owner. The answer will come right here.", "order": "I've passed your order to {firm}: {what}. They'll confirm it here.",
           "booking": "I've passed your request to {firm}: {what}. They'll confirm it here.", "phone": "Please send your phone number so they can reach you.", "got_phone": "Thank you, I've noted your number.",
           "dropped": "No problem. Write any time.", "none_under": "Nothing on our list is within {price}. The lowest is {name} at {low}.", "minimum": "Please note: {fact}.",
           "unit": "I've asked {firm} to confirm the price for {qty}.", "open": "Yes, we're open now, until {until}.", "shut": "We're closed right now.", "more": "and {n} more",
           "yes_order": "Good news! {firm} has confirmed: {what}.", "no_order": "Sorry, {firm} can't do this one: {what}.", "from_owner": "{firm} says: {text}", "holiday": "We're closed on {day}."},
    "hinglish": {"hello": "Namaste! {firm} se {me}. {things}, timing ya delivery, kuch bhi poochiye.", "hello0": "Namaste! {firm} se {me}. Bataiye, kya madad karun?",
                 "thanks": "Dhanyavaad! Kabhi bhi likhiye.", "price": "{name} {price} hai.", "out": "{name} ({price}) abhi khatam hai.", "many": "Hamare paas hai:", "total": "{qty} {name}, {price} ke hisaab se {total}.",
                 "sum": "Kul {total}.", "confirm": "Order pakka karna ho to \"haan\" likhiye.", "howmany": "Kitna chahiye?", "ask": "Yeh maine {firm} se poocha hai. Jawab yahin aayega.",
                 "ask_detail": "Baaki baat maine {firm} se poochi hai. Jawab yahin aayega.", "stock": "Stock maine {firm} se poocha hai. Jawab yahin aayega.",
                 "discount": "Daam kam karna malik ke haath mein hai, maine unse poocha hai. Jawab yahin aayega.", "order": "Aapka order {firm} tak pahunch gaya: {what}. Pakka hote hi yahin bataya jayega.",
                 "booking": "Aapki request {firm} tak pahunch gayi: {what}. Pakka hote hi yahin bataya jayega.", "phone": "Apna phone number bhej dijiye, taaki dukaan aapse baat kar sake.",
                 "got_phone": "Dhanyavaad, number note ho gaya.", "dropped": "Koi baat nahi. Kabhi bhi likhiye.", "none_under": "{price} ke andar kuch nahi hai. Sabse kam {name}, {low}.", "minimum": "Dhyan dein: {fact}.",
                 "unit": "{qty} ka daam maine {firm} se poocha hai.", "open": "Haan, abhi khula hai, {until} tak.", "shut": "Abhi band hai.", "more": "aur {n} cheezein",
                 "yes_order": "Khushkhabri! {firm} ne pakka kar diya: {what}.", "no_order": "Maaf kijiye, {firm} se yeh nahi ho payega: {what}.", "from_owner": "{firm} ka jawab: {text}", "holiday": "{day} ko band hai."},
    "hi": {"hello": "नमस्ते! {firm} से {me}। {things}, समय या डिलीवरी, कुछ भी पूछिए।", "hello0": "नमस्ते! {firm} से {me}। बताइए, क्या मदद करूं?",
           "thanks": "धन्यवाद! कभी भी लिखिए।", "price": "{name} {price} है।", "out": "{name} ({price}) अभी खत्म है।", "many": "हमारे पास है:", "total": "{qty} {name}, {price} के हिसाब से {total}।",
           "sum": "कुल {total}।", "confirm": "ऑर्डर पक्का करना हो तो \"हां\" लिखिए।", "howmany": "कितना चाहिए?", "ask": "यह मैंने {firm} से पूछा है। जवाब यहीं आएगा।",
           "ask_detail": "बाकी बात मैंने {firm} से पूछी है। जवाब यहीं आएगा।", "stock": "स्टॉक मैंने {firm} से पूछा है। जवाब यहीं आएगा।",
           "discount": "दाम कम करना मालिक के हाथ में है, मैंने उनसे पूछा है। जवाब यहीं आएगा।", "order": "आपका ऑर्डर {firm} तक पहुंच गया: {what}। पक्का होते ही यहीं बताया जाएगा।",
           "booking": "आपकी रिक्वेस्ट {firm} तक पहुंच गई: {what}। पक्का होते ही यहीं बताया जाएगा।", "phone": "अपना फोन नंबर भेज दीजिए, ताकि दुकान आपसे बात कर सके।",
           "got_phone": "धन्यवाद, नंबर नोट हो गया।", "dropped": "कोई बात नहीं। कभी भी लिखिए।", "none_under": "{price} के अंदर कुछ नहीं है। सबसे कम {name}, {low}।", "minimum": "ध्यान दें: {fact}।",
           "unit": "{qty} का दाम मैंने {firm} से पूछा है।", "open": "हां, अभी खुला है, {until} तक।", "shut": "अभी बंद है।", "more": "और {n} चीज़ें",
           "yes_order": "खुशखबरी! {firm} ने पक्का कर दिया: {what}।", "no_order": "माफ कीजिए, {firm} से यह नहीं हो पाएगा: {what}।", "from_owner": "{firm} का जवाब: {text}", "holiday": "{day} को बंद है।"},
}
_TOPIC_SAY = {"hours": ("Open", "Timing", "समय"), "location": ("Address", "Pata", "पता"), "delivery": ("Delivery", "Delivery", "डिलीवरी"), "payment": ("Payment", "Payment", "पेमेंट"),
              "returns": ("Returns", "Wapsi", "वापसी"), "minimum": ("Minimum order", "Minimum order", "कम से कम ऑर्डर"), "booking": ("Booking", "Booking", "बुकिंग"), "gst": ("GST", "GST", "GST"),
              "warranty": ("Warranty", "Warranty", "वारंटी"), "parking": ("Parking", "Parking", "पार्किंग")}
_LANGS = ("en", "hinglish", "hi")
_DAY_HI = dict(zip("Sunday Monday Tuesday Wednesday Thursday Friday Saturday".split(), "रविवार सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार".split()))
_MONTH_HI = "जनवरी फरवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()
_UNIT_HI = {"kg": "किलो", "g": "ग्राम", "litre": "लीटर", "piece": "पीस", "dozen": "दर्जन", "metre": "मीटर", "packet": "पैकेट", "plate": "प्लेट", "box": "बॉक्स", "bag": "बोरी", "month": "महीना",
            "day": "दिन", "night": "रात", "person": "व्यक्ति", "visit": "विज़िट", "ton": "टन", "set": "सेट", "pair": "जोड़ी", "hour": "घंटा"}


def say(lang: str, key: str, **values) -> str:
    return _SAY[lang][key].format(**values)


def language(text: str, before: str = "") -> str:
    if re.search(r"[\u0900-\u097f]", text or ""):
        return "hi"
    found = w.tokens(text)
    if any(t in _HINGLISH for t in found):
        return "hinglish"
    return before if before and (len(found) < 3 or not re.search(r"\b(the|is|are|do|you|what|how|can|i|please)\b", text, re.I)) else "en"


def money(n: float) -> str:
    whole = int(n)
    return "₹" + indian_grouping(whole) + (f"{n - whole:.2f}"[1:] if n != whole else "")


def priced(item: dict, lang: str) -> str:
    unit = item.get("unit") or ""
    return money(item["price"]) + ("" if not unit else f" प्रति {_UNIT_HI.get(unit, unit)}" if lang == "hi" else f" per {unit}")


def _amount(q: float, unit: str, lang: str) -> str:
    return f"{q:g}" + (f" {_UNIT_HI.get(unit, unit) if lang == 'hi' else unit}" if unit and unit != "piece" else "")


# ---------- opening hours ----------
_HOURS = re.compile(r"^(\d{1,2})(?::(\d\d))? (am|pm) to (\d{1,2})(?::(\d\d))? (am|pm)(?:, closed on (\w+))?$")


def _clock(h: str, m: Optional[str], ap: str, lang: str) -> str:
    if lang != "hi":
        return f"{h}{':' + m if m else ''} {ap}"
    hour = int(h) % 12 + (12 if ap == "pm" else 0)
    part = "सुबह" if 4 <= hour < 12 else "दोपहर" if 12 <= hour < 16 else "शाम" if 16 <= hour < 20 else "रात"
    return f"{part} {h}{':' + m if m else ''} बजे"


def hours_text(fact: str, lang: str) -> str:
    m = _HOURS.match(fact)
    if not m or lang == "en":
        return fact
    a, b, day = _clock(m[1], m[2], m[3], lang), _clock(m[4], m[5], m[6], lang), m[7]
    if lang == "hi":
        return f"{a} से {b} तक" + (f", {_DAY_HI.get(day, day)} बंद" if day else "")
    return f"{a} se {b} tak" + (f", {day} band" if day else "")


def open_now(fact: str, now: datetime) -> Optional[tuple[bool, tuple]]:
    """(open?, closing time parts), or None when the hours aren't in a form we can check."""
    m = _HOURS.match(fact or "")
    if not m:
        return None
    start, end = (int(h) % 12 * 60 + int(mm or 0) + (720 if ap == "pm" else 0) for h, mm, ap in ((m[1], m[2], m[3]), (m[4], m[5], m[6])))
    at = now.hour * 60 + now.minute
    inside = start <= at < end if start < end else at >= start or at < end
    return inside and now.strftime("%A") != (m[7] or ""), (m[4], m[5], m[6])


# ---------- finding goods in a sentence ----------
def _split(text: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?|[^\W\d_][\w\u0900-\u097f]*|[\u0900-\u097f]+", w.clean(text).casefold())


def find(items: list[dict], tokens: list[str]) -> list[tuple[dict, set[int]]]:
    """The goods a message names, and which of its words named them. "cotton kurti" is one item; "kurti" may be several."""
    heard = [(i, w.sound(t)) for i, t in enumerate(tokens) if t not in _SKIP]
    parts = [[s for s in (w.sound(t) for t in _split(i["name"])) if s and s not in reader._FILL] or w.sounds(i["name"]) for i in items]
    count: dict[str, int] = defaultdict(int)
    for p in parts:
        for s in set(p):
            count[s] += 1
    weight = {s: math.log(1 + len(items) / n) for s, n in count.items()}
    scored = []
    for item, p in zip(items, parts):
        got, at, real = 0.0, set(), False
        for s in p:
            best, pos = max(((w.alike(h, s), i) for i, h in heard), default=(0, -1))
            if best >= 0.75:
                got, real = got + weight[s] * best, real or not s.isdigit()
                at.add(pos)
        if real:
            scored.append((got / (sum(weight[s] for s in p) or 1), got, item, at))
    scored.sort(key=lambda x: (-len(x[3]), -x[0]))
    kept: list = []
    for score, got, item, at in scored:
        better = [k for k in kept if at <= k[3] and (len(k[3]) > len(at) or k[0] > score + 0.25)]
        if not better:
            kept.append((score, got, item, at))
    return [(item, at) for _, _, item, at in kept]


_MONEY_WORD = {"rs", "rupees", "rupaye", "rupay", "inr", "रुपये", "रुपए", "baje", "बजे", "am", "pm", "percent"}


def _quantities(tokens: list[str], found: list[tuple[dict, set[int]]]) -> dict[int, tuple[float, str]]:
    """{index in `found`: (how many, unit)}"""
    named = {i: n for n, (_, at) in enumerate(found) for i in at}
    out: dict[int, tuple[float, str]] = {}
    for i, t in enumerate(tokens):
        after = tokens[i + 1] if i + 1 < len(tokens) else ""
        if t in ("do", "दो") and (w.clean(after) in reader.UNITS or i + 1 in named):
            t = "2"
        elif t in ("ek", "एक", "one") and (w.clean(after) in reader.UNITS or i + 1 in named):
            t = "1"
        elif t in ("aadha", "adha", "half", "आधा") and after:
            t = "0.5"
        elif t in ("paav", "pav", "पाव"):
            t = "0.25"
        if not re.fullmatch(r"\d+(\.\d+)?", t) or i in named or after in _MONEY_WORD or not 0 < float(t) < 1_000_000:
            continue
        unit = reader.UNITS.get(w.clean(after), "")
        ahead = next((named[j] for j in range(i + 1, min(i + 5, len(tokens))) if j in named), None)
        behind = next((named[j] for j in range(i - 1, max(i - 4, -1), -1) if j in named), None)
        target = ahead if ahead is not None and ahead not in out else behind if behind is not None and behind not in out else (0 if not named else None)
        if target is not None:
            out[target] = (float(t), unit)
    return out


def _line(item: dict, q: float, unit: str) -> Optional[float]:
    """What that many cost, or None when the units can't be compared."""
    own = item.get("unit") or ""
    if (unit or own) == own or (not own and unit == "piece"):
        return q * item["price"]
    change = {("g", "kg"): 1 / 1000, ("kg", "ton"): 1 / 1000, ("dozen", "piece"): 12}.get((unit, own))
    return q * change * item["price"] if change else None


# ---------- answers the owner has taught ----------
def _content(text: str) -> set[str]:
    return {w.sound(t) for t in _split(text) if t not in _SKIP and w.sound(t)}


def taught(profile: dict, text: str) -> Optional[dict]:
    asked = _content(text)
    best, score = None, 0.0
    for lesson in profile.get("taught", []):
        known = set(lesson["words"])
        if not known or not asked:
            continue
        common = sum(any(w.alike(a, k) >= 0.75 for a in asked) for k in known)
        s = 2 * common / (len(known) + len(asked))
        if s > score:
            best, score = lesson, s
    return best if score >= 0.66 else None


# ---------- the conversation ----------
def _day(heard: list[str], now: datetime) -> str:
    """The weekday they ask about, if it isn't today."""
    for name, words in reader._DAYS:
        if w.has(heard, *words.split()):
            return name
    return (now + timedelta(days=1)).strftime("%A") if w.has(heard, "kal", "tomorrow", "कल") else ""


_LETTER = r"[\w\u0900-\u097f]"
_WHEN = re.compile(rf"(?<!{_LETTER})(?:(?:subah|dopahar|shaam|sham|raat|सुबह|दोपहर|शाम|रात)\s+(?:ko\s+|को\s+)?)?\d{{1,2}}(?:[:.]\d\d)?\s*(?:baje|बजे|am|pm)(?!{_LETTER})"
                   rf"|(?<!{_LETTER})(?:day after tomorrow|tomorrow|today|aaj|kal|parson?|आज|कल|परसों|(?:sun|mon|tues|wednes|thurs|fri|satur)day|(?:रवि|सोम|मंगल|बुध|गुरु|शुक्र|शनि)वार)(?!{_LETTER})", re.I)


def _when(text: str) -> str:
    """"Can I book a haircut tomorrow at 5 pm?" is "tomorrow 5 pm"."""
    return " ".join(m.group() for m in _WHEN.finditer(text))


def think(profile: dict, text: str, memory: Optional[dict] = None, now: Optional[datetime] = None) -> dict:
    """One customer message in, one reply out. `ask` is set when the owner has to answer or agree."""
    memory = dict(memory or {})
    now = now or now_ist()
    firm, trade, facts, items = profile["name"], profile.get("trade", "other"), profile.get("facts", {}), profile.get("items", [])
    lang = memory["lang"] = language(text, memory.get("lang", ""))
    at = _LANGS.index(lang)
    out = {"reply": "", "kind": "answer", "ask": None, "topics": [], "missing": [], "value": 0, "lang": lang}

    def done(reply: str, kind: str = "answer", ask: Optional[dict] = None, **more) -> dict:
        if ask and ask["kind"] in ("order", "booking") and not memory.get("phone"):
            reply += " " + say(lang, "phone")
        return {**out, "reply": reply.strip(), "kind": kind, "ask": ask, "memory": memory, **more}

    if urgent := triage.route(text):
        again = memory.get("held")
        memory["held"] = True
        return done(triage.holding_reply(urgent.topic, text, firm, already_held=bool(again)), "urgent", {"kind": "urgent", "topic": urgent.topic, "why": urgent.why})

    phone = reader._PHONE.search(text)
    if phone:
        memory["phone"] = "91" + re.sub(r"\D", "", phone[1])
        text = reader._PHONE.sub(" ", text)
    plain = w.digits(text)
    tokens = _split(plain)
    heard = [w.sound(t) for t in tokens]
    has = lambda group: w.has(heard, *group)  # noqa: E731
    if phone and len(tokens) <= 5:
        return done(say(lang, "got_phone"), "contact")
    if not tokens:
        return done(say(lang, "hello0", me=profile.get("assistant", "Riya"), firm=firm), "hello")

    def order(lines: list[dict], note: str = "") -> dict:
        kind = "booking" if trade in BY_BOOKING else "order"
        value = sum(x["total"] or 0 for x in lines)
        what = ", ".join((f"{_amount(x['q'], x['unit'], lang)} " if x["q"] else "") + x["name"] for x in lines) + (f" ({money(value)})" if value else "")
        if note:
            what = f"{what}, {_when(note)}".rstrip(", ") if what else note
        memory.pop("quote", None)
        return done(say(lang, kind, firm=firm, what=what.rstrip(".।")), kind, {"kind": kind, "what": what, "lines": lines}, value=value)

    found = find(items, tokens)
    if memory.get("quote") and not found and len(tokens) <= 6:
        if has(NO):
            memory.pop("quote")
            return done(say(lang, "dropped"), "thanks")
        if has(YES):
            return order(memory["quote"])

    lesson = taught(profile, text)
    if lesson and not (found and has(PRICE)):
        return done(lesson["answer"], "taught", topics=["taught"])

    named = bool(found)
    wants, orders, asks_price = has(WANT), has(ORDER), has(PRICE)
    discount, stock = has(DISCOUNT) and not w.has(heard, "kam se kam", "कम से कम"), has(STOCK)
    topics = [t for t in reader.TOPICS if w.has(heard, *reader.TOPIC_WORDS[t])]
    if "delivery" in topics or "returns" in topics:
        topics = [t for t in topics if t not in ("hours", "location")]
    if orders and trade not in BY_BOOKING or named and "booking" in topics:
        topics = [t for t in topics if t != "booking"]
    timed = re.search(r"\b\d{1,2}(?::\d\d)?\s*(?:baje|बजे|am|pm)\b|\b(kal|aaj|parso|tomorrow|today|sunday|monday|tuesday|wednesday|thursday|friday|saturday)\b|कल|आज|परसों", plain, re.I)
    if trade in BY_BOOKING and timed and (wants or orders):
        topics = [t for t in topics if t not in ("hours", "booking")]
        lines = [{"name": i["name"], "q": 0, "unit": "", "total": i["price"]} for i, _ in found[:3]]
        return order(lines, note=triage.mask(text).strip()[:160])
    if not named and memory.get("items") and (asks_price or wants or orders or discount or stock or re.search(r"\d", plain)) and not topics and not has(LIST):
        known = {i["name"]: i for i in items}
        found = [(known[n], set()) for n in memory["items"] if n in known]

    off, holiday = profile.get("closed_on", ""), ""
    if off in (now.date().isoformat(), (now + timedelta(days=1)).date().isoformat()):
        d = datetime.fromisoformat(off)
        holiday = say(lang, "holiday", day=f"{d.day} {_MONTH_HI[d.month - 1] if lang == 'hi' else d.strftime('%b')}")
    parts: list[str] = []
    ask: Optional[dict] = None
    kind, value = "answer", 0
    limit = UNDER.search(plain)
    if limit and items and (not named or len(found) > 1):
        most = float(limit[1] or limit[2])
        pool = [i for i, _ in found] if named else items
        under = sorted((i for i in pool if i["price"] <= most and not i.get("out")), key=lambda i: -i["price"])
        low = min(pool, key=lambda i: i["price"])
        return done(_several(under, lang) if under else say(lang, "none_under", price=money(most), name=low["name"], low=priced(low, lang)), "answer", topics=["price"])
    if has(CHEAP) and not discount and items:
        pool = [i for i, _ in found] or items
        low = min((i for i in pool if not i.get("out")), key=lambda i: i["price"], default=pool[0])
        memory["items"] = [low["name"]]
        return done(say(lang, "price", name=low["name"], price=priced(low, lang)), "answer", topics=["price"])
    if items and not found and (has(LIST) or asks_price and not topics and len(_content(text) - _KNOWN) == 0):
        return done(_several(items, lang), "answer", topics=["price"])

    if found:
        memory["items"] = [i["name"] for i, _ in found[:4]]
        counts = _quantities(tokens, found)
        out["topics"].append("price")
        if counts:
            lines, unsure = [], []
            for n, (item, _) in enumerate(found):
                if n not in counts:
                    continue
                q, unit = counts[n]
                total = None if item.get("out") else _line(item, q, unit)
                lines.append({"name": item["name"], "q": q, "unit": unit or item.get("unit") or "", "total": total})
                if item.get("out"):
                    parts.append(say(lang, "out", name=item["name"], price=priced(item, lang)))
                elif total is None:
                    parts.append(say(lang, "price", name=item["name"], price=priced(item, lang)))
                    unsure.append(f"{_amount(q, unit, lang)} {item['name']}")
                else:
                    parts.append(say(lang, "total", qty=_amount(q, unit or item.get("unit") or "", lang), name=item["name"], price=priced(item, lang), total=money(total)))
            value = sum(x["total"] or 0 for x in lines)
            if len([x for x in lines if x["total"]]) > 1:
                parts.append(say(lang, "sum", total=money(value)))
            small = re.search(r"\d+", facts.get("minimum", "")) if not re.search(reader._MONEY, facts.get("minimum", ""), re.I) else None
            too_few = bool(small) and any(x["q"] < float(small[0]) for x in lines)
            if too_few:
                parts.append(say(lang, "minimum", fact=facts["minimum"]))
            if unsure:
                parts.append(say(lang, "unit", firm=firm, qty=", ".join(unsure)))
                ask = {"kind": "question", "what": text}
            elif value and not discount and not too_few:
                if orders:
                    return order(lines)
                memory["quote"] = lines
                parts.append(say(lang, "confirm"))
            kind = "quote" if value else "answer"
        elif len(found) == 1:
            item = found[0][0]
            parts.append(say(lang, "out" if item.get("out") else "price", name=item["name"], price=priced(item, lang)))
            if (wants or orders) and not item.get("out") and not discount:
                if trade in BY_BOOKING:
                    return order([{"name": item["name"], "q": 0, "unit": "", "total": item["price"]}])
                parts.append(say(lang, "howmany"))
        else:
            parts.append(_several([i for i, _ in found], lang))

    for t in topics[:3]:
        fact = facts.get(t, "")
        out["topics"].append(t)
        day = _day(heard, now)
        if t == "hours" and fact and day:  # "Sunday ko khula hai?" can only be answered if the owner told us the closed day
            closed = (_HOURS.match(fact) or {7: None})[7]
            if not closed and not holiday:
                out["missing"].append(t)
        elif t == "hours" and fact and has(OPEN_NOW) and (state := open_now(fact, now)):
            parts.append(say(lang, "open", until=_clock(*state[1], lang)) if state[0] and off != now.date().isoformat() else say(lang, "shut"))
        if t == "delivery" and fact and has(HOW_LONG) and not w.has(w.sounds(fact), "din", "day", "days", "hour", "hours", "ghante", "minute", "same day", "दिन", "घंटे"):
            out["missing"].append(t)
        if fact:
            parts.append(f"{_TOPIC_SAY[t][at]}: {hours_text(fact, lang) if t == 'hours' else fact}{'।' if lang == 'hi' else '.'}")
            if t == "hours" and holiday:
                parts.append(holiday)
        else:
            out["missing"].append(t)
    if out["missing"]:
        ask = {"kind": "question", "what": text, "topic": out["missing"][0]}
        parts.append(say(lang, "ask_detail" if parts else "ask", firm=firm))
    if discount:
        ask = {"kind": "discount", "what": text}
        parts.append(say(lang, "discount"))
    elif stock and not any(i.get("out") for i, _ in found) and not out["missing"]:
        ask = {"kind": "stock", "what": text}
        parts.append(say(lang, "stock", firm=firm))
    elif found and named and not ask and not topics:
        rest = {s for i, s in enumerate(heard) if s and not s.isdigit() and not any(i in a for _, a in found) and s not in _KNOWN and tokens[i] not in _SKIP}
        if has(DETAIL) or rest and not (asks_price or value or wants or orders):
            ask = {"kind": "question", "what": text}
            parts.append(say(lang, "ask_detail", firm=firm))
    if parts:
        return done(" ".join(parts), "ask" if ask else kind, ask, value=value)

    line = f" {' '.join(tokens)} "
    if len(tokens) <= 5 and (any(f" {h} " in line for h in HELLO) or re.search(r" (h+i+|h+e+l+o+|hlo|hey+) ", line)):
        things = ", ".join(i["name"] for i in items[:3])
        reply = say(lang, "hello" if things else "hello0", me=profile.get("assistant", "Riya"), firm=firm, things=things)
        return done(f"{reply} {holiday}", "hello")
    if (has(THANKS) or has(YES) or has(NO)) and len(tokens) <= 4:
        return done(say(lang, "thanks"), "thanks")
    if (orders or wants) and trade in BY_BOOKING and not out["missing"]:
        return order([], note=triage.mask(text).strip()[:160])
    return done(say(lang, "ask", firm=firm), "ask", {"kind": "question", "what": text})


def _several(items: list[dict], lang: str, most: int = 8) -> str:
    rows = [f"{i['name']} {priced(i, lang)}" for i in items if not i.get("out")][:most]
    left = len(items) - len(rows)
    return say(lang, "many") + " " + ", ".join(rows) + (f" {say(lang, 'more', n=left)}" if left > 0 and len(rows) == most else "") + ("।" if lang == "hi" else ".")


# ---------- keeping it ----------
locks: dict[str, threading.RLock] = defaultdict(threading.RLock)


def _now() -> str:
    return now_ist().isoformat(timespec="seconds")


def open_shop(t: Tenant, profile: dict) -> str:
    """Saves the profile and returns the code in the customers' link."""
    keep = {"name": t.name, "assistant": t.assistant_name or "Riya", "trade": profile.get("trade") or "other", "city": profile.get("city") or "", "phone": profile.get("phone") or "",
            "items": profile.get("items") or [], "facts": profile.get("facts") or {}, "taught": []}
    code = secrets.token_urlsafe(6).replace("_", "a").replace("-", "b")
    with db.connect() as conn:
        conn.execute("INSERT INTO shops (tenant_id, code, profile, channels, created_at) VALUES (?,?,?,'{}',?)", (t.id, code, json.dumps(keep, ensure_ascii=False), _now()))
    return code


def shop(tenant_id: str) -> Optional[dict]:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM shops WHERE tenant_id = ?", (tenant_id,)).fetchone()
    return {**dict(row), "profile": json.loads(row["profile"]), "channels": json.loads(row["channels"])} if row else None


def by_code(code: str) -> Optional[str]:
    with db.connect() as conn:
        row = conn.execute("SELECT tenant_id FROM shops WHERE code = ?", (code,)).fetchone()
    return row[0] if row else None


def change(tenant_id: str, edit, part: str = "profile") -> dict:
    """Runs `edit` on the saved profile (or channels) and saves the result."""
    assert part in ("profile", "channels")
    with locks[tenant_id]:
        data = shop(tenant_id)[part]
        edit(data)
        with db.connect() as conn:
            conn.execute(f"UPDATE shops SET {part} = ? WHERE tenant_id = ?", (json.dumps(data, ensure_ascii=False), tenant_id))
        return data


def connected(tenant_id: str, channel: str, label: str = "") -> None:
    """WhatsApp or the shop's Telegram bot has just been connected: the office says so, on the page and on the floor."""
    if not shop(tenant_id):
        return
    if channel == "WhatsApp":
        change(tenant_id, lambda c: c.update(wa_number=label), "channels")
    with db.connect() as conn:
        event(conn, tenant_id, "reception", "connected", f"{channel} {label}".strip())


def link_owner(tenant_id: str, telegram_user: int) -> None:
    """This person runs the shop: the office asks them on Telegram from now on."""
    change(tenant_id, lambda c: c.update(tg_owner=telegram_user, tg_linked=_now()), "channels")


def event(conn, tenant_id: str, desk: str, kind: str, text: str, thread_id: str = "", value: float = 0) -> None:
    conn.execute("INSERT INTO shop_events (tenant_id, desk, kind, text, thread_id, value, at) VALUES (?,?,?,?,?,?,?)",
                 (tenant_id, desk, kind, triage.mask(text)[:400], thread_id, value, _now()))


def thread(conn, tenant_id: str, thread_id: str) -> dict:
    row = conn.execute("SELECT * FROM shop_threads WHERE tenant_id = ? AND thread_id = ?", (tenant_id, thread_id)).fetchone()
    return {**dict(row), "memory": json.loads(row["memory"])} if row else {"memory": {}, "name": "", "phone": "", "quiet_until": "", "value": 0}


def write(conn, tenant_id: str, thread_id: str, who: str, text: str) -> int:
    return conn.execute("INSERT INTO shop_chat (tenant_id, thread_id, who, text, at) VALUES (?,?,?,?,?)", (tenant_id, thread_id, who, triage.mask(text)[:2000], _now())).lastrowid


def turn(t: Tenant, thread_id: str, text: str, lead: dict) -> dict:
    """A real customer message: answer it, remember it, and put what needs the owner on their desk."""
    with locks[thread_id]:
        s = shop(t.id)
        if not s:
            raise LookupError(f"{t.id} has no shop profile")
        with db.connect() as conn:
            th = thread(conn, t.id, thread_id)
            name, phone = lead.get("name") or th["name"] or "", re.sub(r"\D", "", lead.get("phone") or "") or th["phone"] or ""
            memory = {**th["memory"], **({"phone": phone} if phone else {})}
            who = name or (f"…{phone[-4:]}" if phone else "Customer")
            write(conn, t.id, thread_id, "customer", text)
            event(conn, t.id, "reception", "message", f"{who}: {text}", thread_id)
            if th["quiet_until"] and th["quiet_until"] > _now():  # the owner is talking to them on their own phone
                return {"reply": "", "kind": "quiet", "ask": None, "value": 0, "needs_human": False, "lead": lead}
            r = think(s["profile"], text, memory)
            r.setdefault("memory", memory)
            phone = r["memory"].get("phone") or phone
            write(conn, t.id, thread_id, "shop", r["reply"])
            desk = "sales" if r["kind"] in ("quote", "order", "booking") or r["ask"] and r["ask"]["kind"] in ("discount", "stock") else "reception"
            event(conn, t.id, desk, r["kind"], r["reply"], thread_id, r["value"])
            conn.execute("INSERT INTO shop_threads (tenant_id, thread_id, name, phone, memory, value, quiet_until, state, at) VALUES (?,?,?,?,?,?,'',?,?) "
                         "ON CONFLICT (tenant_id, thread_id) DO UPDATE SET name = excluded.name, phone = excluded.phone, memory = excluded.memory, value = MAX(value, excluded.value), "
                         "state = CASE WHEN excluded.state = '' THEN state ELSE excluded.state END, at = excluded.at",
                         (t.id, thread_id, name, phone, json.dumps(r["memory"], ensure_ascii=False), r["value"], "asked" if r["kind"] in ("order", "booking") else "priced" if "price" in r["topics"] else "", _now()))
            no = None
            if r["kind"] == "contact":
                conn.execute("UPDATE shop_asks SET phone = ? WHERE tenant_id = ? AND thread_id = ?", (phone, t.id, thread_id))
            if r["ask"]:
                a = r["ask"]
                no = (conn.execute("SELECT MAX(no) FROM shop_asks WHERE tenant_id = ?", (t.id,)).fetchone()[0] or 0) + 1
                conn.execute("INSERT INTO shop_asks (tenant_id, no, thread_id, name, phone, kind, topic, text, what, value, lang, state, at) VALUES (?,?,?,?,?,?,?,?,?,?,?,'open',?)",
                             (t.id, no, thread_id, name, phone, a["kind"], a.get("topic", ""), triage.mask(text)[:600], triage.mask(a.get("what", text))[:600], r["value"], r["lang"], _now()))
                event(conn, t.id, "manager", "ask", f"{who}: {a.get('what') or text}", thread_id, r["value"])
            old = (now_ist() - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
            for table in ("shop_chat", "shop_events"):
                conn.execute(f"DELETE FROM {table} WHERE tenant_id = ? AND at < ?", (t.id, old))
    return {**r, "needs_human": bool(r["ask"]), "ask_no": no, "lead": {**lead, "phone": phone or lead.get("phone")}, "who": who}


def is_quiet(tenant_id: str, thread_id: str) -> bool:
    with db.connect() as conn:
        return (thread(conn, tenant_id, thread_id)["quiet_until"] or "") > _now()


def owner_is_talking(tenant_id: str, thread_id: str, hours: float = 2) -> None:
    """The owner answered this customer from their own WhatsApp app, so the assistant stays quiet for a while."""
    until = (now_ist() + timedelta(hours=hours)).isoformat(timespec="seconds")
    with db.connect() as conn:
        conn.execute("INSERT INTO shop_threads (tenant_id, thread_id, name, phone, memory, value, quiet_until, state, at) VALUES (?,?,'','','{}',0,?,'',?) "
                     "ON CONFLICT (tenant_id, thread_id) DO UPDATE SET quiet_until = excluded.quiet_until", (tenant_id, thread_id, until, _now()))
        event(conn, tenant_id, "manager", "takeover", "The owner replied from their own phone", thread_id)
