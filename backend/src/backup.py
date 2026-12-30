"""Backups that are checked when they are made, and restored only into an empty folder.

    python -m src.backup                       make one now
    python -m src.backup --restore <backup> <empty folder>

Set BACKUP_DIR to have the server make one every day; the newest 14 are kept. A backup holds customer data and each
broker's WhatsApp token, so keep the folder private and copy it to another machine: a disk that fails takes a backup
on the same disk with it. The Rust services keep their own .redb files (price lists, tasks, KYC), which can't be copied
safely while they run. Back those up from the host's disk snapshots.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from src.util import db, memory
from src.util.india import now_ist

logger = logging.getLogger(__name__)
KEEP = 14
MARK = "complete.json"  # written last: a folder without it is an interrupted backup


def _sources() -> dict[str, Path]:
    found = {"app.db": Path(db.db_path()), "checkpoints.db": Path(os.getenv("CHECKPOINT_DB", "data/checkpoints.db"))}
    return {name: path for name, path in found.items() if path.is_file()}


def _copy(source: Path, target: Path) -> None:
    """SQLite's own online copy: consistent even while the server is writing."""
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src, closing(sqlite3.connect(target)) as out:
        src.backup(out)
        if out.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError(f"{source.name} failed its integrity check")


def make(folder: Path, now: Optional[datetime] = None) -> Path:
    now = now or now_ist()
    sources = _sources()
    if "app.db" not in sources:
        raise ValueError(f"No database at {db.db_path()}")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / now.strftime("%Y%m%dT%H%M%S")
    target.mkdir(mode=0o700)
    for name, path in sources.items():
        _copy(path, target / name)
    shutil.copytree(memory.memory_dir(), target / "memory")
    (target / MARK).write_text(json.dumps({"made": now.isoformat(timespec="seconds"), "files": sorted(sources)}), encoding="utf-8")
    for old in made(folder)[KEEP:]:
        shutil.rmtree(old)
    return target


def made(folder: Path) -> list[Path]:
    """Finished backups, newest first. Only folders this module made are ever listed, so only those are ever deleted."""
    if not folder.is_dir():
        return []
    return sorted((p for p in folder.iterdir() if (p / MARK).is_file()), reverse=True)


def restore(source: Path, target: Path) -> list[str]:
    if not (source / MARK).is_file():
        raise ValueError("That backup is incomplete. Choose another one.")
    if target.exists() and any(target.iterdir()):
        raise ValueError(f"{target} isn't empty. Restore into a new folder, check it, then point DB_PATH at it.")
    target.mkdir(parents=True, exist_ok=True)
    files = json.loads((source / MARK).read_text(encoding="utf-8"))["files"]
    for name in files:
        _copy(source / name, target / name)
    shutil.copytree(source / "memory", target / "memory")
    return files


def status(now: Optional[datetime] = None) -> dict:
    folder = os.getenv("BACKUP_DIR")
    if not folder:
        return {"on": False, "last": None, "late": True, "note": "Set BACKUP_DIR to make a backup every day."}
    done = made(Path(folder))
    last = datetime.fromisoformat(json.loads((done[0] / MARK).read_text(encoding="utf-8"))["made"]) if done else None
    late = not last or (now or now_ist()) - last > timedelta(hours=36)
    return {"on": True, "last": last.isoformat() if last else None, "kept": len(done), "late": late, "note": "No backup in the last 36 hours." if late else ""}


def daily(now: Optional[datetime] = None) -> Optional[Path]:
    """Called every minute by the routines loop. Makes at most one backup a day, from 3 AM."""
    folder, now = os.getenv("BACKUP_DIR"), now or now_ist()
    if not folder or now.hour < 3:
        return None
    done = made(Path(folder))
    if done and done[0].name[:8] >= now.strftime("%Y%m%d"):
        return None
    return make(Path(folder), now)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    p = argparse.ArgumentParser(description="Back up or restore the app's data")
    p.add_argument("--to", type=Path, default=Path(os.getenv("BACKUP_DIR") or "data/backups"))
    p.add_argument("--restore", nargs=2, type=Path, metavar=("BACKUP", "EMPTY_FOLDER"))
    args = p.parse_args()
    if args.restore:
        print("Restored and checked:", ", ".join(restore(*args.restore)), "into", args.restore[1])
    else:
        print("Backup made and checked:", make(args.to))
