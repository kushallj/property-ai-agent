"""Fixes from the second review of the quick-start work."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app_whatsapp import server
from src import inbox, kapso, missed_calls, onboarding, team_office, telegram_bots, tenancy
from src.runner import TurnResult
from src.util import db, notify
from tests.test_agent import temp_db  # noqa: F401  (fixture)
from tests.test_onboarding import PLATFORM, FakeTelegram, kapso_post, setup_shop, tg


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "platform-secret")
    monkeypatch.setenv("PUBLIC_URL", "https://agents.example.in")
    for k in ("KAPSO_API_KEY", "OPENAI_API_KEY", "MISSED_CALL_TEMPLATE"):
        monkeypatch.delenv(k, raising=False)
    return TestClient(server.app)


@pytest.fixture
def manager(monkeypatch):
    monkeypatch.setenv("TELEGRAM_MANAGER_BOT_TOKEN", "999:manager")
    monkeypatch.setenv("TELEGRAM_MANAGER_BOT_USERNAME", "KushallAgentsBot")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret")
    fake = FakeTelegram()
    monkeypatch.setattr(telegram_bots.httpx, "post", fake.post)
    return fake


def test_the_setup_test_chat_never_alerts_the_owners_phone(client, temp_db):
    body, _ = setup_shop(client)
    notify.sent_log.clear()
    r = client.post(f"/platform/onboarding/{body['tenant']}/try", headers=PLATFORM, json={"message": "Worst service, I want a refund"})
    assert r.status_code == 200 and r.json()["needs_human"]
    assert not any(to != "broker (test chat, not sent)" for to, _ in notify.sent_log)
    assert inbox.conversations(tenancy.get(body["tenant"])) == []


def scan(code, user):
    return telegram_bots.on_manager_update({"message": {"text": f"/start ob-{code}", "chat": {"id": user, "type": "private"}, "from": {"id": user}}})


def made_bot(user, username, bot_id=None):
    return telegram_bots.on_manager_update({"managed_bot": {"user": {"id": user}, "bot": {"id": bot_id or user + 1000, "username": username}}})


def test_the_code_scanned_last_decides_which_business_gets_the_bot(client, temp_db, manager):
    a, _ = setup_shop(client)
    b, _ = setup_shop(client, text="Kanak Jewellers\nKarol Bagh, Delhi\nCall 9811099999")
    code_a = telegram_bots.links(tenancy.get(a["tenant"]))["start"].split("ob-")[1]
    code_b = telegram_bots.links(tenancy.get(b["tenant"]))["start"].split("ob-")[1]
    scan(code_b, 42)
    scan(code_a, 42)
    assert made_bot(42, "balaji_bot") == a["tenant"]
    assert not tenancy.get(b["tenant"]).telegram_bot_token


def test_someone_else_cannot_reuse_a_code_that_was_scanned(client, temp_db, manager):
    body, _ = setup_shop(client)
    t = tenancy.get(body["tenant"])
    code = telegram_bots.links(t)["start"].split("ob-")[1]
    scan(code, 42)
    scan(code, 66)  # a photo of the QR code, scanned by someone else
    assert "already used" in manager.calls[-1][2]["text"]
    assert made_bot(66, "not_theirs_bot") is None
    # a new code from the setup screen works, and the old one doesn't
    fresh = telegram_bots.links(t)["start"].split("ob-")[1]
    assert fresh != code and onboarding.by_telegram_code(code) is None
    scan(fresh, 42)
    assert made_bot(42, "balaji_bot") == t.id and onboarding.get(t.id)["telegram_code"] is None


def test_typing_a_meta_number_in_platform_takes_it_off_kapso(client, temp_db, monkeypatch):
    monkeypatch.setenv("KAPSO_API_KEY", "kapso-key")
    body, _ = setup_shop(client)
    tenancy.update(body["tenant"], whatsapp_phone_number_id="123456789", whatsapp_provider="kapso")
    r = client.post(f"/platform/tenants/{body['tenant']}", headers=PLATFORM, json={"whatsapp_phone_number_id": "5556667778", "whatsapp_token": "meta-tok"})
    t = tenancy.get(body["tenant"])
    assert r.status_code == 200 and not t.via_kapso and t.wa_token() == "meta-tok" and "graph.facebook.com" in t.wa_api("x")
    client.post(f"/platform/tenants/{body['tenant']}", headers=PLATFORM, json={"whatsapp_phone_number_id": ""})
    assert not tenancy.get(body["tenant"]).whatsapp_ready()  # cleared, so a Kapso link can connect a number again


@pytest.mark.parametrize("payload, missed", [
    ({}, True), ({"status": "no-answer"}, True), ({"CallStatus": "in-progress", "DialCallStatus": "no-answer"}, True),
    ({"CallStatus": "completed"}, False), ({"DIALSTATUS": "ANSWER"}, False), ({"status": "ringing"}, False),
    ({"event": "call.missed"}, True), ({"status": "BUSY"}, True), ({"event": "incoming_call"}, True), ({"status": "hangup"}, True),
    ({"DialCallStatus": "completed", "Status": "busy"}, False), ({"event": "call.answered"}, False), ({"event": "call.missed", "status": "completed"}, True),
    ({"status": "answered_by_agent"}, False), ({"status": "Not Connected"}, True), ({"status": "call_not_answer"}, True),
    ({"status": "answer_timeout"}, True), ({"CallStatus": "not-completed"}, True)])
def test_missed_or_answered_is_read_from_the_dialled_leg(payload, missed):
    assert missed_calls.was_missed(payload) is missed


def test_kapso_delivery_reports_reach_campaigns_and_the_inbox(client, temp_db, monkeypatch):
    monkeypatch.setenv("KAPSO_WEBHOOK_SECRET", "wh-secret")
    seen = []
    monkeypatch.setattr(server.campaigns, "apply_status", lambda s: seen.append(("campaign", s)))
    monkeypatch.setattr(inbox, "apply_status", lambda s: seen.append(("inbox", s)))
    failed = {"message": {"id": "wamid.9", "to": "919800004521", "kapso": {"status": "failed", "statuses": [
        {"id": "wamid.9", "status": "failed", "errors": [{"code": 131047, "title": "Re-engagement message"}]}]}},
        "phone_number_id": "123456789"}
    assert kapso_post(client, failed, event="whatsapp.message.failed", key="st-1").status_code == 200
    expected = {"id": "wamid.9", "status": "failed", "recipient_id": "919800004521", "errors": [{"code": 131047, "title": "Re-engagement message"}]}
    assert seen == [("campaign", expected), ("inbox", expected)]
    assert kapso.statuses("whatsapp.message.received", failed) == []


def test_telegram_customers_get_the_product_photos(client, temp_db, monkeypatch):
    t, _ = tenancy.create("Kanak Jewellers", business_type="jewellery", broker_whatsapp="+919811022334")
    t = tenancy.update(t.id, telegram_bot_token="55:bot", telegram_bot_username="kanak_bot")
    fake = FakeTelegram()
    monkeypatch.setattr(telegram_bots.httpx, "post", fake.post)
    update = {"message": {"text": "Payal photo?", "chat": {"id": 7, "type": "private"}, "from": {"id": 7, "first_name": "Asha"}}}
    telegram_bots.on_customer_update(t, update, lambda *a: {"reply": "Here they are", "media": [{"url": "https://x.in/p.jpg", "caption": "Payal 12g"}]})
    assert fake.calls[-1] == ("55:bot", "sendPhoto", {"chat_id": 7, "photo": "https://x.in/p.jpg", "caption": "Payal 12g"})

    def refuse(url, json=None, **kw):
        ok = not url.endswith("/sendPhoto")
        return httpx.Response(200, json={"ok": ok, "result": True, "description": "wrong file"})
    monkeypatch.setattr(telegram_bots.httpx, "post", refuse)
    notify.sent_log.clear()
    telegram_bots.on_customer_update(t, update, lambda *a: {"reply": "Here", "media": [{"url": "https://x.in/p.jpg", "caption": "Payal 12g"}]})
    assert "Payal 12g" in notify.sent_log[-1][1] and "@kanak_bot" in notify.sent_log[-1][1]


def test_an_owners_yes_with_no_reply_text_still_confirms(client, temp_db, monkeypatch):
    t, _ = tenancy.create("Singh Properties", business_type="real_estate", broker_whatsapp="+919811022334")
    db.add_approval("EF56", f"{t.id}:web-1", "Site visit", t.id)
    monkeypatch.setattr(server, "graph", lambda: None)
    monkeypatch.setattr(server, "resume", lambda *a, **kw: TurnResult(reply=None))
    notify.sent_log.clear()
    server.route_inbound(t.id, "919811022334", "YES EF56", None)
    assert notify.sent_log[-1] == ("919811022334", "Confirmed. Please tell the customer yourself.")


def test_construction_replies_show_on_the_reception_desk(client, temp_db):
    t, _ = tenancy.create("Mehta Cement", business_type="construction")
    t = tenancy.update(t.id, whatsapp_phone_number_id="4445556667", whatsapp_token="tok")
    server.handle_customer(t, f"{t.id}:web-1", "Cement rate?", {}, reply_to=None)
    desk = next(d for d in team_office.view(t)["desks"] if d["key"] == "reception")
    assert desk["today"] == 1  # it asked for details, so it also waits for the owner


def test_a_telegram_reply_that_may_have_gone_out_is_not_sent_twice(client, temp_db, monkeypatch):
    t, _ = tenancy.create("Kanak Jewellers", business_type="jewellery")
    t = tenancy.update(t.id, telegram_bot_token="55:bot")

    def down(*a, **kw):
        raise httpx.ReadTimeout("slow")
    monkeypatch.setattr(telegram_bots.httpx, "post", down)
    inbox.add(t, f"{t.id}:tg-88", "Where is my order?", {"name": "Asha"}, "Order", "x")
    chat = inbox.conversations(t)[0]
    assert inbox.reply(t, chat["thread_id"], chat["last_id"], "Coming today")["outcome"] == "check"
    again = inbox.conversations(t)[0]
    assert not again["can_reply"] and "may already have reached them" in again["blocked"]


def test_an_owner_whose_code_was_replaced_is_told_to_scan_again(client, temp_db, manager):
    body, _ = setup_shop(client)
    t = tenancy.get(body["tenant"])
    scan(telegram_bots.links(t)["start"].split("ob-")[1], 42)
    fresh = telegram_bots.links(t)["start"].split("ob-")[1]  # someone pressed the Telegram button again
    assert made_bot(42, "balaji_bot") is None and "tap the button again" in manager.calls[-1][2]["text"]
    scan(fresh, 42)
    assert made_bot(42, "balaji_bot_2", bot_id=2042) == t.id


def test_an_unmatched_bot_and_a_second_bot_are_explained_to_the_person(client, temp_db, manager):
    assert made_bot(5, "stray_bot") is None and "couldn't tell which business" in manager.calls[-1][2]["text"]
    body, _ = setup_shop(client)
    t = tenancy.get(body["tenant"])
    scan(telegram_bots.links(t)["start"].split("ob-")[1], 42)
    made_bot(42, "balaji_bot")
    scan(telegram_bots.links(t)["start"].split("ob-")[1], 42)
    assert "already has its Telegram bot: @balaji_bot" in manager.calls[-1][2]["text"]


def test_a_token_alone_doesnt_move_a_kapso_number_to_meta(client, temp_db, monkeypatch):
    monkeypatch.setenv("KAPSO_API_KEY", "kapso-key")
    body, _ = setup_shop(client)
    tenancy.update(body["tenant"], whatsapp_phone_number_id="123456789", whatsapp_provider="kapso")
    client.post(f"/platform/tenants/{body['tenant']}", headers=PLATFORM, json={"whatsapp_token": ""})
    assert tenancy.get(body["tenant"]).via_kapso


def test_telegram_webhooks_refuse_a_body_that_isnt_an_update(client, temp_db, monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret")
    monkeypatch.setenv("TELEGRAM_MANAGER_BOT_TOKEN", "999:manager")
    t, _ = tenancy.create("Kanak Jewellers", business_type="jewellery")
    tenancy.update(t.id, telegram_bot_token="55:bot")
    assert tg(client, "/telegram/manager", [], telegram_bots.manager_secret()).status_code == 400
    assert tg(client, f"/telegram/bot/{t.id}", [], telegram_bots._secret(t.id)).status_code == 400


def test_a_new_code_cuts_off_whoever_scanned_the_old_one(client, temp_db, manager):
    body, _ = setup_shop(client)
    t = tenancy.get(body["tenant"])
    scan(telegram_bots.links(t)["start"].split("ob-")[1], 66)  # someone else got there first
    telegram_bots.links(t)  # the owner asks for a new code
    assert made_bot(66, "not_theirs_bot") is None and not tenancy.get(t.id).telegram_bot_token
    assert "Scan the Telegram QR code" in manager.calls[-1][2]["text"]


def test_a_repeated_manager_update_is_handled_once(client, temp_db, manager, monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret")
    update = {"update_id": 501, "managed_bot": {"user": {"id": 5}, "bot": {"id": 9, "username": "stray_bot"}}}
    tg(client, "/telegram/manager", update, telegram_bots.manager_secret())
    tg(client, "/telegram/manager", update, telegram_bots.manager_secret())
    assert sum(1 for c in manager.calls if c[1] == "sendMessage") == 1


def test_an_old_onboarding_table_gets_the_new_column(temp_db):
    with db.connect() as conn:
        assert "telegram_code_by" in {r[1] for r in conn.execute("PRAGMA table_info(onboarding)")}
        conn.execute("ALTER TABLE onboarding DROP COLUMN telegram_code_by")
        db._migrate(conn)
        assert "telegram_code_by" in {r[1] for r in conn.execute("PRAGMA table_info(onboarding)")}


def test_test_chats_are_left_out_of_today(client, temp_db):
    t, key = tenancy.create("Singh Properties", business_type="real_estate")
    db.add_approval("GH78", f"{t.id}:dash-abc", "Site visit", t.id)
    waiting = client.get("/today", headers={"X-API-Key": key}).json()["waiting"]
    assert not any(w["title"] == "Visit requests to approve" for w in waiting)


def test_one_new_bot_told_twice_is_handled_once(client, temp_db, manager):
    body, _ = setup_shop(client)
    t = tenancy.get(body["tenant"])
    scan(telegram_bots.links(t)["start"].split("ob-")[1], 42)
    assert made_bot(42, "balaji_bot") == t.id
    service_message = {"message": {"from": {"id": 42}, "chat": {"id": 42, "type": "private"},
                                   "managed_bot_created": {"bot": {"id": 1042, "username": "balaji_bot"}}}}
    assert telegram_bots.on_manager_update(service_message) is None
    assert sum(1 for c in manager.calls if c[1] == "getManagedBotToken") == 1
    assert made_bot(5, "stray") is None and made_bot(5, "stray") is None
    assert sum(1 for c in manager.calls if "couldn't tell" in str(c[2].get("text"))) == 1


def test_test_chat_visits_are_not_counted_as_booked(client, temp_db):
    t, _ = tenancy.create("Singh Properties", business_type="real_estate")
    with db.connect() as conn:
        conn.execute("INSERT INTO appointments (thread_id, tenant_id, status, created_at) VALUES (?,?,?,?)",
                     (f"{t.id}:dash-x", t.id, "confirmed", team_office.now_ist().isoformat()))
    assert next(d for d in team_office.view(t)["desks"] if d["key"] == "visits")["today"] == 0


def test_the_morning_briefing_leaves_out_test_chats(client, temp_db):
    from src import routines
    t, _ = tenancy.create("Singh Properties", business_type="real_estate")
    db.add_approval("JK90", f"{t.id}:dash-abc", "Site visit", t.id)
    assert routines._briefing_check(team_office.now_ist(), tenancy.get(t.id)) == []
    db.add_approval("LM12", f"{t.id}:wa-919800004521", "Site visit", t.id)
    assert len(routines._briefing_check(team_office.now_ist(), tenancy.get(t.id))[0]["pending"]) == 1


def test_a_new_bot_is_retried_once_and_the_owner_is_told_if_it_still_fails(client, temp_db, manager, monkeypatch):
    monkeypatch.setattr(telegram_bots, "RETRY_SECONDS", 0)
    body, _ = setup_shop(client)
    t = tenancy.get(body["tenant"])
    scan(telegram_bots.links(t)["start"].split("ob-")[1], 42)
    real = manager.post
    failures = {"left": 1}

    def flaky(url, json=None, **kw):
        if url.endswith("/getManagedBotToken") and failures["left"]:
            failures["left"] -= 1
            raise httpx.ConnectTimeout("slow")
        return real(url, json=json, **kw)
    monkeypatch.setattr(telegram_bots.httpx, "post", flaky)
    assert made_bot(42, "balaji_bot") == t.id  # the retry worked

    other, _ = setup_shop(client, text="Kanak Jewellers\nKarol Bagh, Delhi\nCall 9811099999")
    scan(telegram_bots.links(tenancy.get(other["tenant"]))["start"].split("ob-")[1], 43)
    failures["left"] = 2
    assert made_bot(43, "kanak_bot") is None
    assert "Telegram didn't answer" in manager.calls[-1][2]["text"]


def test_the_telegram_qr_needs_the_servers_public_address(client, temp_db, manager, monkeypatch):
    body, _ = setup_shop(client)
    monkeypatch.setenv("PUBLIC_URL", "http://not-https.example")
    r = client.post(f"/platform/onboarding/{body['tenant']}/telegram-link", headers=PLATFORM)
    assert r.status_code == 503 and "PUBLIC_URL" in r.json()["detail"]


def test_a_refused_connect_is_not_retried_and_says_not_to_make_another_bot(client, temp_db, manager, monkeypatch):
    monkeypatch.setattr(telegram_bots, "RETRY_SECONDS", 0)
    body, _ = setup_shop(client)
    t = tenancy.get(body["tenant"])
    scan(telegram_bots.links(t)["start"].split("ob-")[1], 42)
    real, tries = manager.post, []

    def refuse(url, json=None, **kw):
        if url.endswith("/setWebhook"):
            tries.append(1)
            return httpx.Response(200, json={"ok": False, "description": "bad webhook"})
        return real(url, json=json, **kw)
    monkeypatch.setattr(telegram_bots.httpx, "post", refuse)
    assert made_bot(42, "balaji_bot") is None and len(tries) == 1
    assert "don't make another bot" in manager.calls[-1][2]["text"]


def test_telegram_busy_or_down_is_retried(client, temp_db, manager, monkeypatch):
    monkeypatch.setattr(telegram_bots, "RETRY_SECONDS", 0)
    body, _ = setup_shop(client)
    t = tenancy.get(body["tenant"])
    scan(telegram_bots.links(t)["start"].split("ob-")[1], 42)
    real, left = manager.post, {"n": 1}

    def busy(url, json=None, **kw):
        if url.endswith("/getManagedBotToken") and left["n"]:
            left["n"] -= 1
            return httpx.Response(429, json={"ok": False, "error_code": 429, "description": "Too Many Requests"})
        return real(url, json=json, **kw)
    monkeypatch.setattr(telegram_bots.httpx, "post", busy)
    assert made_bot(42, "balaji_bot") == t.id


def test_a_rate_limited_dashboard_reply_on_telegram_is_failed_not_in_doubt(client, temp_db, monkeypatch):
    t, _ = tenancy.create("Kanak Jewellers", business_type="jewellery")
    t = tenancy.update(t.id, telegram_bot_token="55:bot")
    monkeypatch.setattr(telegram_bots.httpx, "post", lambda url, json=None, **kw: httpx.Response(
        429, json={"ok": False, "error_code": 429, "description": "Too Many Requests", "parameters": {"retry_after": 5}}))
    assert telegram_bots.deliver(t, "88", "Hi") == ("failed", "Telegram refused the reply. Nothing was sent.")
    monkeypatch.setattr(telegram_bots.httpx, "post", lambda url, json=None, **kw: httpx.Response(404, text="<html>not found</html>"))
    with pytest.raises(telegram_bots.TelegramError) as err:
        telegram_bots.call("55:bot", "getMe")
    assert err.value.status == 400 and err.value.retry_after is None


def test_progress_shows_telegram_done_once_the_bot_is_saved(client, temp_db):
    body, _ = setup_shop(client)
    tenancy.update(body["tenant"], telegram_bot_token="55:bot")
    step = next(s for s in onboarding.progress(body["tenant"])["steps"] if s["step"] == "telegram")
    assert step["done_at"]


def test_a_bot_whose_step_wasnt_ticked_still_opens_the_office(client, temp_db):
    body, _ = setup_shop(client)
    tenancy.update(body["tenant"], telegram_bot_token="55:bot")  # as if ticking the step had failed
    record = onboarding.mark(body["tenant"], "test")
    assert record["live"] and next(s for s in record["steps"] if s["step"] == "telegram")["done_at"]


def test_an_answer_that_isnt_telegrams_is_treated_as_maybe_sent(client, temp_db, monkeypatch):
    t, _ = tenancy.create("Kanak Jewellers", business_type="jewellery")
    t = tenancy.update(t.id, telegram_bot_token="55:bot")
    monkeypatch.setattr(telegram_bots.httpx, "post", lambda url, json=None, **kw: httpx.Response(200, text="<html>proxy</html>"))
    assert telegram_bots.deliver(t, "88", "Hi") == ("unknown", "")


def test_a_missed_telegram_step_after_the_test_asks_for_one_more_try(client, temp_db):
    body, _ = setup_shop(client)
    onboarding.mark(body["tenant"], "test")  # tried before any channel
    tenancy.update(body["tenant"], telegram_bot_token="55:bot")  # connected, but the step wasn't ticked
    assert onboarding.progress(body["tenant"])["next"] == "test" and not onboarding.progress(body["tenant"])["live"]
    r = client.post(f"/platform/onboarding/{body['tenant']}/try", headers=PLATFORM, json={"message": "What are your timings?"})
    assert r.json()["progress"]["live"]
