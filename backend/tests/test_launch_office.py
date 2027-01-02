"""Opening a shop's office in one meeting: what they said becomes a shop, the shop answers, the owner decides."""
import hashlib
import hmac
import json
from datetime import datetime, timedelta

import httpx
import pytest

from src import campaigns, channels, counter, kapso, missed_calls, office, onboarding, qr, setup_reader, telegram_bots, tenancy, words
from src.util import db, notify
from src.util.india import IST, now_ist
from tests.test_agent import temp_db  # noqa: F401  (fixture)
from tests.test_multi_tenant import PLATFORM, add_broker, client, wa_message  # noqa: F401  (client is a fixture)

HINDI = ("मेरी दुकान का नाम शर्मा किराना है, सदर बाज़ार, मेरठ में। आटा 40 रुपये किलो, चीनी 45 रुपये किलो, बासमती चावल 120 रुपये किलो, "
         "पनीर 400 रुपये किलो। सुबह 8 से रात 10 बजे तक, रविवार बंद। 500 से ऊपर डिलीवरी फ्री।")
HINGLISH = ("Meri dukaan ka naam Sharma Kirana hai. Sadar Bazaar, Meerut mein hai. Atta 40 rupaye kilo, chini 45 rupaye kilo, "
            "basmati chawal 120 rupaye kilo. Subah 8 se raat 10 baje tak, sunday band. 500 se upar home delivery free hai.")
ENGLISH = ("My shop is called Sharma Stores in Meerut. Atta is 40 rupees per kg, sugar 45 rupees per kg, basmati rice 120 rupees per kg. "
           "Open 8 am to 10 pm, closed on Sunday. Free delivery above 500 rupees.")
