"""Pilot router for read-only property visit checks."""
import logging
from collections.abc import Callable
from typing import TypeVar

from src import services
from src.property_search import rollout

logger = logging.getLogger(__name__)
T = TypeVar("T")


def _route(tenant_id: str, check: str, payload: dict, field: str,
           fallback: Callable[[], T], valid: Callable[[T], bool]) -> T:
    pilot, shadow = rollout(tenant_id)
    if not (pilot or shadow):
        return fallback()
    try:
        rust = services.call("assistant", "POST", f"/v1/{tenant_id}/property/visit-{check}", payload, timeout=5)[field]
        if not valid(rust):
            raise ValueError("invalid visit check response")
    except (services.ServiceError, KeyError, TypeError, ValueError):
        logger.warning("Rust visit %s check unavailable for tenant %s; using Python", check, tenant_id)
        return fallback()

    if shadow:
        baseline = fallback()
        logger.info("Property visit comparison tenant=%s check=%s same_result=%s",
                    tenant_id, check, rust == baseline)
        return rust if pilot else baseline
    return rust


def conflict(tenant_id: str, check: str, payload: dict, fallback: Callable[[], str | None]) -> str | None:
    return _route(tenant_id, check, payload, "conflict", fallback,
                  lambda result: result is None or (isinstance(result, str) and bool(result)))


def availability(tenant_id: str, payload: dict, candidates: list[str],
                 fallback: Callable[[], list[str]]) -> list[str]:
    def valid(result: list[str]) -> bool:
        return (isinstance(result, list) and all(isinstance(slot, str) for slot in result)
                and result == [slot for slot in candidates if slot in result])

    return _route(tenant_id, "availability", payload, "starts", fallback, valid)
