"""Today, messages that need a person, consent, lead learning and backups."""
import sqlite3
from datetime import timedelta

import httpx
import pytest

from app_whatsapp import server
from src import backup, campaigns, inbox, lead_fit, tenancy, today
from src.routines import run_due
from src.util import db, notify
from src.util.india import now_ist
from tests.test_agent import temp_db  # noqa: F401
from tests.test_multi_tenant import PLATFORM, add_broker, client, wa_message  # noqa: F401

PHONE = "919800004521"


@pytest.fixture
def shop(client, monkeypatch):
    tid, key = add_broker(client, "Sharma", whatsapp_phone_number_id="111", broker_whatsapp="+919811100001")
    monkeypatch.setattr(server, "_customer_turn", lambda t, thread, text, lead, to, mid: {"reply": "I'll check", "needs_human": True})
    return tid, key


def write(client, text, mid):
    client.post("/webhook", json=wa_message("111", PHONE, text, mid))


def test_urgent_message_skips_the_assistant_and_waits_for_the_owner(client, shop, monkeypatch):
    tid, key = shop
    _, other = add_broker(client, "Gupta")
    monkeypatch.setattr(server, "_customer_turn", lambda *a: pytest.fail("the assistant must not answer this"))
    write(client, "I shared my OTP 482913 with someone from your office", "m1")
    to_customer = [text for to, text in notify.sent_log if to == PHONE]
    assert "1930" in to_customer[0]
    assert any("Safety" in text and "482913" not in text for to, text in notify.sent_log if to == "+919811100001")
    chat, = client.get("/messages", headers=key).json()
    assert chat["urgent"] and chat["can_reply"] and "482913" not in str(chat)
    assert client.get("/messages", headers=other).json() == []
    body = {"thread_id": chat["thread_id"], "last_id": chat["last_id"], "text": "Calling you now"}
    assert client.post("/messages/reply", headers=other, json=body).status_code == 409
    assert client.get("/today", headers=key).json()["waiting"][0]["title"] == "Messages that can't wait"


def test_dashboard_test_chat_is_not_queued(client, shop):
    _, key = shop
    assert client.post("/chat", headers=key, json={"thread_id": "dash-ab", "message": "Worst service"}).json()["needs_human"]
    assert client.get("/messages", headers=key).json() == []


def test_a_reply_goes_once_and_never_blind(client, shop):
    tid, key = shop
    t = tenancy.get(tid)
    write(client, "is the terrace shared", "m1")
    first = inbox.conversations(t)[0]
    write(client, "and the lift?", "m2")
    sent = []
    ok = lambda to, text, t: sent.append(text) or ("sent", "wamid.1")
    with pytest.raises(inbox.Refused, match="written again"):
        inbox.reply(t, first["thread_id"], first["last_id"], "Yes", send=ok)
    chat = inbox.conversations(t)[0]
    with pytest.raises(inbox.Refused, match="OTP"):
        inbox.reply(t, chat["thread_id"], chat["last_id"], "Please send your OTP", send=ok)
    # the connection drops mid-send: marked to check, never sent again
    def dropped(*a):
        raise httpx.ReadTimeout("slow")
    assert inbox.reply(t, chat["thread_id"], chat["last_id"], "Private terrace", send=dropped) == {"outcome": "check"}
    with pytest.raises(inbox.Refused, match="may already"):
        inbox.reply(t, chat["thread_id"], chat["last_id"], "Private terrace", send=ok)
    assert not sent and inbox.conversations(t)[0]["uncertain"]
    inbox.close(t, chat["thread_id"], chat["last_id"])
    assert inbox.conversations(t) == []
    # a later message can be answered, and reopens if WhatsApp reports it never arrived
    write(client, "is parking covered", "m3")
    chat = inbox.conversations(t)[0]
    assert inbox.reply(t, chat["thread_id"], chat["last_id"], "Covered", send=ok) == {"outcome": "sent"}
    assert inbox.conversations(t) == []
    inbox.apply_status({"id": "wamid.1", "status": "failed"})
    assert inbox.conversations(t)[0]["topic"] == "Your reply was not delivered"


