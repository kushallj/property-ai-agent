"""Owner actions for the shared business dashboard."""
import csv
import hashlib
import io
import threading
import time
from collections import defaultdict
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from src import business, compliance, services
from app_whatsapp import instagram
from src.instagram_caption.caption import analyse
from src.util import db

writers = defaultdict(threading.RLock)


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class Answer(Input):
    question: str = Field(min_length=1, max_length=160)
    answer: str = Field(default="", max_length=600)


class Research(Input):
    name: str = Field(min_length=1, max_length=90)
    query: str = Field(min_length=3, max_length=350)


class Caption(Input):
    caption: str = Field(min_length=1, max_length=2200)


class Draft(Caption):
    image: HttpUrl


class Product(Input):
    name: str = Field(min_length=1, max_length=100)
    price: int = Field(gt=0, le=10**12)
    moq: int | None = Field(None, gt=0, le=10**7)
    unit: str = Field("", max_length=40)
    revision: str
    listing_id: str = Field("", max_length=80)
    city: str = Field("", max_length=80)
    locality: str = Field("", max_length=100)
    bhk: int | None = Field(None, gt=0, le=100)
    carpet_sqft: int | None = Field(None, gt=0, le=10**7)
    possession: str = Field("", max_length=80)
    builder: str = Field("", max_length=100)
    rera_id: str = Field("", max_length=100)


def save_sheet(t, payload):
    with writers[t.id]:
        result = services.call("knowledge", "POST", f"/v1/{t.id}/docs", payload, timeout=300)
        if payload["id"] == "price-list":
            with db.connect() as conn:
                conn.execute("INSERT OR REPLACE INTO price_sheets VALUES(?,?)", (t.id, payload.get("csv")))
        business.invalidate(t.id)
        return result


def remove_sheet(t, doc_id):
    with writers[t.id]:
        result = services.call("knowledge", "DELETE", f"/v1/{t.id}/docs/{quote(doc_id, safe='')}")
        if doc_id == "price-list":
            with db.connect() as conn:
                conn.execute("DELETE FROM price_sheets WHERE tenant=?", (t.id,))
        business.invalidate(t.id)
        return result


def sheet(tenant, retail=False):
    """The editable price list. Retail shops (single pieces) need no moq column."""
    need = {"item", "price"} if retail else {"item", "price", "moq"}
    with db.connect() as conn:
        row = conn.execute("SELECT sheet FROM price_sheets WHERE tenant=?", (tenant,)).fetchone()
    if not row:
        # A shop may already have a catalogue that predates the editor.
        if services.call("knowledge", "GET", f"/v1/{tenant}/photos"):
            raise HTTPException(409, "Upload your current price list once below to enable editing.")
        return (["item", "price"] if retail else ["item", "price", "moq"]), []
    reader = csv.DictReader(io.StringIO((row[0] or "").lstrip("\ufeff")))
    columns = reader.fieldnames or []
    rows = list(reader)
    if not need.issubset(columns) or any(None in r or not r["item"] for r in rows):
        raise HTTPException(409, f"Use the CSV upload with {', '.join(sorted(need))} columns to enable editing.")
    return columns, rows


def revision(data):
    return hashlib.sha256(repr(data).encode()).hexdigest()


def catalogue(t):
    if t.business_type == "construction":
        with db.connect() as conn:
            items = [dict(r) for r in conn.execute(
                "SELECT name,price,moq,unit FROM materials WHERE tenant=? ORDER BY name", (t.id,))]
        return {"revision": revision(items), "items": items}
    if t.uses_services:
        columns, rows = sheet(t.id, t.retail)
        return {"revision": revision((columns, rows)), "items": [
            {"name": row["item"], "price": row["price"], "moq": row.get("moq")} for row in rows]}
    rows = db.list_listings(t.id)
    return {"revision": revision(rows), "items": [
        {**{key: row[key] for key in ("city", "locality", "bhk", "listing_id", "carpet_sqft", "builder", "rera_id")},
         "possession": "Ready to move" if row["ready_to_move"] else row["possession"],
         "name": row["project"], "price": row["price_inr"]} for row in rows]}


