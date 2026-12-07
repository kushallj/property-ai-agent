"""Route property scoring through the same per-broker rollout as search."""
import logging

from src import services
from src.property_search import rollout
from src.util.india import format_inr
from src.util.lead_scoring import score_lead

logger = logging.getLogger(__name__)


def score(tenant_id: str, lead: dict, criteria: dict, matches: list[dict], turns: int, note: str) -> dict:
    pilot, shadow = rollout(tenant_id)
    if not (pilot or shadow):
        return score_lead(lead, criteria, matches, turns, note)

    budget = criteria.get("max_price")
    signals = {
        "timeline_months": lead.get("timeline_months"),
        "timeline": lead.get("timeline"),
        "budget": format_inr(budget) if budget else None,
        "match_count": len(matches),
        "above_budget": "above" in note,
        "financing": lead.get("financing"),
        "wants_visit": bool(lead.get("wants_visit")),
        "video_visit": lead.get("visit_mode") == "video",
        "has_locality": bool(criteria.get("locality")),
        "has_city": bool(criteria.get("city")),
        "has_bhk": bool(criteria.get("bhk")),
        "has_purpose_or_readiness": bool(lead.get("purpose")) or criteria.get("ready_to_move") is not None,
        "has_phone": bool(lead.get("phone")),
        "has_name": bool(lead.get("name")),
        "human_turns": turns,
    }
    try:
        rust = services.call("assistant", "POST", f"/v1/{tenant_id}/property/score", signals, timeout=5)
    except services.ServiceError:
        logger.warning("Rust property scoring unavailable for tenant %s; using Python", tenant_id)
        return score_lead(lead, criteria, matches, turns, note)

    if not shadow:
        return rust
    python = score_lead(lead, criteria, matches, turns, note)
    logger.info("Property score comparison tenant=%s same_score=%s", tenant_id, rust == python)
    return rust if pilot else python