def test_no_reply_after_24_hours_or_an_opt_out(client, shop):
    t = tenancy.get(shop[0])
    write(client, "is the terrace shared", "m1")
    chat = inbox.conversations(t)[0]
    later = now_ist() + timedelta(hours=25)
    assert inbox.conversations(t, now_ist() + timedelta(hours=21))[0]["urgent"]
    with pytest.raises(inbox.Refused, match="24-hour"):
        inbox.reply(t, chat["thread_id"], chat["last_id"], "Yes", now=later, send=lambda *a: pytest.fail("sent"))
    write(client, "Worst service, stop messaging me", "m2")
    assert campaigns.is_opted_out(PHONE, t.id)
    chat = inbox.conversations(t)[0]
    assert chat["topic"] == "Complaint" and not chat["can_reply"]


def test_a_failed_reply_can_be_tried_again(client, shop):
    t = tenancy.get(shop[0])
    write(client, "is the terrace shared", "m1")
    chat = inbox.conversations(t)[0]
    with pytest.raises(inbox.Refused, match="isn't connected"):
        inbox.reply(t, chat["thread_id"], chat["last_id"], "Yes")
    assert inbox.reply(t, chat["thread_id"], chat["last_id"], "Yes", send=lambda *a: ("sent", ""))["outcome"] == "sent"


@pytest.mark.parametrize("result,expected", [(httpx.ConnectError("x"), "failed"), (httpx.ReadTimeout("x"), "unknown"), (400, "failed"), (503, "unknown"), (200, "sent")])
def test_delivery_outcomes(client, monkeypatch, result, expected):
    tid, _ = add_broker(client, "Shop", whatsapp_phone_number_id="1", whatsapp_token="t")
    def post(url, **kw):
        if isinstance(result, Exception):
            raise result
        return httpx.Response(result, json={"messages": [{"id": "w1"}]}, request=httpx.Request("POST", url))
    monkeypatch.setattr(notify.httpx, "post", post)
    assert notify.deliver_whatsapp(PHONE, "hi", tenancy.get(tid))[0] == expected


def test_learning_from_a_chat_export_needs_approval(client, shop):
    _, key = shop
    chat = ("12/11/26, 10:04 am - Rohan Mehta: What are your opening hours?\n12/11/26, 10:06 am - Sharma Office: We are open 10 to 8, Monday to Saturday.\n"
            "12/11/26, 10:07 am - Rohan Mehta: what is the price of A-201\n12/11/26, 10:09 am - Sharma Office: It is ₹80 lakh for you Rohan\n")
    assert client.post("/answers/learn", headers=key, json={"text": chat}).json()["senders"] == ["Rohan Mehta", "Sharma Office"]
    out = client.post("/answers/learn", headers=key, json={"text": chat, "us": "Sharma Office"}).json()
    assert out["added"] == 1
    row, = client.get("/answers", headers=key).json()
    assert row["question"] == "what are your opening hours" and not row["active"] and "Rohan" not in str(row)


# ---------- consent ----------
def test_campaign_consent_and_wording(client):
    tid, key = add_broker(client, "Sharma")
    csv = "name,phone,consent\nRohan,9800004521,yes\nPriya,9822233344,No\nAmit,9811122233,\n"
    res = client.post("/campaigns", headers=key, json={"name": "A", "template_name": "t", "csv": csv, "params": ["{name}"], "source_file": "a.csv",
                                                       "template_text": "Hi {{1}}, guaranteed returns on every flat"}).json()
    assert res["counts"]["queued"] == 1 and res["no_consent"] == 2 and res["consent_recorded"] and res["wording"]["verdict"] == "block"
    start = client.post(f"/campaigns/{res['id']}/start", headers=key)
    assert start.status_code == 409 and "Remove the promise" in start.json()["detail"]
    client.post("/opt-outs", headers=key, json={"phone": "9800004521"})
    campaigns.opt_in(PHONE, tid)
    history = client.get("/consent/9800004521", headers=key).json()
    assert not history["opted_out"] and [h["kind"] for h in history["history"]] == ["opt_in", "opt_out", "consent"]


