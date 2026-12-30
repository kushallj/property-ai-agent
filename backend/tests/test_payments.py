from datetime import date, timedelta

import pytest

from src import campaigns, payments, tenancy
from tests.test_agent import temp_db  # noqa: F401
from tests.test_multi_tenant import add_broker, client  # noqa: F401

DAY = date(2026, 12, 20)
T = "default"


def owe(number="INV-0101", customer="Mehta Traders", phone="9800004521", due=DAY - timedelta(days=4), amount=50_000_00):
    assert payments.add_invoice(T, number, customer, phone, due - timedelta(days=30), due, amount)


def only():
    c, = payments.customers(T, DAY)
    return c


@pytest.mark.parametrize("late,stage", [(-3, "Coming up"), (0, "Due today"), (4, "First reminder"), (8, "Second reminder"), (16, "Firm reminder"), (31, "Call them")])
def test_stages(late, stage):
    owe(due=DAY - timedelta(days=late))
    if late in (8, 16):  # a customer we never wrote to gets a first reminder, however late they are
        assert only()["stage"] == "First reminder"
        payments.contacted(T, only()["id"], "whatsapp", DAY - timedelta(days=5))
    assert only()["stage"] == stage and only()["act"]


def test_every_draft_passes_its_own_checks():
    t = tenancy.get(T)
    payments.save_settings(T, "UPI: shop@okhdfc")
    owe()
    owe(number="INV-0102", due=DAY + timedelta(days=1))
    out = payments.reminder(t, only()["id"], today=DAY)
    assert "₹1,00,000 in total" in out["text"] and "shop@okhdfc" in out["text"] and out["link"].startswith("https://wa.me/919800004521?text=")


@pytest.mark.parametrize("text,why", [("Pay or we call the police", "police"), ("Pay ₹90,000 now", "doesn't match"),
                                      ("Pay to other@okaxis", "saved payment details"), ("Send your OTP", "OTP")])
def test_bad_reminders_are_refused(text, why):
    owe()
    with pytest.raises(ValueError, match=why):
        payments.reminder(tenancy.get(T), only()["id"], text, DAY)


def test_reminders_stop_for_promises_disputes_recent_contact_and_opt_outs():
    owe()
    i = only()["id"]
    payments.contacted(T, i, "whatsapp", DAY)
    assert only()["why"] == "Contacted today" and not only()["act"]
    assert payments.customers(T, DAY + timedelta(days=4))[0]["act"]
    payments.change(T, i, "dispute")
    assert not payments.customers(T, DAY + timedelta(days=9))[0]["act"]
    payments.change(T, i, "reopen")
    campaigns.opt_out("919800004521")
    with pytest.raises(ValueError, match="stop messaging"):
        payments.reminder(tenancy.get(T), i, today=DAY + timedelta(days=4))


def test_payments_never_exceed_what_is_owed_and_can_be_undone():
    owe()
    i = only()["id"]
    p = payments.record_payment(T, i, 50_000_00, DAY - timedelta(days=30))
    assert payments.customers(T, DAY) == []
    with pytest.raises(ValueError, match="still owed"):
        payments.record_payment(T, i, 1, DAY - timedelta(days=30))
    payments.undo_payment(T, p)
    assert only()["owed"] == 50_000_00


def test_import_reports_bad_rows_and_skips_repeats():
    text = "Sharma Textiles\nBill No,Party Name,Mobile,Bill Date,Due Date,Amount\nA-1001,Mehta,9800004521,01/12/2026,10/12/2026,\"1,20,000.50\"\nA-1002,Gupta,,01/12/2026,31/31/2026,500\n"
    out = payments.import_invoices(T, text, DAY)
    assert out["added"] == 1 and "Row 4" in out["problems"][0] and only()["owed"] == 120_000_50
    assert payments.import_invoices(T, text, DAY)["already_there"] == 1


def test_bank_credits_need_confirmation():
    owe()
    owe(number="INV-0202", customer="Gupta Stores", phone="", amount=7_000_00)
    text = ("Date,Narration,Debit,Credit\n18/12/2026,NEFT MEHTA inv 101,,50000\n18/12/2026,NEFT INV-0101 MEHTA,,50000\n18/12/2026,UPI GUPTA STORES,,7000\n"
            "18/12/2026,UPI SOMEONE,,123\n18/12/2026,RENT,9000,\n")
    assert payments.import_bank(T, text)["added"] == 4 and payments.import_bank(T, text)["added"] == 0
    credits = {c["text"]: c for c in payments.overview(tenancy.get(T), DAY)["credits"]}
    assert credits["NEFT INV-0101 MEHTA"]["level"] == "sure" and credits["UPI GUPTA STORES"]["level"] == "likely" and credits["UPI SOMEONE"]["level"] == "none"
    assert len(payments.customers(T, DAY)) == 2  # nothing recorded yet
    c = credits["NEFT INV-0101 MEHTA"]
    payments.settle_credit(T, c["id"], c["invoice"])
    assert only()["customer"] == "Gupta Stores"
    with pytest.raises(ValueError, match="already"):
        payments.settle_credit(T, c["id"], c["invoice"])


def test_payments_belong_to_one_business(client):
    _, a = add_broker(client, "Alpha", business_type="construction")
    _, b = add_broker(client, "Beta")
    body = {"number": "A-1001", "customer": "Mehta", "phone": "9800004521", "issued": "2026-11-01", "due": "2026-12-01", "amount": "5,000"}
    assert client.post("/payments/invoices", headers=a, json=body).is_success
    assert client.post("/payments/invoices", headers=a, json=body).status_code == 409
    i = client.get("/payments", headers=a).json()["customers"][0]["id"]
    assert client.get("/payments", headers=b).json()["customers"] == []
    for path, data in (("paid", {"amount": "10", "day": "2026-12-01"}), ("change", {"action": "cancel"}), ("contacted", {"how": "call"})):
        assert client.post(f"/payments/invoices/{i}/{path}", headers=b, json=data).status_code == 400
    assert client.post(f"/payments/invoices/{i}/reminder", headers=b, json={}).status_code == 409
