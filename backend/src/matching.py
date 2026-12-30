"""Finds the approved answer that fits a question asked in other words. No AI call.

It stays silent when unsure: a missing suggestion costs a minute, a wrong one costs trust. The owner reads every
suggestion before it is sent.
"""
from __future__ import annotations

import csv
import io
import math
import re
from collections import Counter
from difflib import SequenceMatcher
from typing import Iterable, Optional

from src import triage

SURE = 0.5  # below this nothing is suggested
MARGIN = 0.05  # the best answer must beat the next one by this much
LETTERS = 0.4  # weight of letter patterns (typos, spellings) against whole words

# Words that mean the same thing to a customer.
_SAME = {word: meaning for meaning, words in {
    "delivery": "delivery deliver shipping ship shipped dispatch courier bhejna bhejte pahunchega डिलीवरी",
    "return": "return returns exchange replace replacement wapas badal वापस",
    "hours": "hours hour timing timings time open opening close closing khulta khulte khula band samay समय",
    "place": "address location where located shop store office showroom visit kahan kaha कहाँ पता",
    "cod": "cod cash",
    "pay": "pay payment upi card emi bhugtan भुगतान",
    "stitch": "size sizes sizing fit fitting stitching naap साइज",
    "care": "wash washing clean cleaning care polish tarnish",
    "loan": "loan finance financing bank लोन",
    "papers": "document documents papers registry registration agreement kagaz दस्तावेज",
    "fee": "brokerage commission fee fees charge charges",
    "parking": "parking park पार्किंग",
    "wholesale": "wholesale bulk thok",
    "custom": "custom customise customize customised design banwana",
}.items() for word in words.split()}
_EMPTY = set("""a an the i we you me my our your it its is are was be do does did can could will would should may to of for in on
 at from with by and or if so this that there what which how when who why please pls hi hello sir madam ji just also any some
 have has get give tell ka ke ki ko se me mein mai main hai hain ho kya kaise kaun kab kar karo karna karte kijiye do de mujhe
 mera meri aap aapka apna hum bhi aur ya toh koi है हैं का की के को से में क्या कैसे""".split())


def words(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[\w\u0900-\u097f]+", triage.clean(text)):  # \w alone drops Hindi vowel signs
        if w in _SAME:
            out.append(_SAME[w])
        elif w not in _EMPTY and len(w) > 1:
            out.append(w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def _letters(text: str) -> set:
    joined = " " + " ".join(words(text)) + " "
    return {joined[i:i + 3] for i in range(len(joined) - 2)}


def best(text: str, examples: Iterable[tuple[str, str]]) -> Optional[tuple[str, float]]:
    """examples: (question, answer). Returns (answer, score) or None when nothing is clearly the right one."""
    examples = [(q, a) for q, a in examples if words(q)]
    asked = words(text)
    if not asked or not examples:
        return None
    seen = Counter(w for q, _ in examples for w in set(words(q)))
    n = len(examples)

    def weigh(ws: list[str]) -> dict:
        v = {w: math.log((n + 1) / (seen.get(w, 0) + 0.5)) + 0.1 for w in ws}
        size = math.sqrt(sum(x * x for x in v.values())) or 1
        return {w: x / size for w, x in v.items()}

    mine, letters = weigh(asked), _letters(text)
    scores: dict[str, float] = {}
    for question, answer in examples:
        other, tri = weigh(words(question)), _letters(question)
        same = sum(x * other.get(w, 0) for w, x in mine.items())
        alike = 2 * len(letters & tri) / (len(letters) + len(tri))
        scores[answer] = max(scores.get(answer, 0), (1 - LETTERS) * same + LETTERS * alike)
    ranked = sorted(scores.items(), key=lambda x: -x[1])
    if ranked[0][1] < SURE or (len(ranked) > 1 and ranked[0][1] - ranked[1][1] < MARGIN):
        return None
    return ranked[0]


# ---------- learning from past chats ----------
_LINE = re.compile(r"^\u200e?\[?(\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}),?\s+\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s*[ap]\.?m\.?)?\]?"
                   r"\s*(?:-\s*)?([^:]{1,60}):\s?(.*)$", re.I)
_DATED = re.compile(r"^\u200e?\[?\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4},")
_SKIP = re.compile(r"omitted|message was deleted|missed (voice|video) call|<attached", re.I)


def _chat_lines(text: str) -> list[tuple[str, str]]:
    out: list[list[str]] = []
    for line in text.replace("\u202f", " ").replace("\u00a0", " ").splitlines():
        m = _LINE.match(line)
        if m:
            out.append([m.group(2).strip(), m.group(3).strip()])
        elif out and not _DATED.match(line):  # a message that runs over several lines
            out[-1][1] += "\n" + line.strip()
    return [(who, said) for who, said in out if said and not _SKIP.search(said)]


def past_pairs(text: str, us: str) -> tuple[list[tuple[str, str, str]], list[str]]:
    """((question, answer, customer) pairs, senders). Reads WhatsApp's "Export chat" file or a question,answer CSV.

    Senders come back alone when we still need to know which one is the business.
    """
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    head = [h.strip().casefold() for h in rows[0]] if rows else []
    if "question" in head and "answer" in head:
        q, a = head.index("question"), head.index("answer")
        return [(r[q].strip(), r[a].strip(), "") for r in rows[1:] if len(r) > max(q, a)], []
    lines = _chat_lines(text)
    senders = list(dict.fromkeys(who for who, _ in lines))
    if us not in senders:
        return [], senders
    pairs, asked, replied, customer = [], [], [], ""
    for who, said in [*lines, ("", "")]:
        if who == us:
            if asked:
                replied.append(said)
            continue
        if replied:
            pairs.append(("\n".join(asked), "\n".join(replied), customer))
            asked, replied = [], []
        asked.append(said)
        customer = who
    return pairs, senders


def similar(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()
