"""Pilot rollout for weekly shortlist selection."""
import logging

from src import services
from src.property_search import rollout

logger = logging.getLogger(__name__)
BATCH_SIZE = 100


def _python(rows: list[dict]) -> list[list[str]]:
    return [
        [] if row["above_budget"] else
        [item for item in dict.fromkeys(row["matches"]) if item not in row["already_sent"]][:2]
        for row in rows
    ]


def select(tenant_id: str, rows: list[dict]) -> list[list[str]]:
    pilot, shadow = rollout(tenant_id)
    if not rows or not (pilot or shadow):
        return _python(rows)

    selected = []
    for start in range(0, len(rows), BATCH_SIZE):
        batch = rows[start:start + BATCH_SIZE]
        try:
            rust = services.call("assistant", "POST", f"/v1/{tenant_id}/property/shortlists", batch, timeout=5)
            if not isinstance(rust, list) or len(rust) != len(batch):
                raise ValueError("unexpected shortlist count")
            for result, row in zip(rust, batch, strict=True):
                eligible = (set(row["matches"]) - set(row["already_sent"])) if not row["above_budget"] else set()
                if (not isinstance(result, list) or len(result) > 2
                        or any(not isinstance(item, str) or item not in eligible for item in result)
                        or len(set(result)) != len(result)):
                    raise ValueError("unexpected shortlist selection")
        except (services.ServiceError, ValueError):
            logger.warning("Rust shortlist selection unavailable for tenant %s; using Python", tenant_id)
            selected.extend(_python(batch))
            continue
        if shadow:
            baseline = _python(batch)
            differences = sum(left != right for left, right in zip(rust, baseline, strict=True))
            logger.info("Property shortlist comparison tenant=%s differing=%d candidates=%d",
                        tenant_id, differences, len(batch))
            if not pilot:
                rust = baseline
        selected.extend(rust)
    return selected
