"""Broker-scoped preview and rollout of the Rust property search."""
import logging
import os

from src import services
from src.util import db

logger = logging.getLogger(__name__)
FIELDS = ("listing_id", "project", "city", "locality", "bhk", "price_inr", "carpet_sqft", "ready_to_move")


def rust_search(tenant_id: str, criteria: dict, *, live: bool = False) -> tuple[dict, dict]:
    db.ensure_listings(tenant_id)
    inventory = {}
    skipped = 0
    for row in db.list_listings(tenant_id):
        area = row["carpet_sqft"]
        if live and isinstance(area, float) and not area.is_integer():
            raise services.ServiceError(400, "Rust property search requires whole-number carpet areas")
        if any(type(row[field]) is not int or row[field] <= 0 for field in ("bhk", "price_inr", "carpet_sqft")):
            skipped += 1
            continue
        if row["bhk"] > 2**32 - 1 or row["ready_to_move"] not in (0, 1):
            skipped += 1
            continue
        inventory[row["listing_id"]] = row
    payload = {"criteria": {**criteria, "ready_to_move": criteria.get("ready_to_move") is True},
               "listings": [{field: row[field] for field in FIELDS} for row in inventory.values()]}
    result = services.call("assistant", "POST", f"/v1/{tenant_id}/property/search", payload, timeout=5)
    return {**result, "skipped_listings": skipped}, inventory


def rollout(tenant_id: str) -> tuple[bool, bool]:
    if not services.enabled():
        return False, False
    pilots = {tenant.strip() for tenant in os.getenv("PROPERTY_RUST_PILOTS", "").split(",")}
    shadows = {tenant.strip() for tenant in os.getenv("PROPERTY_RUST_SHADOW", "").split(",")}
    return tenant_id in pilots, tenant_id in shadows


def search(criteria: dict, tenant_id: str) -> tuple[list[dict], str]:
    pilot, shadow = rollout(tenant_id)
    if not (pilot or shadow):
        return db.search_listings(criteria, tenant_id=tenant_id)

    try:
        result, inventory = rust_search(tenant_id, criteria, live=True)
        rust_matches = [inventory[row["listing_id"]] for row in result["matches"]]
        if pilot and not shadow:
            return rust_matches, result["note"]
    except (services.ServiceError, KeyError, TypeError):
        logger.warning("Rust property search unavailable for tenant %s; using Python", tenant_id)
        return db.search_listings(criteria, tenant_id=tenant_id)

    python_matches, note = db.search_listings(criteria, tenant_id=tenant_id)
    same = [row["listing_id"] for row in rust_matches] == [row["listing_id"] for row in python_matches]
    logger.info("Property search comparison tenant=%s same_order=%s rust_count=%d python_count=%d",
                tenant_id, same, len(rust_matches), len(python_matches))
    return (rust_matches, result["note"]) if pilot else (python_matches, note)
