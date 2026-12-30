"""Learns from the owner's own decisions which leads are worth their time.

When the owner marks leads as good or not a fit, a small Naive Bayes model counts which traits each group shares and
estimates the rest. Until there are three of each, the lead score alone decides the order.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Optional

from src.util import db
from src.util.india import CRORE, LAKH, now_ist

GOOD = {"good", "won"}
OUTCOMES = GOOD | {"not_a_fit"}
MIN_EACH = 3


def features(lead: dict) -> set[str]:
    out = set()
    for key in ("city", "locality", "purpose", "financing"):
        if lead.get(key):
            out.add(f"{key}:{str(lead[key]).strip().lower()}")
    if lead.get("source"):  # every campaign is one kind of source
        out.add("source:" + str(lead["source"]).split(":")[0].strip().lower())
    if lead.get("bhk"):
        out.add(f"bhk:{lead['bhk']}")
    if lead.get("nri"):
        out.add("nri:yes")
    price = lead.get("max_price")
    if price:
        out.add("budget:" + ("under 50 L" if price < 50 * LAKH else "50 L to 1 Cr" if price < CRORE else "1 to 2 Cr" if price < 2 * CRORE else "over 2 Cr"))
    return out


def _say(feature: str) -> str:
    kind, value = feature.split(":", 1)
    return {"city": f"in {value.title()}", "locality": f"wants {value.title()}", "bhk": f"{value} BHK", "budget": f"budget {value}",
            "source": f"came from {value}", "nri": "NRI buyer", "purpose": value.replace("_", " "),
            "financing": {"ready": "money ready", "needs_loan": "needs a loan"}.get(value, value)}[kind]


class Model:
    def __init__(self, leads: list[dict]):
        self.good, self.bad = Counter(), Counter()
        self.n_good = self.n_bad = 0
        for lead in leads:
            if lead.get("outcome") in GOOD:
                self.n_good += 1
                self.good.update(features(lead))
            elif lead.get("outcome") == "not_a_fit":
                self.n_bad += 1
                self.bad.update(features(lead))
        self.known = set(self.good) | set(self.bad)

    @property
    def ready(self) -> bool:
        return self.n_good >= MIN_EACH and self.n_bad >= MIN_EACH

    def predict(self, lead: dict) -> tuple[Optional[float], str]:
        """(chance the owner would call it good, why), or (None, '') until there is enough to go on."""
        if not self.ready:
            return None, ""
        has, total, reasons = features(lead), math.log((self.n_good + 1) / (self.n_bad + 1)), []
        for f in sorted(self.known):
            p, q = (self.good[f] + 1) / (self.n_good + 2), (self.bad[f] + 1) / (self.n_bad + 2)
            if f in has:
                total += math.log(p / q)
                reasons.append((math.log(p / q), f))
            else:
                total += math.log((1 - p) / (1 - q))
        reasons.sort(reverse=True)
        like = [_say(f) for r, f in reasons if r > 0.3][:2]
        unlike = [_say(f) for r, f in reversed(reasons) if r < -0.3][:1]
        why = "; ".join(x for x in ("Like leads you marked good: " + ", ".join(like) if like else "",
                                    "like leads you turned down: " + unlike[0] if unlike else "") if x)
        return round(1 / (1 + math.exp(-total)), 2), why


def _mobile(phone: Optional[str]) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return digits[-10:] if len(digits) >= 10 and int(digits) else ""


def ranked(tenant_id: str) -> list[dict]:
    """Leads in the order to call them, with the same person's other chats pointed out."""
    leads = db.list_leads(tenant_id)
    model = Model(leads)
    same = Counter(_mobile(x["phone"]) for x in leads)
    for x in leads:
        x["fit"], x["fit_reason"] = model.predict(x)
        x["priority"] = int(x["score"] or 0) if x["fit"] is None else round(0.5 * (x["score"] or 0) + 50 * x["fit"])
        x["other_chats"] = max(0, same[_mobile(x["phone"])] - 1) if _mobile(x["phone"]) else 0
    leads.sort(key=lambda x: -x["priority"])  # stable, so equal leads keep the newest first
    return leads


def needed(tenant_id: str) -> dict:
    model = Model(db.list_leads(tenant_id))
    return {"good": max(0, MIN_EACH - model.n_good), "not_a_fit": max(0, MIN_EACH - model.n_bad)}


def mark(tenant_id: str, thread_id: str, outcome: str) -> bool:
    if outcome and outcome not in OUTCOMES:
        raise ValueError(f"Choose one of: {', '.join(sorted(OUTCOMES))}")
    with db.connect() as conn:
        return conn.execute("UPDATE leads SET outcome = ?, outcome_at = ? WHERE tenant_id = ? AND thread_id = ?",
                            (outcome or None, now_ist().isoformat(timespec="seconds") if outcome else None, tenant_id, thread_id)).rowcount == 1
