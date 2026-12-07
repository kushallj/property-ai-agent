"""Pilot router for read-only property visit checks."""
import logging
from collections.abc import Callable

from src import services
from src.property_search import rollout

logger = logging.getLogger(__name__)


def conflict(tenant_id: str, check: str, payload: dict, fallback: Callable[[], str | None]) -> str | None:
    pilot, shadow = rollout(tenant_id)
    if not (pilot or shadow):
        return fallback()
    try:
        rust = services.call("assistant", "POST", f"/v1/{tenant_id}/property/visit-{check}", payload, timeout=5)["conflict"]
        if rust is not None and (not isinstance(rust, str) or not rust):
            raise ValueError("invalid visit check response")
    except (services.ServiceError, KeyError, TypeError, ValueError):
        logger.warning("Rust visit %s check unavailable for tenant %s; using Python", check, tenant_id)
        return fallback()

    if shadow:
        baseline = fallback()
        logger.info("Property visit comparison tenant=%s check=%s same_conflict=%s",
                    tenant_id, check, rust == baseline)
        return rust if pilot else baseline
    return rust