def update_product(t, body):
    with writers[t.id]:
        if t.business_type == "construction":
            if not body.unit or not body.moq:
                raise HTTPException(400, "Specify a unit and minimum quantity.")
            with db.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                if catalogue(t)["revision"] != body.revision:
                    raise HTTPException(409, "Reload the latest materials before saving.")
                conn.execute("INSERT OR REPLACE INTO materials VALUES(?,?,?,?,?)",
                             (t.id, body.name, body.price, body.moq, body.unit))
                conn.execute(f"UPDATE answers SET approved=0 WHERE {business.CATALOGUE_ANSWERS}", (t.id,))
        elif t.uses_services:
            columns, rows = sheet(t.id, t.retail)
            if body.revision != revision((columns, rows)):
                raise HTTPException(409, "Your catalogue changed. Reload and review before saving.")
            if not body.moq and not t.retail:
                raise HTTPException(400, "Enter a minimum order.")
            matches = [r for r in rows if business.normalize(r["item"]) == business.normalize(body.name)]
            if len(matches) > 1:
                raise HTTPException(409, "Multiple rows match. Edit the variants in your CSV.")
            if not matches:
                rows.append({"item": body.name})
            row = matches[0] if matches else rows[-1]
            row["price"] = str(body.price)
            if "moq" in columns and body.moq:
                row["moq"] = str(body.moq)
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
            save_sheet(t, {"id": "price-list", "title": "Price list", "csv": buf.getvalue()})
        else:
            if not all([body.listing_id, body.city, body.locality, body.bhk, body.carpet_sqft, body.possession]):
                raise HTTPException(400, "Enter the listing ID, location, bedrooms, carpet area and possession.")
            with db.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                if catalogue(t)["revision"] != body.revision:
                    raise HTTPException(409, "Your listings changed. Reload and review before saving.")
                conn.execute("""INSERT INTO inventory(tenant_id,listing_id,project,city,locality,bhk,price_inr,
                    carpet_sqft,possession,ready_to_move,builder,rera_id,amenities,highlight,state)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?, '', '', '') ON CONFLICT(tenant_id,listing_id) DO UPDATE SET
                    project=excluded.project,city=excluded.city,locality=excluded.locality,
                    bhk=excluded.bhk,price_inr=excluded.price_inr,carpet_sqft=excluded.carpet_sqft,
                    possession=excluded.possession,ready_to_move=excluded.ready_to_move,
                    builder=excluded.builder,rera_id=excluded.rera_id""",
                    (t.id, body.listing_id, body.name, body.city, body.locality, body.bhk, body.price,
                     body.carpet_sqft, body.possession, int(body.possession.lower() in ("ready", "ready to move")),
                     body.builder or "To confirm", body.rera_id or "To confirm"))
                conn.execute(f"UPDATE answers SET approved=0 WHERE {business.CATALOGUE_ANSWERS}", (t.id,))
    return {"saved": body.name}


