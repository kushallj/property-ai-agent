"""One way to compare words across Hindi, Hinglish and English, without an AI model.

"कुर्ती", "kurti" and "Kurtis" all become "kurti"; "चावल" and "chawal" both become "Caval". Spelling in Hinglish is
personal, so words are compared by how they sound.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache

_CONSONANTS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ", (
    "k", "k", "g", "g", "n", "C", "C", "j", "j", "n", "t", "t", "d", "d", "n", "t", "t", "d", "d", "n", "p", "f", "b", "b", "m", "y", "r", "l",
    "v", "s", "s", "s", "h", "l")))
_VOWELS = dict(zip("अआइईउऊएऐओऔऋऑ", ("a", "a", "i", "i", "u", "u", "i", "i", "u", "u", "ri", "u")))
_SIGNS = dict(zip("ािीुूेैोौृॉ", ("a", "i", "i", "u", "u", "i", "i", "u", "u", "ri", "u")))
_SOUNDS = (("ph", "f"), ("sh", "s"), ("ch", "C"), ("th", "t"), ("dh", "d"), ("bh", "b"), ("kh", "k"), ("gh", "g"), ("jh", "j"), ("ck", "k"), ("ci", "si"), ("ce", "si"), ("c", "k"),
           ("aa", "a"), ("ee", "i"), ("oo", "u"), ("ai", "i"), ("au", "u"), ("w", "v"), ("z", "j"), ("q", "k"), ("x", "ks"), ("e", "i"), ("o", "u"))

_ONES = "ek do teen char paanch chhah saat aath nau das gyarah barah terah chaudah pandrah solah satrah atharah unnis bees".split()
_ONES_HI = "एक दो तीन चार पांच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस".split()
_ONES_EN = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
# Hindi has its own word for every number up to 99.
_REST = """ikkis bais teis chaubis pachis chhabbis sattais athais untis tees iktis battis taintis chauntis paintis chhattis saintis adtis untalis chalis iktalis bayalis taintalis chavalis paintalis chhiyalis saintalis adtalis unchas pachas ikyavan bavan tirpan chauvan pachpan chhappan sattavan atthavan unsath sath iksath basath tirsath chaunsath painsath chhiyasath sadsath adsath unhattar sattar ikhattar bahattar tihattar chauhattar pachhattar chhihattar sathattar athhattar unyasi assi ikyasi bayasi tirasi chaurasi pachasi chhiyasi sattasi atthasi navasi nabbe ikyanve banve tiranve chauranve pachanve chhiyanve sattanve atthanve ninyanve""".split()
_REST_HI = """इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे""".split()
NUMBERS: dict[str, float] = {w: i for words in (_REST, _REST_HI) for i, w in enumerate(words, 21)}
NUMBERS.update({w: i for words in (_ONES, _ONES_HI, _ONES_EN) for i, w in enumerate(words, 1)})
NUMBERS.update({"panch": 5, "पाँच": 5, "che": 6, "chhe": 6, "छः": 6, "छे": 6, "pachis": 25, "पच्चीस": 25, "tees": 30, "तीस": 30, "thirty": 30,
                "pentis": 35, "पैंतीस": 35, "chalis": 40, "chaalis": 40, "चालीस": 40, "forty": 40, "paintalis": 45, "पैंतालीस": 45, "pachas": 50,
                "pachaas": 50, "पचास": 50, "fifty": 50, "saath": 60, "साठ": 60, "sixty": 60, "sattar": 70, "सत्तर": 70, "seventy": 70,
                "assi": 80, "अस्सी": 80, "eighty": 80, "nabbe": 90, "नब्बे": 90, "ninety": 90, "dedh": 1.5, "डेढ़": 1.5, "dhai": 2.5, "ढाई": 2.5})
SCALES = {"sau": 100, "सौ": 100, "hundred": 100, "hazaar": 1000, "hazar": 1000, "hajar": 1000, "हजार": 1000, "हज़ार": 1000, "thousand": 1000,
          "lakh": 100_000, "lac": 100_000, "लाख": 100_000}
_HALF = {"saadhe", "sadhe", "sade", "साढ़े"}
_NOT_ALONE = {"do", "saath", "one"}  # "kar do", "ke saath", "this one": numbers only before sau, hazaar or lakh


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFC", unicodedata.normalize("NFKC", str(text or ""))).replace("।", ".").replace("॥", ".")
    return "".join(c for c in text if unicodedata.category(c) != "Cf" and (c == "\n" or unicodedata.category(c) != "Cc"))


def clean(text: str) -> str:
    return _plain(text)


NUMBERS = {_plain(k): v for k, v in NUMBERS.items()}  # Hindi letters with a dot can be stored in two ways
SCALES = {_plain(k): v for k, v in SCALES.items()}
_HALF = {_plain(k) for k in _HALF}


def digits(text: str) -> str:
    """"paanch sau" and "पांच सौ" become "500". Devanagari digits become ordinary ones."""
    text = re.sub(r"[०-९]", lambda m: str("०१२३४५६७८९".index(m.group())), clean(text))
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    out: list[str] = []
    tokens = re.findall(r"\s+|[^\s]+", text)
    i = 0
    while i < len(tokens):
        if tokens[i].isspace():
            out.append(tokens[i])
            i += 1
            continue
        total = part = 0.0
        used = scaled = False
        j = i
        while j < len(tokens):
            if tokens[j].isspace():
                j += 1
                continue
            w = tokens[j].casefold().strip(".,।")
            if w in _HALF and not used:
                part = 0.5
            elif w in NUMBERS and (part in (0, 0.5) or part % 10 == 0 and NUMBERS[w] < 10 or part % 100 == 0):
                part += NUMBERS[w]
            elif scaled and not part and re.fullmatch(r"[1-9]\d\d", w):  # "2 hazaar 500"
                part = int(w)
            elif w in SCALES and (used or w not in ("lac",)):
                scaled = True
                if SCALES[w] == 100:
                    part = (part or 1) * 100
                else:
                    total, part = total + (part or 1) * SCALES[w], 0
            elif not used and re.fullmatch(r"\d+(\.\d+)?", w) and _scale_follows(tokens, j):
                part += float(w)
            else:
                break
            used, end = True, j + 1
            j += 1
            if tokens[end - 1][-1] in ".,।":
                break
        if used and total + part >= 1 and (scaled or tokens[i].casefold().strip(".,।") not in _NOT_ALONE):
            value = total + part
            out.append(f"{value:g}" if value < 1e6 else str(int(value)))
            if tokens[end - 1][-1] in ".,।":
                out.append(tokens[end - 1][-1])
            i = end
        else:
            out.append(tokens[i])
            i += 1
    return "".join(out)


def _scale_follows(tokens: list[str], j: int) -> bool:
    return any(t.casefold().strip(".,।") in SCALES for t in tokens[j + 1:j + 3] if not t.isspace())


@lru_cache(maxsize=20_000)
def sound(word: str) -> str:
    word = word.casefold()
    if re.search(r"[\u0900-\u097f]", word):
        word = word.replace("ड़", "र").replace("ड\u093c", "र").replace("ढ\u093c", "र").replace("\u093c", "")
        out, chars = [], list(word)
        for i, c in enumerate(chars):
            if c in _CONSONANTS:
                out.append(_CONSONANTS[c])
                nxt = chars[i + 1] if i + 1 < len(chars) else ""
                if nxt and nxt not in _SIGNS and nxt != "्":
                    out.append("a")
            elif c in _VOWELS or c in _SIGNS:
                out.append(_VOWELS.get(c) or _SIGNS[c])
            elif c in "ंँ":
                out.append("n")
            elif c.isalnum() and c.isascii():
                out.append(c)
        word = "".join(out)
    else:
        word = re.sub(r"[^a-z0-9]", "", word)
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        for a, b in _SOUNDS:
            word = word.replace(a, b)
        word = re.sub(r"y$", "i", word)
    return re.sub(r"(.)\1+", r"\1", word)


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[\w\u0900-\u097f]+", clean(text).casefold()) if t != "_"]


def sounds(text: str) -> list[str]:
    return [s for s in (sound(t) for t in tokens(text)) if s]


@lru_cache(maxsize=50_000)
def alike(a: str, b: str) -> float:
    """0 to 1 for two words already turned into sounds."""
    if a == b:
        return 1.0
    if min(len(a), len(b)) < 3 or a[0] != b[0] or a.isdigit() or b.isdigit():
        return 0.0
    bones = lambda w: w[0] + re.sub(r"[aiuy]", "", w[1:])  # noqa: E731
    ends = lambda w: w[-1] if w[-1] in "aiu" else ""  # noqa: E731
    if bones(a) == bones(b) and len(bones(a)) > 1:
        return 0.9 if ends(a) == ends(b) else 0.6  # kurti and kurta share their consonants but are two products
    ratio = SequenceMatcher(None, a, b).ratio()
    return 0.75 if ratio >= 0.84 and ends(a) == ends(b) else 0.0


def has(text_sounds: list[str], *phrases: str) -> bool:
    """Is any of these words or phrases in the text? Phrases are written as people type them."""
    for p in phrases:
        want = _phrase(p)
        for i in range(len(text_sounds) - len(want) + 1):
            if want and all(a == b or len(a) > 4 and len(b) > 4 and alike(a, b) >= 0.9 for a, b in zip(text_sounds[i:], want)):
                return True
    return False


@lru_cache(maxsize=5_000)
def _phrase(text: str) -> tuple[str, ...]:
    return tuple(sounds(text))
