"""The process that starts the server and the Rust services."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import run
from app_whatsapp import server
from tests.test_agent import temp_db  # noqa: F401  (fixture)

ENV = {"PATH": "p", "PORT": "10000", "ADMIN_API_KEY": "admin", "SVC_LLM_URL": "http://m/v1", "SVC_LLM_MODEL": "qwen", "SVC_LLM_KEY": "llmkey",
       "LLM_MODEL": "openai:gpt-4o-mini", "OPENAI_API_KEY": "oai", "WHATSAPP_TOKEN": "wa", "SVC_STT_URL": "http://s", "SVC_EMBED_KEY": "ek",
       "TELEGRAM_BOT_TOKEN": "tg", "LISTEN": "0.0.0.0:1", "SVC_DATA_DIR": "/var/data/services"}


@pytest.fixture
def bins(tmp_path):
    for n in run.NAMES:
        run.program(tmp_path, n).write_bytes(b"")
    return tmp_path


@pytest.mark.parametrize("gone", ["SVC_LLM_URL", "SVC_LLM_MODEL", "ADMIN_API_KEY"])
def test_without_settings_the_server_runs_exactly_as_before(bins, gone):
    web, services = run.plan({k: v for k, v in ENV.items() if k != gone} | {"SERVICE_TOKEN": "s" * 40}, bins)
    assert services == [] and "SERVICE_TOKEN" not in web


def test_missing_programs_never_stop_the_server(tmp_path):
    web, services = run.plan(ENV, tmp_path)
    assert services == [] and "SERVICE_TOKEN" not in web


def test_each_service_gets_only_its_own_secrets(bins):
    web, services = run.plan(ENV, bins)
    by = {s.name: s.env for s in services}
    assert list(by) == ["knowledge", "work", "assistant"]
    tokens = {e["SERVICE_TOKEN"] for e in by.values()} | {web["SERVICE_TOKEN"]}
    assert len(tokens) == 1 and len(tokens.pop()) == 64
    for e in by.values():
        assert not {"OPENAI_API_KEY", "WHATSAPP_TOKEN", "LISTEN"} & set(e)
    assert not {"ADMIN_API_KEY", "TELEGRAM_BOT_TOKEN", "LLM_KEY"} & (set(by["knowledge"]) | set(by["work"]))
    assert by["assistant"]["LLM_MODEL"] == "qwen", "must not be the real-estate model's name"
    assert by["assistant"]["BACKEND_URL"] == "http://127.0.0.1:10000", "Render chooses the port"
    assert len({e["DATA"] for e in by.values()}) == 3 and all(Path(e["DATA"]).parent == Path("/var/data/services") for e in by.values())
    assert by["knowledge"]["EMBED_KEY"] == "ek" and by["assistant"]["STT_URL"] == "http://s"


def test_the_internal_token_is_new_on_every_start(bins):
    assert run.plan(ENV, bins)[0]["SERVICE_TOKEN"] != run.plan(ENV, bins)[0]["SERVICE_TOKEN"]


class Proc:
    def __init__(self):
        self.returncode = None

    def poll(self):
        return self.returncode


def test_a_crashing_service_is_restarted_more_and_more_slowly(monkeypatch):
    now, made = [0.0], []
    monkeypatch.setattr(run.subprocess, "Popen", lambda *a, **k: made.append(Proc()) or made[-1])
    s = run.Service(["x"], {}, "x", clock=lambda: now[0])
    gaps = []
    for _ in range(9):
        before = now[0]
        while len(made) == len(gaps):
            s.tick()
            now[0] += 0.5
            assert now[0] - before < 1000, "never restarted"
        gaps.append(now[0] - before)
        made[-1].returncode = 1
        s.tick()
    assert gaps[1] < gaps[2] < gaps[3] and max(gaps) <= 61
    s.due = 0
    s.tick()
    now[0] += run.STEADY + 1
    made[-1].returncode = 1
    s.tick()
    assert s.due - now[0] == 1.0, "a service that ran well starts again at once"


def test_a_program_that_cannot_start_does_not_raise():
    s = run.Service(["no-such-program-here"], {}, "x")
    s.tick()
    assert s.proc is None and s.due > 0


def test_the_service_health_page_is_for_the_platform_owner_only(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "k")
    c = TestClient(server.app)
    assert c.get("/platform/services").status_code == 401
    assert c.get("/platform/services", headers={"X-API-Key": "k"}).json() == {"enabled": False, "services": {}}
    monkeypatch.setenv("SERVICE_TOKEN", "s" * 40)
    for n in ("KNOWLEDGE", "WORK", "ASSISTANT"):
        monkeypatch.setenv(f"{n}_URL", "http://127.0.0.1:9")
    assert c.get("/platform/services", headers={"X-API-Key": "k"}).json()["services"] == {"knowledge": "down", "work": "down", "assistant": "down"}
