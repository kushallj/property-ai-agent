"""One auditable record per turn: which rules were in force, what they decided and why.

Never stores what the customer wrote. A record says *that* a reply was replaced and for which rule.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import timedelta
from pathlib import Path
from typing import Iterator, Optional

from src.util import db
from src.util.india import now_ist

logger = logging.getLogger(__name__)
KEEP_DAYS = 90
_current: ContextVar[Optional[list]] = ContextVar("turn_trace", default=None)


def contract_version() -> str:
    """Changes whenever the code or prompt that decides what may be said changes."""
    here = Path(__file__).parent
    parts = [(here / f).read_bytes().replace(b"\r\n", b"\n") for f in ("grounding.py", "reply_guard.py", "util/prompts.py")]
    return hashlib.sha256(b"\0".join(parts)).hexdigest()[:12]


def note(step: str, outcome: str, why: str = "") -> None:
    if (steps := _current.get()) is not None:
        steps.append({"step": step, "outcome": outcome, "why": why[:120]})


@contextmanager
def turn(tenant: str, thread_id: str) -> Iterator[list]:
    steps: list = []
    token, start = _current.set(steps), time.monotonic()
    try:
        yield steps
    except Exception as exc:
        note("turn", "failed", type(exc).__name__)
        raise
    finally:
        _current.reset(token)
        save(tenant, thread_id, contract_version(), steps, round((time.monotonic() - start) * 1000))


def save(tenant: str, thread_id: str, contract: str, steps: list, ms: int, model: str = "") -> None:
    """A trace that can't be written must never cost the customer their reply."""
    try:
        with db.connect() as c:
            c.execute("INSERT INTO turn_traces (tenant_id, thread_id, contract, model, steps, ms, created_at) VALUES (?,?,?,?,?,?,?)",
                      (tenant, thread_id, contract, model or os.getenv("LLM_MODEL", "openai:gpt-4o-mini"), json.dumps(steps), ms, now_ist().isoformat(timespec="seconds")))
            c.execute("DELETE FROM turn_traces WHERE created_at < ?", ((now_ist() - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds"),))
    except Exception:
        logger.exception("Could not save the trace for %s", tenant)


def recent(tenant: str, limit: int = 100) -> list[dict]:
    with db.connect() as c:
        rows = c.execute("SELECT * FROM turn_traces WHERE tenant_id = ? ORDER BY id DESC LIMIT ?", (tenant, limit)).fetchall()
    return [{**dict(r), "steps": json.loads(r["steps"])} for r in rows]


def summary(tenant: str) -> dict:
    """Counts per (contract, model), because a rate is only comparable when both are the same."""
    out: dict = {}
    for t in recent(tenant, 5000):
        s = out.setdefault((t["contract"], t["model"]), {"contract": t["contract"], "model": t["model"], "turns": 0, "outcomes": {}})
        s["turns"] += 1
        for x in t["steps"]:
            k = f"{x['step']}: {x['outcome']}"
            s["outcomes"][k] = s["outcomes"].get(k, 0) + 1
    return {"versions": list(out.values())}
