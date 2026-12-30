"""The owner's desk: Today, messages that need a person, lead decisions and payments."""
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from app_whatsapp.owner import Input
from src import inbox, lead_fit, payments, today

MAX_FILE = 2_000_000


class Conversation(Input):
    thread_id: str = Field(max_length=200)
    last_id: int  # the newest message the owner had on screen


class Reply(Conversation):
    text: str = Field(min_length=1, max_length=4096)


class PastChat(Input):
    text: str = Field(min_length=10, max_length=MAX_FILE)
    us: str = Field("", max_length=60)


class Outcome(Input):
    outcome: Literal["good", "won", "not_a_fit", ""]


class Invoice(Input):
    number: str = Field(min_length=1, max_length=40)
    customer: str = Field(min_length=2, max_length=120)
    phone: str = Field("", max_length=20)
    issued: date
    due: date
    amount: str = Field(max_length=20)


class File(Input):
    csv: str = Field(min_length=10, max_length=MAX_FILE)


class Paid(Input):
    amount: str = Field(max_length=20)
    day: date
    reference: str = Field("", max_length=80)


class Change(Input):
    action: Literal["dispute", "hold", "reopen", "promise", "cancel"]
    day: Optional[date] = None


class Reminder(Input):
    text: str = Field("", max_length=1500)


class Contacted(Input):
    how: Literal["whatsapp", "call"]


class Credit(Input):
    invoice: Optional[int] = None  # None sets the credit aside


class HowToPay(Input):
    how_to_pay: str = Field("", max_length=400)


def desk_routes(current_tenant):
    router = APIRouter()
    current = Depends(current_tenant)

    def ask(work, status=400):
        """Refusals from the modules are plain sentences the owner can act on."""
        try:
            return work()
        except ValueError as exc:
            raise HTTPException(status, str(exc))

    @router.get("/today")
    def brief(t=current):
        return today.brief(t)

    @router.get("/messages")
    def messages(t=current):
        return inbox.conversations(t)

    @router.post("/messages/reply")
    def reply(body: Reply, t=current):
        return ask(lambda: inbox.reply(t, body.thread_id, body.last_id, body.text), 409)

    @router.post("/messages/done")
    def done(body: Conversation, t=current):
        ask(lambda: inbox.close(t, body.thread_id, body.last_id), 409)
        return {"done": True}

    @router.post("/answers/learn")
    def learn(body: PastChat, t=current):
        return ask(lambda: inbox.learn_from_chat(t, body.text, body.us))

    @router.get("/leads/learning")
    def learning(t=current):
        return lead_fit.needed(t.id)

    @router.post("/leads/{thread_id}/outcome")
    def outcome(thread_id: str, body: Outcome, t=current):
        if not lead_fit.mark(t.id, thread_id, body.outcome):
            raise HTTPException(404, "No such lead")
        return {"outcome": body.outcome}

    @router.get("/payments")
    def overview(t=current):
        return payments.overview(t)

    @router.post("/payments/invoices")
    def invoice(body: Invoice, t=current):
        added = ask(lambda: payments.add_invoice(t.id, body.number, body.customer, body.phone, body.issued, body.due, payments.money(body.amount)))
        if not added:
            raise HTTPException(409, "That invoice is already here.")
        return {"added": 1}

    @router.post("/payments/invoices/import")
    def invoices(body: File, t=current):
        return ask(lambda: payments.import_invoices(t.id, body.csv))

    @router.post("/payments/invoices/{invoice_id}/paid")
    def paid(invoice_id: int, body: Paid, t=current):
        return {"id": ask(lambda: payments.record_payment(t.id, invoice_id, payments.money(body.amount), body.day, body.reference))}

    @router.post("/payments/invoices/{invoice_id}/change")
    def change(invoice_id: int, body: Change, t=current):
        ask(lambda: payments.change(t.id, invoice_id, body.action, body.day))
        return {"action": body.action}

    @router.post("/payments/invoices/{invoice_id}/reminder")
    def reminder(invoice_id: int, body: Reminder, t=current):
        return ask(lambda: payments.reminder(t, invoice_id, body.text), 409)

    @router.post("/payments/invoices/{invoice_id}/contacted")
    def contacted(invoice_id: int, body: Contacted, t=current):
        ask(lambda: payments.contacted(t.id, invoice_id, body.how))
        return {"contacted": body.how}

    @router.post("/payments/{payment_id}/undo")
    def undo(payment_id: int, t=current):
        ask(lambda: payments.undo_payment(t.id, payment_id), 409)
        return {"undone": payment_id}

    @router.post("/payments/bank")
    def bank(body: File, t=current):
        return ask(lambda: payments.import_bank(t.id, body.csv))

    @router.post("/payments/bank/{credit_id}")
    def credit(credit_id: int, body: Credit, t=current):
        ask(lambda: payments.settle_credit(t.id, credit_id, body.invoice), 409)
        return {"settled": credit_id}

    @router.post("/payments/settings")
    def how(body: HowToPay, t=current):
        payments.save_settings(t.id, body.how_to_pay)
        return {"saved": True}

    return router
