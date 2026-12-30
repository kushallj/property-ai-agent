"""Quick start: read pasted text, create the business, connect WhatsApp (Kapso or by hand) and Telegram, test, go live."""
import hashlib
import hmac
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app_whatsapp import server
from src import business, kapso, onboarding, telegram_bots, tenancy
from src.util import db, notify
from tests.test_agent import temp_db  # noqa: F401  (fixture)

PLATFORM = {"X-API-Key": "platform-secret"}
SHOP = """Shree Balaji Fashions
Wholesale kurtis, sarees and suits
Shop No. 14, Gandhi Nagar Market, Delhi 110031
Call/WhatsApp: 98110 22334
Timings: 10 am to 8 pm, Sunday closed
GSTIN: 07ABCDE1234F1Z5
Cotton kurti - ₹450
Rayon kurti ₹380 per piece
Banarasi saree: Rs 2,200
UPI: shreebalaji@okaxis
Insta: @shreebalaji.fashions"""
HINDI = """सिंह प्रॉपर्टीज़
नोएडा सेक्टर 62 में 2 और 3 BHK फ्लैट
समय: सुबह 10 से शाम 7 बजे तक, मंगलवार बंद
फ़ोन 9876543210
2BHK Gaur City - 65 L
3BHK Supertech - 1.2 Cr"""


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "platform-secret")
    for k in ("KAPSO_API_KEY", "KAPSO_WEBHOOK_SECRET", "TELEGRAM_MANAGER_BOT_TOKEN", "TELEGRAM_MANAGER_BOT_USERNAME",
              "TELEGRAM_WEBHOOK_SECRET", "OPENAI_API_KEY", "MISSED_CALL_TEMPLATE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("PUBLIC_URL", "https://agents.example.in")
    return TestClient(server.app)


def setup_shop(client, text=SHOP, **extra):
    r = client.post("/platform/onboarding", headers=PLATFORM, json={"text": text, **extra})
    assert r.status_code == 200, r.text
    body = r.json()
    return body, {"X-API-Key": body["api_key"]}


# ---------- reading pasted text ----------
def test_reads_a_shop_profile_without_any_ai():
    p = onboarding.read_business(SHOP)
    assert p["name"] == "Shree Balaji Fashions" and p["trade"] == "garments"
    assert p["phones"] == ["+919811022334"] and p["gstin"] == "07ABCDE1234F1Z5"
    assert p["hours"] == "10:00 AM to 8:00 PM" and p["closed_on"] == ["Sunday"]
    assert p["city"] == "Delhi" and p["address"].startswith("Shop No. 14")
    assert p["upi"] == "shreebalaji@okaxis" and p["instagram"] == "shreebalaji.fashions"
    assert [(i["item"], i["price"]) for i in p["items"]] == [("Cotton kurti", 450), ("Rayon kurti", 380), ("Banarasi saree", 2200)]
    assert all(i["moq"] is None for i in p["items"])


def test_reads_hindi_and_lakhs_and_crores():
    p = onboarding.read_business(HINDI)
    assert p["trade"] == "real_estate" and p["language"] == "hi" and p["city"] == "Noida"
    assert p["hours"] == "10:00 AM to 7:00 PM" and p["closed_on"] == ["Tuesday"]
    assert [(i["item"], i["price"]) for i in p["items"]] == [("2BHK Gaur City", 6_500_000), ("3BHK Supertech", 12_000_000)]


def test_two_prices_on_one_line_and_ranges_are_not_prices():
    p = onboarding.read_business("Gupta Building Materials, near Raipur bypass\nCement OPC 53 ₹380/bag, TMT sariya Rs 62 per kg\nopen 9-7")
    assert p["name"] == "Gupta Building Materials" and p["trade"] == "construction"
    assert p["hours"] == "9:00 AM to 7:00 PM"
    assert [(i["item"], i["price"], i["unit"]) for i in p["items"]] == [("Cement OPC 53", 380, "bag"), ("TMT sariya", 62, "kg")]


def test_bhk_counts_are_not_opening_hours():
    assert onboarding.read_business("2-3 BHK flats in Baner")["hours"] is None


def test_starter_answers_are_found_by_the_normal_lookup(temp_db):
    p = onboarding.read_business(SHOP)
    answers = onboarding.starter_answers(p, "Shree Balaji Fashions")
    assert answers and all(business.reusable(q) for q in answers)
    assert "10:00 AM to 8:00 PM" in answers[business.normalize("What are your timings?")]
    assert "maps.google.com" in answers[business.normalize("Where are you located?")]


# ---------- the platform owner sets up a business ----------
def test_read_needs_the_platform_key_and_saves_nothing(client, temp_db):
    assert client.post("/platform/onboarding/read", json={"text": SHOP}).status_code == 401
    r = client.post("/platform/onboarding/read", headers=PLATFORM, json={"text": SHOP}).json()
    assert r["profile"]["trade"] == "garments" and [a["key"] for a in r["team"]][0] == "reception"
    assert r["answers"] >= 10
    assert [t.id for t in tenancy.list_all()] == ["default"]


def test_create_makes_a_working_account_in_one_call(client, temp_db):
    body, key = setup_shop(client)
    assert body["tenant"] == "shree-balaji-fashions" and body["answers_ready"] >= 10
    assert {s["step"] for s in body["steps"] if s["done_at"]} == {"profile", "team"}
    assert body["next"] == "whatsapp" and not body["live"]
    assert body["missed_call_webhook"].startswith("https://agents.example.in/missed-call/shree-balaji-fashions?token=")
    t = tenancy.get(body["tenant"])
    assert t.business_type == "garments" and t.broker_number() == "+919811022334"
    # the business's own key answers the usual questions straight away, with no AI call
    r = client.post("/chat", headers=key, json={"thread_id": "c1", "message": "What are your timings?"}).json()
    assert r["cached"] and "Sunday" in r["reply"]
    assert db.get_usage(t.id)["ai_turns"] == 0


def test_owner_number_is_stored_with_the_country_code(client, temp_db):
    body, _ = setup_shop(client, owner_whatsapp="98100 12345")
    assert tenancy.get(body["tenant"]).broker_whatsapp == "+919810012345"
    bad = client.post("/platform/onboarding", headers=PLATFORM, json={"text": SHOP, "owner_whatsapp": "12345"})
    assert bad.status_code == 400 and "number" in bad.json()["detail"]
    assert [t.id for t in tenancy.list_all()] == ["default", body["tenant"]]


def test_a_malformed_profile_from_the_page_is_cleaned_not_trusted(client, temp_db):
    profile = onboarding.read_business("Gupta Building Materials\nCement ₹380/bag min 100")
    profile["items"] += [{"price": 10, "moq": 5}, {"item": "Sand", "price": "lots"}, {"item": "Bricks", "price": 9, "moq": 1000}]
    profile["hours"] = {"evil": True}
    r = client.post("/platform/onboarding", headers=PLATFORM, json={"profile": profile, "trade": "construction"})
    assert r.status_code == 200, r.text
    rates = business.material_answers(r.json()["tenant"])
    assert set(rates) == {business.normalize("Cement"), business.normalize("Bricks")}
    assert r.json()["profile"]["hours"] is None


def test_saved_setup_answers_survive_a_catalogue_change(client, temp_db):
    body, key = setup_shop(client, text=HINDI)
    business.learn(body["tenant"], "What is the parking policy", {"reply": "Free parking"})
    with db.connect() as conn:
        conn.execute("UPDATE answers SET approved=1 WHERE question=?", (business.normalize("What is the parking policy"),))
    business.invalidate(body["tenant"])  # e.g. new listings uploaded
    assert business.lookup(body["tenant"], "kab khulte ho")  # hours and address don't depend on the listings
    assert business.lookup(body["tenant"], "What is the parking policy") is None


def test_steps_finishing_together_are_all_kept_and_the_office_opens_once(client, temp_db, monkeypatch):
    import threading
    body, _ = setup_shop(client)
    tid = body["tenant"]
    tenancy.update(tid, whatsapp_phone_number_id="1112223334", whatsapp_token="tok")
    monkeypatch.setattr(notify.httpx, "post", lambda url, **kw: httpx.Response(200, json={"messages": [{"id": "w"}]}, request=httpx.Request("POST", url)))
    notify.sent_log.clear()
    threads = [threading.Thread(target=onboarding.mark, args=(tid, s)) for s in ("whatsapp", "test", "telegram", "test", "whatsapp")]
    [th.start() for th in threads]
    [th.join() for th in threads]
    p = onboarding.progress(tid)
    assert p["live"] and {s["step"] for s in p["steps"] if s["done_at"]} == set(onboarding.STEPS)
    assert sum(1 for _, text in notify.sent_log if text.startswith("Your office is open!")) == 1


def test_create_refuses_without_a_name(client, temp_db):
    r = client.post("/platform/onboarding", headers=PLATFORM, json={"text": "98110 22334"})
    assert r.status_code == 400 and "name" in r.json()["detail"]


def test_construction_items_with_a_minimum_order_become_published_rates(client, temp_db):
    body, _ = setup_shop(client, text="Gupta Building Materials\nCement OPC 53 ₹380/bag min 100\nTMT sariya Rs 62 per kg")
    rates = business.material_answers(body["tenant"])
    assert rates[business.normalize("Cement OPC 53")].startswith("Cement OPC 53 · ₹380 per bag. Minimum order 100 bag")
    assert business.normalize("TMT sariya") not in rates  # no minimum order given, so the owner adds it in /admin


def test_wholesale_price_list_leaves_out_items_without_a_minimum_order():
    p = onboarding.read_business("Shree Fashions\nCotton kurti ₹450 MOQ 50\nRayon kurti ₹380")
    assert onboarding.items_csv(p, retail=False) == 'item,price,moq\n"Cotton kurti",450,50\n'
    assert onboarding.items_csv(p, retail=True) == 'item,price\n"Cotton kurti",450\n"Rayon kurti",380\n'


def test_try_then_connect_by_hand_goes_live_and_tells_the_owner(client, temp_db, monkeypatch):
    monkeypatch.setattr(notify.httpx, "post", lambda url, **kw: httpx.Response(200, json={"messages": [{"id": "w"}]}, request=httpx.Request("POST", url)))
    body, _ = setup_shop(client)
    tid = body["tenant"]
    r = client.post(f"/platform/onboarding/{tid}/try", headers=PLATFORM, json={"message": "kab khulte ho"}).json()
    assert r["cached"] and "10:00 AM" in r["reply"]
    assert r["progress"]["next"] == "whatsapp"
    # questions without a saved answer need the AI model, which isn't configured in tests
    r = client.post(f"/platform/onboarding/{tid}/try", headers=PLATFORM, json={"message": "Do you have green kurtis in XL?"}).json()
    assert r["reply"] is None and "AI model" in r["note"]
    bad = client.post(f"/platform/onboarding/{tid}/whatsapp-manual", headers=PLATFORM, json={"phone_number_id": "abc"})
    assert bad.status_code == 400
    done = client.post(f"/platform/onboarding/{tid}/whatsapp-manual", headers=PLATFORM,
                       json={"phone_number_id": "1112223334", "whatsapp_token": "tok"}).json()
    assert done["live"] and done["live_at"]
    assert any(to == "+919811022334" and text.startswith("Your office is open!") for to, text in notify.sent_log)
    assert "whatsapp_token" not in json.dumps(client.get(f"/platform/onboarding/{tid}", headers=PLATFORM).json())
    listed = client.get("/platform/onboarding", headers=PLATFORM).json()
    assert listed[0]["tenant"] == tid and listed[0]["live"]


def test_unknown_business_is_404(client, temp_db):
    assert client.get("/platform/onboarding/nobody", headers=PLATFORM).status_code == 404


# ---------- WhatsApp through Kapso ----------
class FakeKapso:
    def __init__(self, numbers=None):
        self.calls = []
        self.numbers = numbers or {}  # phone number id -> Kapso customer id

    def request(self, method, url, json=None, headers=None, timeout=None):
        self.calls.append((method, url, json, headers))
        if url.endswith("/customers"):
            return httpx.Response(201, json={"data": {"id": "cust-1"}})
        if url.endswith("/setup_links") and method == "POST":
            return httpx.Response(201, json={"data": {"id": "link-1", "url": "https://setup.kapso.ai/s/abc", "expires_at": "2027-01-29"}})
        if url.endswith("/setup_links"):
            return httpx.Response(200, json={"data": [{"id": "link-1", "status": "active", "whatsapp_setup_status": "pending"}]})
        if "/webhooks" in url:
            return httpx.Response(201, json={"data": {"id": "wh-1"}})
        if "/whatsapp/phone_numbers/" in url and method == "GET":
            pid = url.rsplit("/", 1)[1]
            if pid in self.numbers:
                return httpx.Response(200, json={"data": {"phone_number_id": pid, "customer_id": self.numbers[pid], "business_account_id": "555"}})
        return httpx.Response(404, json={})


def test_kapso_link_connects_the_number_and_replies_go_through_kapso(client, temp_db, monkeypatch):
    monkeypatch.setenv("KAPSO_API_KEY", "kapso-key")
    monkeypatch.setenv("KAPSO_WEBHOOK_SECRET", "wh-secret")
    fake = FakeKapso({"123456789": "cust-1", "222333444": "someone-else"})
    monkeypatch.setattr(kapso.httpx, "request", fake.request)
    body, _ = setup_shop(client, language="hi")
    tid = body["tenant"]
    link = client.post(f"/platform/onboarding/{tid}/whatsapp-link", headers=PLATFORM, json={"language": "hi"}).json()
    assert link["url"] == "https://setup.kapso.ai/s/abc" and link["qr"].startswith("<svg")
    sent_link = fake.calls[1][2]["setup_link"]
    assert sent_link["language"] == "hi" and sent_link["allowed_connection_types"] == ["coexistence", "dedicated"]
    assert sent_link["success_redirect_url"].startswith(f"https://agents.example.in/start/whatsapp-done?tenant={tid}&sig=")
    assert fake.calls[0][3]["X-API-Key"] == "kapso-key"
    assert client.get(f"/platform/onboarding/{tid}", headers=PLATFORM).json()["whatsapp_setup"]["status"] == "pending"

    # a forged return is refused
    forged = client.get("/start/whatsapp-done", params={"tenant": tid, "sig": "0" * 32, "phone_number_id": "999"})
    assert "valid" in forged.text and "connected" not in forged.text and not tenancy.get(tid).whatsapp_phone_number_id
    # a real link with someone else's number, or a number Kapso doesn't know, is refused too
    for pid in ("222333444", "999"):
        r = client.get("/start/whatsapp-done", params={"tenant": tid, "sig": kapso.sign(tid), "phone_number_id": pid})
        assert "Not connected" in r.text and not tenancy.get(tid).whatsapp_phone_number_id
    ok = client.get("/start/whatsapp-done", params={"tenant": tid, "sig": kapso.sign(tid), "phone_number_id": "123456789",
                                                    "business_account_id": "666", "display_phone_number": "+91 98110 22334"})
    assert "WhatsApp connected" in ok.text
    hooks = sum(1 for c in fake.calls if "/webhooks" in c[1])
    again = client.get("/start/whatsapp-done", params={"tenant": tid, "sig": kapso.sign(tid), "phone_number_id": "123456789"})
    assert "WhatsApp connected" in again.text and sum(1 for c in fake.calls if "/webhooks" in c[1]) == hooks  # a reload adds nothing
    later = client.get("/start/whatsapp-done", params={"tenant": tid, "sig": kapso.sign(tid), "phone_number_id": "222333444"})
    assert "already has a WhatsApp number" in later.text and tenancy.get(tid).whatsapp_phone_number_id == "123456789"
    t = tenancy.get(tid)
    assert t.via_kapso and t.whatsapp_phone_number_id == "123456789" and t.whatsapp_business_account_id == "555" and t.whatsapp_ready()
    hook = next(c for c in fake.calls if "/webhooks" in c[1])
    assert hook[1].endswith("/whatsapp/phone_numbers/123456789/webhooks")
    assert hook[2]["whatsapp_webhook"] == {"url": "https://agents.example.in/webhook/kapso", "events": ["whatsapp.message.received"],
                                           "secret_key": "wh-secret"}

    posted = []
    monkeypatch.setattr(notify.httpx, "post", lambda url, json=None, headers=None, timeout=None: posted.append((url, headers)) or
                        httpx.Response(200, json={"messages": [{"id": "wamid.x"}]}, request=httpx.Request("POST", url)))
    assert notify.send_whatsapp("+919800004521", "hi", t)
    assert posted[0][0] == "https://api.kapso.ai/meta/whatsapp/v24.0/123456789/messages"
    assert posted[0][1] == {"X-API-Key": "kapso-key"}


def test_kapso_setup_error_is_explained(client, temp_db, monkeypatch):
    body, _ = setup_shop(client)
    r = client.get("/start/whatsapp-done", params={"tenant": body["tenant"], "sig": kapso.sign(body["tenant"]), "error_code": "link_expired"})
    assert "expired" in r.text


def test_whatsapp_link_without_kapso_says_what_to_set(client, temp_db):
    body, _ = setup_shop(client)
    r = client.post(f"/platform/onboarding/{body['tenant']}/whatsapp-link", headers=PLATFORM, json={})
    assert r.status_code == 503 and "KAPSO_API_KEY" in r.json()["detail"]


def kapso_post(client, payload, secret="wh-secret", event="whatsapp.message.received", key="evt-1"):
    raw = json.dumps(payload).encode()
    sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post("/webhook/kapso", content=raw, headers={"X-Webhook-Signature": sig, "X-Webhook-Event": event,
                                                              "X-Idempotency-Key": key, "Content-Type": "application/json"})


def test_kapso_webhook_answers_customers_once(client, temp_db, monkeypatch):
    monkeypatch.setenv("KAPSO_API_KEY", "kapso-key")
    monkeypatch.setenv("KAPSO_WEBHOOK_SECRET", "wh-secret")
    body, _ = setup_shop(client)
    tenancy.update(body["tenant"], whatsapp_phone_number_id="123456789", whatsapp_provider="kapso")
    posted = []
    monkeypatch.setattr(notify.httpx, "post", lambda url, json=None, headers=None, timeout=None: posted.append(json) or
                        httpx.Response(200, json={"messages": [{"id": "wamid.out"}]}, request=httpx.Request("POST", url)))
    msg = {"message": {"id": "wamid.in1", "from": "919800004521", "type": "text", "text": {"body": "What are your timings?"}},
           "conversation": {"contact_name": "Asha", "phone_number_id": "123456789"}, "phone_number_id": "123456789"}
    assert client.post("/webhook/kapso", content=b"{}", headers={"X-Webhook-Signature": "bad"}).status_code == 401
    assert kapso_post(client, msg).json() == {"status": "ok"}
    assert posted[-1]["to"] == "919800004521" and "10:00 AM" in posted[-1]["text"]["body"]
    assert kapso_post(client, msg).json() == {"status": "repeat"}  # same idempotency key
    assert kapso_post(client, msg, key="evt-2").json() == {"status": "ok"}  # same message id, new key
    assert len(posted) == 1
    batch = {"type": "whatsapp.message.received", "batch": True, "data": [
        {**msg, "message": {**msg["message"], "id": "wamid.in2"}}, {**msg, "message": {**msg["message"], "id": "wamid.in3", "type": "image"}}]}
    kapso_post(client, batch, key="evt-3")
    assert len(posted) == 3 and any("text messages only" in p["text"]["body"] for p in posted)


def test_kapso_platform_event_connects_the_number(client, temp_db, monkeypatch):
    monkeypatch.setenv("KAPSO_API_KEY", "kapso-key")
    monkeypatch.setenv("KAPSO_WEBHOOK_SECRET", "wh-secret")
    monkeypatch.setattr(kapso.httpx, "request", FakeKapso({"777888999": "cust-9"}).request)
    body, _ = setup_shop(client)
    onboarding.save(body["tenant"], kapso_customer_id="cust-9")
    kapso_post(client, {"phone_number_id": "777888999", "customer": {"id": "cust-9"}, "project": {"id": "p"}},
               event="whatsapp.phone_number.created", key="evt-pn")
    t = tenancy.get(body["tenant"])
    assert t.whatsapp_phone_number_id == "777888999" and t.via_kapso
    assert onboarding.progress(t.id)["steps"][2]["done_at"]


# ---------- Telegram managed bots ----------
class FakeTelegram:
    def __init__(self):
        self.calls = []

    def post(self, url, json=None, headers=None, timeout=None):
        method = url.rsplit("/", 1)[-1]
        token = url.split("/bot", 1)[1].split("/", 1)[0]
        self.calls.append((token, method, json))
        result = {"getManagedBotToken": "123:managed-token"}.get(method, True)
        return httpx.Response(200, json={"ok": True, "result": result})


def tg(client, path, update, secret):
    return client.post(path, json=update, headers={"X-Telegram-Bot-Api-Secret-Token": secret})


def test_telegram_bot_in_two_taps(client, temp_db, monkeypatch):
    body, _ = setup_shop(client)
    tid = body["tenant"]
    assert client.post(f"/platform/onboarding/{tid}/telegram-link", headers=PLATFORM).status_code == 503
    monkeypatch.setenv("TELEGRAM_MANAGER_BOT_TOKEN", "999:manager")
    monkeypatch.setenv("TELEGRAM_MANAGER_BOT_USERNAME", "KushallAgentsBot")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret")
    fake = FakeTelegram()
    monkeypatch.setattr(telegram_bots.httpx, "post", fake.post)
    links = client.post(f"/platform/onboarding/{tid}/telegram-link", headers=PLATFORM).json()
    assert links["start"].startswith("https://t.me/KushallAgentsBot?start=ob-") and links["qr"].startswith("<svg")
    code = links["start"].split("ob-")[1]

    secret = telegram_bots.manager_secret()
    assert tg(client, "/telegram/manager", {}, "wrong").status_code == 401
    tg(client, "/telegram/manager", {"update_id": 1, "message": {"text": f"/start ob-{code}", "chat": {"id": 42, "type": "private"},
                                                                  "from": {"id": 42}}}, secret)
    button = fake.calls[-1][2]["reply_markup"]["keyboard"][0][0]["request_managed_bot"]
    assert button["suggested_username"] == "shree_balaji_fashions_bot" and button["suggested_name"] == "Shree Balaji Fashions"
    # the owner picked another username; the bot is still matched to them by who made it
    tg(client, "/telegram/manager", {"update_id": 2, "managed_bot": {"user": {"id": 42}, "bot": {"id": 5005, "username": "balaji_kurti_bot"}}}, secret)
    methods = [(tok, m) for tok, m, _ in fake.calls]
    assert ("999:manager", "getManagedBotToken") in methods and ("123:managed-token", "setWebhook") in methods
    hook = next(j for tok, m, j in fake.calls if m == "setWebhook")
    assert hook["url"] == f"https://agents.example.in/telegram/bot/{tid}"
    t = tenancy.get(tid)
    assert t.telegram_bot_token == "123:managed-token" and t.telegram_bot_username == "balaji_kurti_bot"
    assert onboarding.progress(tid)["telegram_connected"]

    # a customer writes to the new bot
    assert tg(client, f"/telegram/bot/{tid}", {"update_id": 7}, "wrong").status_code == 401
    upd = {"update_id": 8, "message": {"text": "What are your timings?", "chat": {"id": 77, "type": "private"}, "from": {"id": 77, "first_name": "Asha"}}}
    tg(client, f"/telegram/bot/{tid}", upd, hook["secret_token"])
    sent = fake.calls[-1]
    assert sent[0] == "123:managed-token" and sent[1] == "sendMessage" and sent[2]["chat_id"] == 77 and "10:00 AM" in sent[2]["text"]
    tg(client, f"/telegram/bot/{tid}", upd, hook["secret_token"])  # repeat delivery
    assert fake.calls[-1] == sent and sum(1 for c in fake.calls if c[1] == "sendMessage" and c[0] == "123:managed-token") == 1


def test_a_stranger_cannot_attach_a_bot_to_a_business_in_setup(client, temp_db, monkeypatch):
    monkeypatch.setenv("TELEGRAM_MANAGER_BOT_TOKEN", "999:manager")
    monkeypatch.setenv("TELEGRAM_MANAGER_BOT_USERNAME", "KushallAgentsBot")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret")
    fake = FakeTelegram()
    monkeypatch.setattr(telegram_bots.httpx, "post", fake.post)
    body, _ = setup_shop(client)
    # the bot even has the username we would have suggested, but its creator never scanned the business's code
    assert telegram_bots.on_manager_update({"managed_bot": {"user": {"id": 1}, "bot": {"id": 9, "username": "shree_balaji_fashions_bot"}}}) is None
    assert not tenancy.get(body["tenant"]).telegram_bot_token and not any(m == "getManagedBotToken" for _, m, _ in fake.calls)


def test_suggested_usernames_are_valid_for_telegram(temp_db):
    t = tenancy.Tenant(id="9-to-5-garments-and-sarees-wholesale-delhi", name="x")
    u = telegram_bots.suggested_username(t)
    assert u.endswith("_bot") and 5 <= len(u) <= 32 and u[0].isalpha()


# ---------- found by hand-testing the running app ----------
def test_a_hindi_name_still_gets_a_readable_account_id(client, temp_db):
    body, _ = setup_shop(client, text=HINDI)
    assert body["tenant"].endswith("-3210") and body["tenant"] != "broker"
    assert tenancy.get(body["tenant"]).name == "सिंह प्रॉपर्टीज़"


def test_a_project_line_is_not_taken_for_the_office_address():
    found = onboarding.read_business(HINDI)
    assert found["address"] is None and found["city"] == "Noida"
    labelled = onboarding.read_business("Sharma Realty\n2/3 BHK flats in Sector 62\nOffice: Shop 4, Sector 18 market, Noida 201301")
    assert labelled["address"] == "Shop 4, Sector 18 market, Noida 201301"
    assert onboarding.read_business("Sharma Realty\nOffice: 10am-7pm\nShop 4, Sector 18 market, Noida")["address"] == "Shop 4, Sector 18 market, Noida"


def test_the_hindi_half_of_the_timings_answer_is_in_hindi():
    found = onboarding.read_business(HINDI)
    hours = next(a for a in onboarding.starter_answers(found, found["name"]).values() if "10:00" in a)
    hindi = hours.split("हम", 1)[1]
    assert "से" in hindi and "मंगलवार" in hindi and " to " not in hindi and "Tuesday" not in hindi
