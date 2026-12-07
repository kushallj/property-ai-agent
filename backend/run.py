"""Starts the web server and, if a model for them is configured, the three Rust services beside it.

Everything runs in one container because the services only listen on this machine and share its disk.
The web server is what matters: a service that crashes is restarted and never takes the server down,
but if the web server stops, this exits so the host restarts everything.

The services read SVC_LLM_* (not LLM_*), because LLM_MODEL already names the real-estate model.
"""
from __future__ import annotations

import logging
import os
import secrets
import signal
import subprocess
import sys
import time
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
log = logging.getLogger("run")
NAMES = ("knowledge", "work", "assistant")
MODELS = {"knowledge": ("EMBED", "RERANK"), "work": (), "assistant": ("LLM", "STT")}
SYSTEM = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "SSL_CERT_FILE", "SSL_CERT_DIR", "TZ")
MAX_WAIT = 60.0
STEADY = 60.0  # a service up this long counts as healthy again


def why_off(env: dict, bin_dir: Path) -> str | None:
    missing = [k for k in ("SVC_LLM_URL", "SVC_LLM_MODEL", "ADMIN_API_KEY") if not env.get(k)]
    if missing:
        return "not set: " + ", ".join(missing)
    absent = [n for n in NAMES if not program(bin_dir, n).exists()]
    return "programs missing: " + ", ".join(absent) if absent else None


def program(bin_dir: Path, name: str) -> Path:
    return bin_dir / (name + (".exe" if os.name == "nt" else ""))


def child_env(name: str, env: dict, token: str) -> dict:
    """Only what this service needs, so a bug in one can't leak another's keys."""
    out = {k: env[k] for k in SYSTEM if k in env}
    out["SERVICE_TOKEN"] = token
    out["DATA"] = str(Path(env.get("SVC_DATA_DIR", "data")) / f"{name}.redb")
    for prefix in MODELS[name]:
        for part in ("URL", "MODEL", "KEY", "TIMEOUT", "REASONING"):
            if env.get(f"SVC_{prefix}_{part}"):
                out[f"{prefix}_{part}"] = env[f"SVC_{prefix}_{part}"]
    if name == "knowledge":
        # Photos: Cloudflare R2 if configured, else this server's disk, served at PUBLIC_URL/media/...
        out["PUBLIC_URL"] = (env.get("PUBLIC_URL") or env.get("RENDER_EXTERNAL_URL") or f"http://127.0.0.1:{env.get('PORT') or 8000}").rstrip("/")
        for k in ("R2_ACCOUNT_ID", "R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_PUBLIC_URL", "R2_ENDPOINT"):
            if env.get(k):
                out[k] = env[k]
    if name == "assistant":
        out["ADMIN_API_KEY"] = env["ADMIN_API_KEY"]
        out["BACKEND_URL"] = f"http://127.0.0.1:{env.get('PORT') or 8000}"
        if env.get("TELEGRAM_BOT_TOKEN"):
            out["TELEGRAM_BOT_TOKEN"] = env["TELEGRAM_BOT_TOKEN"]
        for k in ("GST_VERIFY_URL", "GST_VERIFY_KEY", "GST_VERIFY_HEADER"):  # optional GST portal checks
            if env.get(k):
                out[k] = env[k]
    return out


class Service:
    def __init__(self, cmd: list[str], env: dict, name: str, clock=time.monotonic):
        self.cmd, self.env, self.name, self.clock = cmd, env, name, clock
        self.proc: subprocess.Popen | None = None
        self.wait, self.started, self.due = 1.0, 0.0, 0.0

    def tick(self) -> None:
        now = self.clock()
        if self.proc is not None:
            if self.proc.poll() is None:
                return
            if now - self.started > STEADY:
                self.wait = 1.0
            log.error("%s stopped (code %s); restarting in %.0fs", self.name, self.proc.returncode, self.wait)
            self.proc, self.due, self.wait = None, now + self.wait, min(self.wait * 2, MAX_WAIT)
        if now >= self.due:
            try:
                self.proc, self.started = subprocess.Popen(self.cmd, env=self.env), now
            except OSError as exc:
                log.error("%s can't start: %s", self.name, exc)
                self.due, self.wait = now + self.wait, min(self.wait * 2, MAX_WAIT)

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            # the services finish cleanly on SIGINT
            self.proc.terminate() if os.name == "nt" else self.proc.send_signal(signal.SIGINT)


def plan(env: dict, bin_dir: Path) -> tuple[dict, list[Service]]:
    """The web server's environment and the services to run."""
    web = dict(env)
    reason = why_off(env, bin_dir)
    if reason:
        log.info("Business services are off (%s)", reason)
        web.pop("SERVICE_TOKEN", None)  # or the server would call services that aren't there
        return web, []
    token = secrets.token_hex(32)  # new each start, never stored, only used inside this container
    web["SERVICE_TOKEN"] = token
    for n, port in zip(NAMES, (8101, 8102, 8103)):
        web[f"{n.upper()}_URL"] = f"http://127.0.0.1:{port}"
    return web, [Service([str(program(bin_dir, n))], child_env(n, env, token), n) for n in NAMES]


def main() -> int:
    env = dict(os.environ)
    Path(env.get("SVC_DATA_DIR", "data")).mkdir(parents=True, exist_ok=True)
    web_env, services = plan(env, Path(env.get("SVC_BIN_DIR", "/usr/local/bin/biz")))
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    web = subprocess.Popen([sys.executable, "-m", "uvicorn", "app_whatsapp.server:app", "--host", env.get("WEB_HOST", "0.0.0.0"),
                            "--port", env.get("PORT") or "8000", "--workers", "1"], env=web_env)
    try:
        while not stopping and web.poll() is None:
            for s in services:
                s.tick()
            time.sleep(0.5)
    finally:
        web.terminate()  # first, so it stops taking messages while the services can still answer
        try:
            web.wait(15)
        except subprocess.TimeoutExpired:
            web.kill()
        for s in services:
            s.stop()
        for s in services:
            if s.proc:
                try:
                    s.proc.wait(5)
                except subprocess.TimeoutExpired:
                    s.proc.kill()
    return 0 if stopping else (web.returncode or 1)


if __name__ == "__main__":
    sys.exit(main())