def owner_routes(current_tenant):
    router = APIRouter()
    current = Depends(current_tenant)

    @router.get("/catalogue")
    def items(t=current):
        return catalogue(t)

    @router.post("/catalogue")
    def edit(body: Product, t=current):
        return update_product(t, body)

    @router.get("/answers")
    def answers(t=current):
        with db.connect() as conn:
            return [dict(row) for row in conn.execute("""SELECT question, answer, hits, seen,
                approved AND updated > ? AS active FROM answers WHERE tenant=?
                ORDER BY active,seen DESC,hits DESC""", (int(time.time()) - 30 * 86400, t.id))]

    @router.post("/answers")
    def approve(body: Answer, t=current):
        question = business.normalize(body.question)
        with db.connect() as conn:
            if not body.answer:
                conn.execute("DELETE FROM answers WHERE tenant=? AND question=?", (t.id, question))
                return {"removed": True}
            if not business.reusable(question):
                raise HTTPException(400, "Use a general question such as ‘What are your opening hours?’ Keep prices, personal details and orders out of saved replies.")
            if wrong := compliance.blocked(body.answer, t.business_type):
                raise HTTPException(400, wrong)
            conn.execute("""INSERT INTO answers(tenant,question,answer,approved,updated) VALUES(?,?,?,1,?)
                ON CONFLICT(tenant,question) DO UPDATE SET answer=excluded.answer,approved=1,updated=excluded.updated""",
                (t.id, question, body.answer, int(time.time())))
        return {"approved": True}

    @router.get("/research")
    def lists(t=current):
        with db.connect() as conn:
            return [dict(row) for row in conn.execute("""SELECT l.*,count(p.url) AS total FROM prospect_lists l
                LEFT JOIN prospects p ON p.list_id=l.id WHERE tenant=? GROUP BY l.id ORDER BY updated DESC""", (t.id,))]

    @router.post("/research")
    def search(body: Research, t=current):
        return business.research(t.id, body.name, body.query)

    @router.get("/research/{list_id}/sources")
    def sources(list_id: int, t=current):
        with db.connect() as conn:
            return [dict(row) for row in conn.execute("""SELECT p.url,p.title,p.snippet FROM prospects p
                JOIN prospect_lists l ON l.id=p.list_id WHERE l.tenant=? AND l.id=?
                ORDER BY p.found DESC,p.url LIMIT 30""", (t.id, list_id))]

    @router.get("/research/{list_id}/export.csv")
    def export(list_id: int, t=current):
        return Response("\ufeff" + business.export(t.id, list_id), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="research-{list_id}.csv"'})

    @router.post("/research/{list_id}/daily")
    def daily(list_id: int, enabled: bool, t=current):
        with db.connect() as conn:
            changed = conn.execute("""UPDATE prospect_lists SET next_search=?, failures=0
                WHERE id=? AND tenant=?""", (int(time.time()) + 86400 if enabled else None, list_id, t.id))
            if not changed.rowcount:
                raise HTTPException(404, "Research list not found.")
        return {"daily": enabled}

    @router.get("/instagram")
    def drafts(t=current):
        with db.connect() as conn:
            rows = conn.execute("SELECT * FROM social_drafts WHERE tenant=? ORDER BY id DESC LIMIT 50", (t.id,))
            inbox = conn.execute("""SELECT message,reply,state,received FROM instagram_inbox
                WHERE tenant=? ORDER BY received DESC LIMIT 30""", (t.id,))
            return {"connected": bool(business.social_config(t.id)), "drafts": [dict(row) for row in rows],
                    "inbox": [dict(row) for row in inbox],
                    "receiving": any(c.get("tenant") == t.id for c in instagram.accounts().values())}

    @router.post("/instagram/check")
    def review(body: Caption, t=current):
        report = analyse(body.caption)
        report["checks"] += [{"check": f["title"], "status": "FAIL" if f["severity"] == "block" else "WARN", "detail": f"{f['title']}. {f['fix']}"}
                             for f in compliance.check(body.caption, t.business_type, "ad")["findings"]]
        return report

    @router.post("/instagram")
    def create(body: Draft, t=current):
        if body.image.scheme != "https" or body.image.username or body.image.password:
            raise HTTPException(400, "Use a public HTTPS photo link.")
        if wrong := compliance.blocked(body.caption, t.business_type, "ad"):
            raise HTTPException(400, wrong)
        with db.connect() as conn:
            conn.execute("""INSERT OR IGNORE INTO social_drafts(tenant,caption,image,state,created)
                VALUES(?,?,?,'local',?)""", (t.id, body.caption, str(body.image), int(time.time())))
            return dict(conn.execute("SELECT id,state FROM social_drafts WHERE tenant=? AND caption=? AND image=?",
                                     (t.id, body.caption, str(body.image))).fetchone())

    @router.post("/instagram/{draft_id}/postiz")
    def sync(draft_id: int, t=current):
        return business.send_draft(t.id, draft_id)

    return router