NOON = datetime(2026, 12, 30, 12, 0, tzinfo=IST)  # a Wednesday
ME, OTHER = "a" * 24, "b" * 24


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    for name in ("TELEGRAM_MANAGER_BOT_TOKEN", "TELEGRAM_MANAGER_BOT_USERNAME", "TELEGRAM_WEBHOOK_SECRET", "KAPSO_API_KEY", "KAPSO_WEBHOOK_SECRET",
                 "MISSED_CALL_TEMPLATE", "MISSED_CALL_SECRET", "PUBLIC_URL", "RENDER_EXTERNAL_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(telegram_bots, "_looked_up", {})
    monkeypatch.setattr(telegram_bots, "watch", None)


def launch(client, text=HINGLISH):
    shop = client.post("/platform/launch/read", headers=PLATFORM, json={"text": text}).json()
    opened = client.post("/platform/launch/open", headers=PLATFORM, json={k: shop[k] for k in ("name", "trade", "city", "phone", "items", "facts")})
    assert opened.status_code == 200, opened.text
    body = opened.json()
    return body["id"], {"X-API-Key": body["office"].split("#k=")[1]}, body["customer"]


def write(client, page, text, visitor=ME, after=0):
    r = client.post(f"{page}/say", json={"visitor": visitor, "text": text, "after": after})
    assert r.status_code == 200, r.text
    return r.json()["messages"][-1]["text"]


# ---------- what they said becomes a shop ----------
@pytest.mark.parametrize("text,name,items", [
    (HINDI, "शर्मा किराना", [("आटा", 40, "kg"), ("चीनी", 45, "kg"), ("बासमती चावल", 120, "kg"), ("पनीर", 400, "kg")]),
    (HINGLISH, "Sharma Kirana", [("Atta", 40, "kg"), ("Chini", 45, "kg"), ("Basmati chawal", 120, "kg")]),
    (ENGLISH, "Sharma Stores", [("Atta", 40, "kg"), ("Sugar", 45, "kg"), ("Basmati rice", 120, "kg")]),
])
def test_one_spoken_paragraph_is_enough(text, name, items):
    shop = setup_reader.read(text)
    assert shop["name"] == name and shop["trade"] == "grocery"
    assert [(i["name"], i["price"], i["unit"]) for i in shop["items"]] == items
    assert shop["facts"]["hours"] == "8 am to 10 pm, closed on Sunday"
    assert "delivery" in shop["facts"] and len(shop["gaps"]) <= 3


def test_hindi_number_words():
    for said, number in (("बयालीस", "42"), ("पच्चीस सौ", "2500"), ("अड़तीस रुपये", "38 रुपये"), ("teen sau pachas", "350"), ("paintalis rupaye", "45 rupaye"), ("निन्यानवे", "99"), ("do hazaar", "2000")):
        assert words.digits(said) == number, said
    assert words.digits("kar do") == "kar do" and words.digits("mere saath") == "mere saath"
    assert len(words._REST) == len(words._REST_HI) == 79


def test_an_empty_or_odd_paragraph_invents_nothing():
    for text in ("", "   ", "hello hello testing", "😀😀"):
        shop = setup_reader.read(text)
        assert shop["items"] == [] and shop["facts"] == {} and not shop["phone"]


def test_an_answer_to_a_question_is_kept():
    shop = setup_reader.read(HINGLISH, {"payment": "UPI aur cash"})
    assert shop["facts"]["payment"] == "UPI aur cash"
    assert "payment" not in [g["topic"] for g in shop["gaps"]]


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost:8000/platform", "http://169.254.169.254/latest", "http://10.0.0.5/", "http://[::1]/", "file:///etc/passwd", "ftp://example.com/"])
def test_a_website_address_cannot_reach_inside_the_server(url, monkeypatch):
    monkeypatch.setattr(httpx, "stream", lambda *a, **k: pytest.fail("it connected"))
    monkeypatch.setattr(httpx, "get", lambda *a, **k: pytest.fail("it connected"))
    with pytest.raises(ValueError):
        setup_reader.website(url)


# ---------- answers ----------
def reply(text, memory=None, now=NOON, shop=None, **change):
    shop = shop or setup_reader.read(HINGLISH)
    return counter.think({**shop, "assistant": "Riya", **change}, text, memory, now)


@pytest.mark.parametrize("text,has", [
    ("atta kitne ka hai?", "₹40"), ("आटा कितने का है?", "₹40"), ("How much is atta?", "₹40"), ("aata ka rate", "₹40"),
    ("kitne baje tak khula hai", "10"), ("do you deliver?", "500"), ("दुकान कहां है?", "Meerut"),
])
def test_it_answers_in_any_script(text, has):
    r = reply(text)
    assert has in r["reply"] and not r["ask"]


def test_it_replies_in_the_language_of_the_question():
    assert words.has(words.sound(reply("आटा कितने का है?")["reply"]), "kilo") or "प्रति" in reply("आटा कितने का है?")["reply"]
    assert reply("How much is atta?")["lang"] == "en" and reply("atta kitne ka hai")["lang"] == "hinglish" and reply("आटा कितने का है?")["lang"] == "hi"


def test_it_never_makes_up_an_answer():
    for text in ("return policy kya hai?", "GST bill milega?", "kesar hai kya?", "क्या सामान वापस होगा?"):
        r = reply(text)
        assert r["ask"] and "₹" not in r["reply"], text


def test_only_the_owner_gives_a_discount():
    r = reply("atta thoda kam karo")
    assert r["ask"]["kind"] == "discount" and "%" not in r["reply"]


def test_an_order_needs_a_yes_from_both_sides():
    first = reply("5 kg chawal aur 2 kilo chini")
    assert "₹690" in first["reply"] and not first["ask"]
    second = reply("haan", first["memory"])
    assert second["ask"]["kind"] == "order" and second["value"] == 690
    assert not reply("nahi rehne do", first["memory"])["ask"]


@pytest.mark.parametrize("text,what", [
    ("Can I book a haircut tomorrow at 5 pm?", "Haircut (₹300), tomorrow 5 pm"), ("kal shaam 5 baje haircut karwana hai", "Haircut (₹300), kal shaam 5 baje"),
    ("कल शाम 5 बजे हेयरकट करवाना है", "Haircut (₹300), कल शाम 5 बजे"),
])
def test_a_booking_keeps_the_time(text, what):
    shop = setup_reader.read("Our salon is Glow Studio in Indore, near Palasia square. Haircut 300 rupees, facial 800 rupees.")
    assert shop["facts"]["location"] == "near Palasia square, Indore" and shop["trade"] == "salon"
    r = reply(text, shop=shop)
    assert r["ask"]["kind"] == "booking" and r["ask"]["what"] == what and f"{what}." in r["reply"].replace("।", ".")


def test_an_address_after_the_city():
    assert setup_reader.read("दुकान इंदौर में पलासिया चौराहे के पास है")["facts"]["location"] == "पलासिया चौराहे के पास, इंदौर"
    assert setup_reader.read("Dukaan Indore mein Palasia chauraha ke paas hai")["facts"]["location"] == "Palasia chauraha ke paas, Indore"


def test_sold_out_and_holiday_are_told():
    shop = setup_reader.read(HINGLISH)
    shop["items"][1]["out"] = True
    assert "khatam" in reply("chini hai?", shop=shop)["reply"] and not reply("5 kg chini bhej do", shop=shop)["value"]
    assert reply("aaj khula hai?", shop={**shop, "closed_on": "2026-12-30"})["reply"] != reply("aaj khula hai?", shop=shop)["reply"]


def test_a_complaint_goes_to_the_owner():
    assert reply("aapne mujhe kharab saman diya, paise wapas karo, fraud ho")["ask"]["kind"] == "urgent"


# ---------- the whole meeting, over the real API ----------
def test_from_one_paragraph_to_a_confirmed_order(client):
    _, key, page = launch(client)
    assert "₹120" in write(client, page, "chawal kitne ka hai?")
    write(client, page, "10 kilo chawal bhej do")
    write(client, page, "98765 43210")
    state = client.get("/office/state", headers=key).json()
    order = next(a for a in state["asks"] if a["kind"] == "order")
    assert "1,200" in order["what"] or order["value"] == 1200
    assert client.post(f"/office/asks/{order['no']}", headers=key, json={"yes": True}).status_code == 200
    seen = client.get(f"{page}/new", params={"visitor": ME}).json()["messages"]
    assert seen[-1]["who"] != "customer" and len(seen) > 5
    assert client.get("/office/state", headers=key).json()["asks"] == []
    assert client.post(f"/office/asks/{order['no']}", headers=key, json={"yes": True}).status_code in (400, 404)  # once only


def test_one_answer_teaches_it_for_everyone(client):
    _, key, page = launch(client)
    write(client, page, "return ho jayega kya?")
    ask = client.get("/office/state", headers=key).json()["asks"][0]
    client.post(f"/office/asks/{ask['no']}", headers=key, json={"text": "3 din mein bill ke saath badal dete hain"})
    assert "3 din" in client.get(f"{page}/new", params={"visitor": ME}).json()["messages"][-1]["text"]
    assert "3 din" in write(client, page, "क्या सामान वापस होगा?", OTHER)
    assert client.get("/office/state", headers=key).json()["asks"] == []


@pytest.mark.parametrize("said,check", [
    ("atta 42 rupaye", lambda s: s["items"][0]["price"] == 42), ("आटा बयालीस रुपये", lambda s: s["items"][0]["price"] == 42),
    ("atta is 42 rupees now", lambda s: s["items"][0]["price"] == 42), ("chini khatam ho gayi", lambda s: s["items"][1]["out"]),
    ("चीनी खत्म", lambda s: s["items"][1]["out"]), ("sugar finished", lambda s: s["items"][1].get("out") or len(s["items"]) == 3),
    ("parking dukaan ke saamne hai", lambda s: "parking" in s["facts"]), ("delivery 5 km tak 50 rupaye", lambda s: "5 km" in s["facts"]["delivery"] and len(s["items"]) == 3),
])
def test_the_owner_runs_the_shop_by_talking(client, said, check):
    tid, key, _ = launch(client)
    r = client.post("/office/say", headers=key, json={"text": said})
    assert r.status_code == 200 and r.json()["text"]
    assert check(counter.shop(tid)["profile"])


def test_udhaar_by_voice_with_the_number_later(client):
    _, key, _ = launch(client)
    for said in ("Sita ke 1200 baaki", "रमेश के दो हजार बाकी 98111 22334"):
        assert client.post("/office/say", headers=key, json={"text": said}).json()["done"]
    rows = client.get("/office/state", headers=key).json()["owed"]["rows"]
    assert sorted((r["amount"], bool(r["link"])) for r in rows) == [(1200, False), (2000, True)]
    assert client.post("/office/say", headers=key, json={"text": "Sita 98222 33445"}).json()["done"]
    rows = client.get("/office/state", headers=key).json()["owed"]["rows"]
    assert all(r["link"].startswith("https://wa.me/91") for r in rows)
    client.post(f"/office/paid/{rows[0]['id']}", headers=key)
    assert len(client.get("/office/state", headers=key).json()["owed"]["rows"]) == 1


def test_practice_is_never_saved_or_sent(client):
    tid, key, _ = launch(client)
    notify.sent_log.clear()
    before = client.get("/office/state", headers=key).json()
    r = client.post("/office/practice", headers=key, json={"count": 50}).json()
    assert len(r["customers"]) == 50 and sum(r["tally"].values()) == 50
    after = client.get("/office/state", headers=key).json()
    assert (after["asks"], after["today"], after["last"]) == (before["asks"], before["today"], before["last"]) and not notify.sent_log


def test_the_report_counts_only_what_happened(client):
    _, key, page = launch(client)
    assert client.get("/office/report?lang=en", headers=key).json()["text"]
    write(client, page, "atta kitne ka hai?")
    assert "1 customer" in client.get("/office/report?lang=en", headers=key).json()["text"]


# ---------- who may see what ----------
def test_opening_a_shop_needs_the_platform_key(client):
    _, key, _ = launch(client)
    for path in ("read", "open"):
        assert client.post(f"/platform/launch/{path}", json={"name": "x", "text": "x"}).status_code == 401
        assert client.post(f"/platform/launch/{path}", headers=key, json={"name": "x", "text": "x"}).status_code == 401
    assert client.get("/office/state").status_code == 401


def test_two_shops_never_see_each_other(client):
    a, a_key, a_page = launch(client)
    b, b_key, b_page = launch(client, ENGLISH)
    write(client, a_page, "kesar hai kya?")
    ask = client.get("/office/state", headers=a_key).json()["asks"][0]
    other = client.get("/office/state", headers=b_key).json()
    assert other["asks"] == [] and other["shop"]["name"] == "Sharma Stores"
    assert client.post(f"/office/asks/{ask['no']}", headers=b_key, json={"text": "haan hai"}).status_code == 404
    assert client.get("/office/chat", headers=b_key, params={"thread_id": f"{a}:web-{ME}"}).json() in ([], {"messages": []})
    assert client.get(f"{b_page}/new", params={"visitor": ME}).json()["messages"] == []


def test_another_kind_of_business_has_no_office(client):
    _, key = add_broker(client, "Sharma Properties")
    assert client.get("/office/state", headers=key).status_code == 404


def test_the_customer_page_gives_nothing_away(client):
    tid, _, page = launch(client)
    info = client.get(f"{page}/info").text
    assert tid not in info and "bm_" not in info and "40" not in info
    assert client.get("/try/nosuchcode1/info").status_code == 404
    assert client.post(f"{page}/say", json={"visitor": "short", "text": "hi"}).status_code == 422
    assert client.post(f"{page}/say", json={"visitor": ME, "text": "x" * 501}).status_code == 422
    assert client.get("/office-files/office.html").status_code == 404 and client.get("/office-files/..%2f..%2fserver.py").status_code == 404


def test_one_visitor_cannot_flood_a_shop(client, monkeypatch):
    _, _, page = launch(client)
    codes = [client.post(f"{page}/say", json={"visitor": "f" * 24, "text": "hi"}).status_code for _ in range(18)]
    assert codes.count(200) == 15 and codes[-1] == 429


def test_customers_behind_the_hosts_proxy_are_counted_apart(client, monkeypatch):
    monkeypatch.setenv("PUBLIC_URL", "https://office.example.com")
    _, _, page = launch(client)
    for n in range(70):
        r = client.post(f"{page}/say", headers={"X-Forwarded-For": f"203.0.113.{n}, 10.0.0.1"}, json={"visitor": f"{n:024d}", "text": "hi"})
        assert r.status_code == 200, n


def test_a_paused_shop_stops_answering(client):
    tid, _, page = launch(client)
    tenancy.update(tid, status="paused")
    assert client.post(f"{page}/say", json={"visitor": ME, "text": "hi"}).status_code == 404


def test_the_owner_link_picture_refuses_the_platform_key(client):
    tid, key, _ = launch(client)
    assert client.get("/office/qr?what=office", headers=key).headers["content-type"].startswith("image/svg")
    assert client.get("/office/qr?what=office", headers={**PLATFORM, "X-Tenant-Id": tid}).status_code >= 400


def test_pages_open(client):
    for page in ("/launch", "/office", "/try/anycode1"):
        r = client.get(page)
        assert r.status_code == 200 and "http://" not in r.text.replace("http://www.w3.org", "") and r.headers["referrer-policy"] == "no-referrer"
    for name in ("kit.js", "floor.js", "office.js", "office.css"):
        assert client.get(f"/office-files/{name}").status_code == 200


def test_qr_sizes():
    for n in (10, 60, 110, 160, 190):
        m = qr.matrix("https://example.com/" + "a" * n)
        assert len(m) == len(m[0]) and (len(m) - 17) % 4 == 0
        assert [m[0][i] for i in range(7)] == [1] * 7 and [m[6][i] for i in range(7)] == [1] * 7


# ---------- Telegram ----------
MANAGER, SHOP_BOT = "1:manager-secret", "2:shop-secret"


class FakeTelegram:
    """Only the manager bot's token is set, as on a new server."""

    def __init__(self, monkeypatch, owner=555):
        self.calls, self.owner, self.updates = [], owner, 0
        monkeypatch.setenv("TELEGRAM_MANAGER_BOT_TOKEN", MANAGER)
        monkeypatch.setattr(httpx, "post", self.post)

    def post(self, url, json=None, timeout=None, **_):
        token, method = url.split("/bot")[1].split("/")
        self.calls.append((method, token, json))
        result = {"getMe": {"username": "office_bot", "can_manage_bots": False}, "getManagedBotToken": SHOP_BOT}.get(method, True)
        return httpx.Response(200, json={"ok": True, "result": result})

    def sent(self, token=MANAGER):
        return [c[2] for c in self.calls if c[0] == "sendMessage" and c[1] == token]

    def webhook(self, client, path, secret, update):
        self.updates += 1
        r = client.post(path, json={"update_id": self.updates, **update}, headers={"X-Telegram-Bot-Api-Secret-Token": secret})
        assert r.status_code == 200, r.text

    def manager(self, client, update):
        self.webhook(client, "/telegram/manager", telegram_bots.manager_secret(), update)

    def says(self, client, text, user=None, **more):
        user = user or self.owner
        self.manager(client, {"message": {"chat": {"id": user, "type": "private"}, "from": {"id": user}, "text": text, **more}})

    def customer(self, client, tid, text):
        self.webhook(client, f"/telegram/bot/{tid}", telegram_bots._secret(tid),
                     {"message": {"chat": {"id": 42, "type": "private"}, "from": {"id": 42, "first_name": "Asha"}, "text": text}})

    def makes_bot(self, client, user=None):
        self.manager(client, {"managed_bot": {"user": {"id": user or self.owner}, "bot": {"id": 9, "username": "sharma_bot"}}})


def linked(client, monkeypatch, owner=555):
    monkeypatch.setenv("PUBLIC_URL", "https://office.example.com")
    tid, key, page = launch(client)
    tg = FakeTelegram(monkeypatch, owner)
    url = client.post("/office/telegram", headers=key).json()["url"]
    tg.says(client, f"/start {url.split('start=')[1]}")
    return tid, key, page, tg, url


def test_telegram_in_two_taps(client, monkeypatch):
    tid, key, page, tg, url = linked(client, monkeypatch)
    assert url.startswith("https://t.me/office_bot?start=ob-") and len(url.split("start=")[1]) <= 64
    assert ("setMySettings", MANAGER, {"can_manage_bots": True}) in tg.calls
    button = tg.sent()[-1]["reply_markup"]["keyboard"][0][0]["request_managed_bot"]
    assert button["suggested_username"].endswith("bot") and len(button["suggested_username"]) <= 32 and "hisaab" in tg.sent()[-1]["text"]
    tg.makes_bot(client)
    state = client.get("/office/state", headers=key)
    assert state.json()["channels"]["telegram"] == {"ready": True, "owner": True, "bot": "sharma_bot"}
    assert "secret" not in state.text  # no token ever reaches a page
    assert any(e["kind"] == "connected" and "@sharma_bot" in e["text"] for e in state.json()["events"])
    hook = next(c[2] for c in tg.calls if c[:2] == ("setWebhook", SHOP_BOT))
    assert hook["url"] == f"https://office.example.com/telegram/bot/{tid}"
    assert client.post(f"/telegram/bot/{tid}", json={"update_id": 1}).status_code == 401
    assert onboarding.get(tid) and not onboarding.progress(tid)["live"]  # a shop never gets the other businesses' "office is open" message
    assert client.get("/platform/onboarding", headers=PLATFORM).json() == []


def test_a_telegram_link_expires_and_strangers_get_nothing(client, monkeypatch):
    monkeypatch.setenv("PUBLIC_URL", "https://office.example.com")
    tid, key, _ = launch(client)
    tg = FakeTelegram(monkeypatch, owner=777)
    code = client.post("/office/telegram", headers=key).json()["url"].split("start=")[1]
    onboarding.save(tid, telegram_code_until=(now_ist() - timedelta(minutes=1)).isoformat(timespec="seconds"))
    tg.says(client, f"/start {code}")
    assert "expired" in tg.sent()[-1]["text"]
    tg.says(client, "atta 1 rupaye")
    assert "scan the QR code" in tg.sent()[-1]["text"] and counter.shop(tid)["profile"]["items"][0]["price"] == 40
    assert not counter.shop(tid)["channels"].get("tg_owner")


def test_a_code_someone_scanned_works_for_nobody_else(client, monkeypatch):
    tid, key, _, tg, url = linked(client, monkeypatch)
    tg.says(client, f"/start {url.split('start=')[1]}", user=999)
    assert "already used" in tg.sent()[-1]["text"] and counter.shop(tid)["channels"]["tg_owner"] == 555
    tg.makes_bot(client, user=999)
    assert not tenancy.get(tid).telegram_bot_token


def test_the_owner_can_move_to_a_new_phone(client, monkeypatch):
    tid, key, _, tg, _ = linked(client, monkeypatch)
    tg.makes_bot(client)
    code = client.post("/office/telegram", headers=key).json()["url"].split("start=")[1]
    tg.says(client, f"/start {code}", user=556)
    assert "@sharma_bot" in tg.sent()[-1]["text"] and "reply_markup" not in tg.sent()[-1]  # no second bot
    assert counter.shop(tid)["channels"]["tg_owner"] == 556


def test_telegram_customer_and_owner(client, monkeypatch):
    tid, key, page, tg, _ = linked(client, monkeypatch)
    tg.makes_bot(client)
    tg.customer(client, tid, "/start")
    assert "Atta" in tg.sent(SHOP_BOT)[-1]["text"]  # the greeting names what the shop sells
    tg.customer(client, tid, "atta kitne ka hai?")
    assert "₹40" in tg.sent(SHOP_BOT)[-1]["text"]
    tg.customer(client, tid, "5 kg atta bhej do")
    ask = tg.sent()[-1]
    press = ask["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    tg.manager(client, {"callback_query": {"id": "1", "from": {"id": 999}, "data": press}})  # a stranger's press does nothing
    assert client.get("/office/state", headers=key).json()["asks"]
    tg.manager(client, {"callback_query": {"id": "2", "from": {"id": 555}, "data": press}})
    assert client.get("/office/state", headers=key).json()["asks"] == []
    tg.customer(client, tid, "return hoga kya?")
    question = tg.sent()[-1]["text"]
    tg.says(client, "3 din mein", reply_to_message={"text": question})
    assert "3 din" in tg.sent(SHOP_BOT)[-1]["text"]
    tg.says(client, "chini khatam")
    assert counter.shop(tid)["profile"]["items"][1]["out"]


def test_a_test_chat_never_writes_to_the_owner(client, monkeypatch):
    tid, key, _, tg, _ = linked(client, monkeypatch)
    n = len(tg.sent())
    from app_whatsapp.server import handle_customer
    handle_customer(tenancy.get(tid), f"{tid}:dash-1", "5 kg atta bhej do", {}, None)
    assert len(tg.sent()) == n


def test_on_a_laptop_the_office_asks_telegram_itself(client, monkeypatch):
    """No public address: the same shop, the same code, and the updates are fetched instead of received."""
    tid, key, _ = launch(client)
    tg, watched = FakeTelegram(monkeypatch), []
    assert client.post("/office/telegram", headers=key).status_code == 503  # nothing could reach the bot yet
    monkeypatch.setattr(telegram_bots, "watch", watched.append)
    assert client.get("/office/state", headers=key).json()["channels"]["telegram"]["ready"]
    code = client.post("/office/telegram", headers=key).json()["url"].split("start=")[1]
    channels.on_manager({"message": {"chat": {"id": 555, "type": "private"}, "from": {"id": 555}, "text": f"/start {code}"}})
    channels.on_manager({"managed_bot": {"user": {"id": 555}, "bot": {"id": 9, "username": "sharma_bot"}}})
    assert watched == [tid] and tenancy.get(tid).telegram_bot_token == SHOP_BOT and not any(c[0] == "setWebhook" for c in tg.calls)

    handled, rounds = [], iter([[{"update_id": 5}, {"update_id": 6}], [{"update_id": 6}]])

    def updates(token, method, body, wait):
        try:
            return next(rounds)
        except StopIteration:
            raise telegram_bots.TelegramError("gone", 400, code=401)
    monkeypatch.setattr(telegram_bots, "call", updates)
    monkeypatch.setattr(channels, "_stop", __import__("threading").Event())
    channels._poll(tid, SHOP_BOT, handled.append, ["message"], lambda: True)
    assert [u["update_id"] for u in handled] == [5, 6]  # each once, and it stops when the bot is deleted


def test_going_online_points_every_bot_at_the_server(client, monkeypatch):
    tid, key, _ = launch(client)
    tenancy.update(tid, telegram_bot_token=SHOP_BOT, telegram_bot_username="sharma_bot")  # made earlier, on the laptop
    tg = FakeTelegram(monkeypatch)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://office.onrender.com")
    monkeypatch.setattr(channels, "_stop", __import__("threading").Event())
    channels._arrange_webhooks()
    hooks = {c[1]: c[2] for c in tg.calls if c[0] == "setWebhook"}
    assert hooks[MANAGER]["url"] == "https://office.onrender.com/telegram/manager" and "callback_query" in hooks[MANAGER]["allowed_updates"]
    assert hooks[SHOP_BOT]["url"] == f"https://office.onrender.com/telegram/bot/{tid}"


def test_the_evening_report_goes_out_once(client, monkeypatch):
    _, _, _, tg, _ = linked(client, monkeypatch)
    monkeypatch.setattr(channels, "now_ist", lambda: datetime(2027, 1, 2, 20, 5, tzinfo=IST))
    n = len(tg.sent())
    channels.evening_reports()
    channels.evening_reports()
    assert len(tg.sent()) == n + 1


def test_a_telegram_failure_never_shows_the_token(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda url, **k: (_ for _ in ()).throw(httpx.ConnectError(f"failed {url}")))
    with pytest.raises(telegram_bots.TelegramError) as e:
        telegram_bots.call("1:very-secret", "getMe")
    assert "very-secret" not in str(e.value) and e.value.__suppress_context__


# ---------- WhatsApp through Kapso ----------
PID = "106540352242922"


class FakeKapso:
    def __init__(self, monkeypatch):
        self.calls, self.hooks_work, self.up = [], True, True
        monkeypatch.setenv("KAPSO_API_KEY", "kapso-secret")
        monkeypatch.setenv("PUBLIC_URL", "https://office.example.com")
        monkeypatch.setattr(httpx, "request", self.request)

    def request(self, method, url, headers=None, json=None, timeout=None):
        path = url.split("/platform/v1")[1]
        self.calls.append((method, path, json))
        assert headers["X-API-Key"] == "kapso-secret"
        number = {"phone_number_id": PID, "customer_id": "c1", "business_account_id": "77", "display_phone_number": "+91 98000 00001"}
        if not self.up or path.endswith("/webhooks") and not self.hooks_work:
            return httpx.Response(503, json={})
        data = {"/customers": {"id": "c1"}, "/customers/c1/setup_links": {"id": "l1", "url": "https://app.kapso.ai/setup/x"},
                "/whatsapp/phone_numbers?customer_id=c1": [number], f"/whatsapp/phone_numbers/{PID}": number}.get(path, {})
        return httpx.Response(200, json={"data": data})

    def hooks(self):
        return [c for c in self.calls if c[1].endswith("/webhooks")]


def on_kapso(client, monkeypatch):
    tid, key, _ = launch(client)
    fake = FakeKapso(monkeypatch)
    return tid, key, fake


def signed(client, body, event="whatsapp.message.received", secret=None):
    raw = json.dumps(body).encode()
    sign = hmac.new((secret or kapso.webhook_secret()).encode(), raw, hashlib.sha256).hexdigest()
    return client.post("/webhook/kapso", content=raw, headers={"X-Webhook-Signature": sign, "X-Webhook-Event": event, "Content-Type": "application/json"})


def incoming(text, mid, sender="919811122334", **more):
    return {"message": {"id": mid, "type": "text", "from": sender, "text": {"body": text}, **more}, "conversation": {"contact_name": "Asha"}, "phone_number_id": PID}


def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(httpx, "post", lambda url, json=None, headers=None, timeout=None: sent.append((url, headers, json)) or
                        httpx.Response(200, json={"messages": [{"id": f"m{len(sent)}"}]}, request=httpx.Request("POST", url)))
    return sent


def test_whatsapp_sign_up_and_first_message(client, monkeypatch):
    tid, key, fake = on_kapso(client, monkeypatch)
    assert client.post("/office/whatsapp", headers=key, json={"lang": "hi"}).json()["url"] == "https://app.kapso.ai/setup/x"
    link = fake.calls[1][2]["setup_link"]
    assert link["allowed_connection_types"] == ["coexistence"]  # the number must never leave the owner's phone
    # the owner closed Kapso's last page, so the office asks Kapso itself
    assert client.post("/office/whatsapp/check", headers=key).json() == {"connected": True}
    assert client.post("/office/whatsapp/check", headers=key).json() == {"connected": True}
    assert len(fake.hooks()) == 1
    hook = fake.hooks()[0][2]["whatsapp_webhook"]
    assert hook["url"] == "https://office.example.com/webhook/kapso" and "whatsapp.message.sent" in hook["events"]
    assert hook["secret_key"] == kapso.webhook_secret() and "kapso-secret" not in hook["secret_key"]
    assert client.get("/office/state", headers=key).json()["channels"]["whatsapp"]["number"] == "+91 98000 00001"
    sent = outbox(monkeypatch)
    message = incoming("atta kitne ka hai?", "k1")
    assert signed(client, message, secret="wrong").status_code == 401 and client.post("/webhook/kapso", json=message).status_code == 401
    assert client.post("/webhook", json=wa_message(PID, "919811122334", "atta kitne ka hai?", "k0")).status_code >= 400 and not sent  # no way round the signature
    assert signed(client, message).status_code == 200
    url, headers, payload = sent[-1]
    assert url == f"https://api.kapso.ai/meta/whatsapp/v24.0/{PID}/messages" and headers == {"X-API-Key": "kapso-secret"}
    assert "₹40" in payload["text"]["body"] and payload["to"] == "919811122334"
    signed(client, message)
    assert len(sent) == 1  # the same message twice is answered once
    assert "kapso-secret" not in client.get("/office/state", headers=key).text


def test_a_number_is_not_called_connected_until_its_messages_arrive(client, monkeypatch):
    tid, key, fake = on_kapso(client, monkeypatch)
    client.post("/office/whatsapp", headers=key, json={})
    fake.hooks_work = False
    assert client.post("/office/whatsapp/check", headers=key).status_code == 502
    assert not tenancy.get(tid).whatsapp_ready()
    event = {"phone_number_id": PID, "customer": {"id": "c1"}}
    assert signed(client, event, "whatsapp.phone_number.created").status_code == 503  # so Kapso sends it again
    fake.hooks_work, fake.up = True, False
    assert signed(client, event, "whatsapp.phone_number.created").status_code == 503  # Kapso down at the lookup is no reason to give up
    fake.up = True
    assert signed(client, event, "whatsapp.phone_number.created").status_code == 200 and tenancy.get(tid).whatsapp_ready()


def test_riya_stays_quiet_while_the_owner_types(client, monkeypatch):
    tid, key, _ = on_kapso(client, monkeypatch)
    client.post("/office/whatsapp", headers=key, json={})
    client.post("/office/whatsapp/check", headers=key)
    sent = outbox(monkeypatch)
    ours = {"message": {"id": "o1", "type": "text", "to": "919811199999", "kapso": {"origin": "cloud_api", "status": "sent"}}, "phone_number_id": PID}
    typed = {"message": {"id": "o2", "type": "text", "to": "919811122334", "kapso": {"origin": "business_app", "status": "sent"}}, "phone_number_id": PID}
    signed(client, ours, "whatsapp.message.sent")
    signed(client, typed, "whatsapp.message.sent")
    signed(client, incoming("atta kitne ka hai?", "k2"))
    signed(client, incoming("", "k3", type="image"))  # nor does a photo get "text messages only"
    assert not sent
    signed(client, incoming("atta kitne ka hai?", "k4", sender="919811199999"))  # our own replies don't count as the owner typing
    assert len(sent) == 1


def test_whatsapp_needs_a_public_address_and_a_key(client, monkeypatch):
    _, key, _ = launch(client)
    assert client.post("/office/whatsapp", headers=key, json={}).status_code == 503
    assert client.post("/office/telegram", headers=key).status_code == 503
    assert client.get("/office/state", headers=key).json()["channels"]["whatsapp"]["ready"] is False


# ---------- missed calls ----------
def missed(client, url, **payload):
    return client.post(url.split("example.com")[1], json=payload)


def test_a_missed_call_waits_in_the_office_until_it_is_answered(client, monkeypatch):
    tid, key, page, tg, _ = linked(client, monkeypatch)
    url = client.get("/office/state", headers=key).json()["calls"]["webhook"]
    assert url.startswith(f"https://office.example.com/missed-call/{tid}?token=")
    assert client.post(f"/missed-call/{tid}?token=wrong", json={"caller": "9811122334"}).status_code == 401
    assert missed(client, url, caller="9811122334").json()["outcome"] == "owner_only"
    told = tg.sent()[-1]["text"]
    assert "+919811122334" in told and "https://wa.me/919811122334?text=" in told and page.split("/")[-1] in told  # one tap, from the owner's own phone
    missed(client, url, caller="9811122334")  # they ring again
    assert tg.sent()[-1]["text"] == told and len([x for x in tg.sent() if "Missed call" in x["text"]]) == 1
    missed(client, url, caller="9811100000")
    calls = client.get("/office/state", headers=key).json()["calls"]
    assert calls["missed"] == 2 and [c["phone"] for c in calls["list"]] == ["+919811100000", "+919811122334"]
    assert any(e["kind"] == "missed" and e["desk"] == "calls" for e in client.get("/office/state", headers=key).json()["events"])
    assert "2 call chhoot gaye. 2 ko wapas call karna hai." in client.get("/office/report", headers=key).json()["text"]
    client.post(f"/office/missed/{calls['list'][0]['id']}/done", headers=key)
    assert [c["phone"] for c in client.get("/office/state", headers=key).json()["calls"]["list"]] == ["+919811122334"]
    _, other, _ = launch(client, ENGLISH)
    client.post(f"/office/missed/{calls['list'][1]['id']}/done", headers=other)  # another shop can't tick it off
    assert len(missed_calls.waiting(tenancy.get(tid))) == 1


def test_a_caller_who_wrote_today_is_answered_by_riya(client, monkeypatch):
    tid, key, fake = on_kapso(client, monkeypatch)
    client.post("/office/whatsapp", headers=key, json={})
    client.post("/office/whatsapp/check", headers=key)
    sent = outbox(monkeypatch)
    signed(client, incoming("आटा कितने का है?", "k9"))
    url = client.get("/office/state", headers=key).json()["calls"]["webhook"]
    assert missed(client, url, caller="9811122334").json()["outcome"] == "messaged"
    assert "आपका कॉल" in sent[-1][2]["text"]["body"] and sent[-1][2]["to"] == "919811122334"  # in the language they write in
    chat = client.get("/office/chat", headers=key, params={"thread_id": f"{tid}:wa-919811122334"}).json()
    assert "आपका कॉल" in chat[-1]["text"] and client.get("/office/state", headers=key).json()["calls"]["list"] == []


def test_someone_who_writes_after_calling_needs_no_call_back(client, monkeypatch):
    tid, key, fake = on_kapso(client, monkeypatch)
    client.post("/office/whatsapp", headers=key, json={})
    client.post("/office/whatsapp/check", headers=key)
    outbox(monkeypatch)
    missed_calls.handle(tenancy.get(tid), {"caller": "9811122334"}, now_ist() - timedelta(minutes=5))
    assert len(missed_calls.waiting(tenancy.get(tid))) == 1
    signed(client, incoming("atta kitne ka hai?", "k10"))
    assert missed_calls.waiting(tenancy.get(tid)) == []


def test_the_owner_adds_a_call_by_hand(client, monkeypatch):
    _, key, _ = launch(client)
    assert client.post("/office/missed", headers=key, json={"phone": "98111 22334"}).json()["outcome"] == "owner_only"
    row = client.get("/office/state", headers=key).json()["calls"]["list"][0]
    assert row["phone"] == "+919811122334" and "/try/" not in row["link"]  # a laptop's address is no use to a customer
    assert client.post("/office/missed", headers=key, json={"phone": "12345678"}).status_code == 400


def test_the_other_businesses_keep_their_team_view(client):
    _, key = add_broker(client, "Verma Realty")
    assert client.get("/office/data", headers=key).status_code == 200 and client.get("/team").status_code == 200
    _, shop_key, _ = launch(client)
    assert client.get("/office/data", headers=shop_key).status_code == 404