# ---------- leads ----------
def test_leads_learn_the_owners_taste(client):
    tid, key = add_broker(client, "Sharma")
    for i in range(8):
        good = i % 2 == 0
        db.upsert_lead(f"{tid}:{i}", {"name": f"L{i}", "phone": "+919800004521" if i > 5 else None}, {"city": "Pune" if good else "Thane", "bhk": 3 if good else 1},
                       {"total": 50, "band": "Warm"}, tid)
    assert client.get("/leads", headers=key).json()[0]["fit"] is None
    for i in range(6):
        assert client.post(f"/leads/{tid}:{i}/outcome", headers=key, json={"outcome": "good" if i % 2 == 0 else "not_a_fit"}).is_success
    rows = {r["thread_id"][-1]: r for r in client.get("/leads", headers=key).json()}
    assert rows["6"]["fit"] > 0.8 > 0.2 > rows["7"]["fit"] and "in Pune" in rows["6"]["fit_reason"] and rows["6"]["other_chats"] == 1
    _, other = add_broker(client, "Gupta")
    assert client.post(f"/leads/{tid}:0/outcome", headers=other, json={"outcome": "won"}).status_code == 404


def test_shortlists_skip_leads_turned_down():
    db.upsert_lead("default:a", {"phone": "+919800004521"}, {"city": "Pune"}, {"total": 40, "band": "Cold"})
    ahead = (now_ist() + timedelta(days=9)).isoformat()
    assert len(db.nurture_candidates(ahead, ahead)) == 1
    lead_fit.mark("default", "default:a", "not_a_fit")
    assert db.nurture_candidates(ahead, ahead) == []


# ---------- today ----------
def test_today_says_what_it_could_not_read(client, monkeypatch):
    tid, key = add_broker(client, "Shop", business_type="garments")
    def down(*a):
        raise RuntimeError("down")
    monkeypatch.setattr(today.services, "call", down)
    assert client.get("/today", headers=key).json()["unread"] == []  # services not switched on: no task list to read yet
    monkeypatch.setenv("SERVICE_TOKEN", "s" * 32)
    data = client.get("/today", headers=key).json()
    assert data["unread"] == ["Tasks"] and data["waiting"] == []


def test_unusual_days_are_called_only_when_luck_is_unlikely():
    assert today.luck(20, 5) < 0.01 and today.luck(6, 5) > 0.01 and today.luck(0, 0) == 1


def test_morning_message_includes_what_waits(client, shop):
    write(client, "Worst service", "m1")
    out = run_due(force="morning_briefing", tenant=shop[0])
    assert out[0]["items"] == 1 and "Messages that can't wait" in notify.sent_log[-1][1]


# ---------- backup ----------
def test_backup_restores_only_into_an_empty_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "b"))
    db.upsert_lead("default:a", {"name": "Rohan"}, {}, {"total": 1, "band": "Cold"})
    now = now_ist().replace(hour=4)
    assert backup.status(now)["late"]
    made = backup.daily(now)
    assert made and backup.daily(now) is None and not backup.status(now)["late"] and backup.status(now + timedelta(days=2))["late"]
    backup.restore(made, tmp_path / "new")
    with sqlite3.connect(tmp_path / "new" / "app.db") as conn:
        assert conn.execute("SELECT name FROM leads").fetchall() == [("Rohan",)]
    conn.close()
    with pytest.raises(ValueError, match="isn't empty"):
        backup.restore(made, tmp_path / "new")
    (made / backup.MARK).unlink()
    with pytest.raises(ValueError, match="incomplete"):
        backup.restore(made, tmp_path / "other")


def test_old_backups_go_and_other_folders_stay(tmp_path):
    (tmp_path / "b" / "mine").mkdir(parents=True)
    for i in range(backup.KEEP + 2):
        backup.make(tmp_path / "b", now_ist() + timedelta(days=i))
    assert len(backup.made(tmp_path / "b")) == backup.KEEP and (tmp_path / "b" / "mine").exists()


def test_backup_status_needs_the_platform_key(client):
    _, key = add_broker(client, "Shop")
    assert client.get("/platform/backups", headers=key).status_code == 401
    assert client.get("/platform/backups", headers=PLATFORM).json()["on"] is False
