"""Tenant-owned FAQ, research lists and Instagram draft delivery."""
import csv
import io
import json
import logging
import os
import random
import re
import time
import threading
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import httpx
from fastapi import HTTPException

from src.util import db


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split()).rstrip(" ?？!")


def reusable(text):
    # Only standalone general questions. Never learn a buyer's contact or transactional data.
    return (6 <= len(text) <= 160 and not re.search(r"[\d@:/\\]|www\.|https?|\b(my|mine|me|i|you owe|"
            r"refund|booking|appointment|order|invoice|payment|password|phone|gstin|otp|address of|"
            r"today|tomorrow|available|stock|price|rate|delivery status|mera|meri|aaj|kal)\b|मेरा|मेरी|रेट|कीमत|आज|कल", text)
            and bool(re.search(r"^(what|when|where|which|how|can|do|does|is|are|kya|क्या|कहाँ|कैसे)\s|"
                               r"\b(timing|hours|timings|policy|parking|returns|khulte|delivery|open)\b|समय", text)))


def material_answers(tenant):
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM materials WHERE tenant=?", (tenant,))
        return {normalize(r["name"]): f"{r['name']} · ₹{r['price']:,} per {r['unit']}. "
                f"Minimum order {r['moq']} {r['unit']}. Please confirm stock and freight with the team." for r in rows}


def lookup(tenant, text):
    question = normalize(text)
    if not reusable(question):
        return None
    with db.connect() as conn:
        row = conn.execute("""UPDATE answers SET hits=hits+1 WHERE tenant=? AND question=?
            AND approved=1 AND updated>? RETURNING answer""",
            (tenant, question, int(time.time()) - 30 * 86400)).fetchone()
        return row[0] if row else None


def learn(tenant, text, result):
    question = normalize(text)
    reply = result.get("reply", "")
    if (not reusable(question) or not reply or len(reply) > 600 or result.get("matches")
            or result.get("needs_human") or result.get("approval_code") or result.get("media")
            or result.get("limit_reached") or re.search(r"@|\d(?:[\s-]*\d){5,}|https?://", reply)):
        return
    with db.connect() as conn:
        conn.execute("""INSERT INTO answers(tenant,question,answer,updated) VALUES(?,?,?,?)
            ON CONFLICT(tenant,question) DO UPDATE SET seen=seen+1,
            answer=excluded.answer,updated=excluded.updated WHERE approved=0""",
            (tenant, question, reply, int(time.time())))
        conn.execute("""DELETE FROM answers WHERE rowid IN (SELECT rowid FROM answers
            WHERE tenant=? AND approved=0 ORDER BY seen DESC,updated DESC LIMIT -1 OFFSET 100)""", (tenant,))


APPROVAL_DAYS = 30  # an approved answer is used this long, then the owner checks it again
CATALOGUE_ANSWERS = "tenant=? AND coalesce(kind,'') != 'profile'"  # hours and address don't change with the catalogue


def invalidate(tenant):
    with db.connect() as conn:
        conn.execute(f"UPDATE answers SET approved=0 WHERE {CATALOGUE_ANSWERS}", (tenant,))


def web_search(query, page):
    from ddgs import DDGS
    from ddgs.exceptions import DDGSException
    base = os.getenv("SEARXNG_URL", "").rstrip("/")
    for attempt in range(3):
        delay = random.uniform(0.25, 0.5) * 2 ** attempt
        try:
            if not base:
                engines = ["brave,yahoo,google,mojeek", "duckduckgo,bing,startpage", "brave,yahoo,mojeek"]
                results = DDGS(timeout=7).text(query, page=page, region="in-en",
                                               backend=engines[attempt], max_results=15)
                if any(clean_result(row) for row in results):
                    return results
                raise DDGSException("No usable links")
            response = httpx.get(base + "/search", params={"q": query, "format": "json", "pageno": page},
                                 timeout=7)
            if response.status_code in (429, 500, 502, 503, 504):
                retry = response.headers.get("retry-after", "")
                if retry.isdigit():
                    if int(retry) > 5:
                        raise HTTPException(503, "Search is busy. Try again later.")
                    delay = max(delay, int(retry))
            elif response.is_success:
                rows = response.json().get("results")
                if isinstance(rows, list):
                    return rows[:30]
                raise HTTPException(502, "Search returned an unreadable result.")
            else:
                raise HTTPException(502, "Check the search service and its JSON settings.")
        except (httpx.TransportError, DDGSException, ValueError):
            pass
        if attempt < 2:
            time.sleep(delay)
    raise HTTPException(503, "No search results available. Try a shorter query or retry later.")


def clean_result(row):
    if not isinstance(row, dict):
        return None
    try:
        parts = urlsplit(str(row.get("href") or row.get("url") or ""))
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
            return None
    except ValueError:
        return None
    params = [(k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith(("utm_", "fbclid", "gclid"))]
    url = urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip("/"), urlencode(params), ""))
    if len(url) > 2048:
        return None
    title = str(row.get("title") or parts.hostname)[:240]
    return url, title, str(row.get("body") or row.get("content") or "")[:750]


def search_terms(query):
    """Expand one parenthesized alternative group for engines that ignore OR."""
    match = re.search(r"\(([^()]+ OR [^()]+)\)", query)
    if not match:
        return [query]
    terms = match[1].split(" OR ")
    if len(terms) > 3:
        raise HTTPException(400, "Use up to three alternatives in a group.")
    return [query[:match.start()] + term.strip() + query[match.end():] for term in terms]


def research(tenant, name, query):
    terms = search_terms(query)
    with db.connect() as conn:
        conn.execute("INSERT OR IGNORE INTO prospect_lists(tenant,name,query,updated) VALUES(?,?,?,?)",
                     (tenant, name, query, int(time.time())))
        item = conn.execute("SELECT id,page FROM prospect_lists WHERE tenant=? AND name=? AND query=?",
                            (tenant, name, query)).fetchone()
    page = item["page"] + 1
    rows = []
    failures = 0
    for term in terms:
        try:
            rows.extend(web_search(term, page))
        except HTTPException:
            failures += 1
            if failures == len(terms):
                raise
    now = int(time.time())
    with db.connect() as conn:
        added = 0
        for row in rows:
            entry = clean_result(row)
            if entry:
                added += conn.execute("INSERT OR IGNORE INTO prospects VALUES(?,?,?,?,?)",
                                      (item["id"], *entry, now)).rowcount
        if not failures:
            conn.execute("UPDATE prospect_lists SET page=max(page,?),updated=? WHERE id=?",
                         (page, now, item["id"]))
    return {"id": item["id"], "added": added, "page": page, "partial": bool(failures)}


def export(tenant, list_id):
    with db.connect() as conn:
        item = conn.execute("SELECT * FROM prospect_lists WHERE id=? AND tenant=?", (list_id, tenant)).fetchone()
        if not item:
            raise HTTPException(404, "Research list not found.")
        rows = conn.execute("SELECT * FROM prospects WHERE list_id=? ORDER BY found,url", (list_id,))
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["campaign", "query", "business_or_page", "source_url", "description", "found_utc", "consent"])
        for row in rows:
            values = [item["name"], item["query"], row["title"], row["url"], row["snippet"],
                      datetime.fromtimestamp(row["found"], timezone.utc).isoformat(), "unverified"]
            writer.writerow(["'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v for v in values])
        return out.getvalue()


def refresh_one():
    now = int(time.time())
    with db.connect() as conn:
        row = conn.execute("""UPDATE prospect_lists SET next_search=?
            WHERE id=(SELECT l.id FROM prospect_lists l JOIN tenants t ON l.tenant=t.id
            WHERE t.status='active' AND next_search<=? ORDER BY next_search LIMIT 1)
            RETURNING *""", (now + 900, now)).fetchone()
    if not row:
        return False
    try:
        result = research(row["tenant"], row["name"], row["query"])
        failed = result["partial"]
    except HTTPException:
        failed = True
    failures = row["failures"] + 1 if failed else 0
    delay = min(86400, 900 * 2 ** min(failures, 7)) if failed else 86400
    with db.connect() as conn:
        conn.execute("""UPDATE prospect_lists SET next_search=?,failures=?
            WHERE id=? AND next_search=?""", (now + delay, failures, row["id"], now + 900))
    return True


def start_research():
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                if refresh_one():
                    continue
            except Exception:
                logging.exception("Scheduled campaign search failed")
            stop.wait(60)

    threading.Thread(target=loop, name="research", daemon=True).start()
    return stop


def social_config(tenant):
    try:
        config = json.loads(os.getenv("POSTIZ_ACCOUNTS", "{}")).get(tenant, {})
        if config.get("key") and config.get("integration"):
            return config
    except (ValueError, AttributeError):
        pass
    return None


def send_draft(tenant, draft_id):
    config = social_config(tenant)
    if not config:
        raise HTTPException(503, "Connect an Instagram channel in Postiz first.")
    with db.connect() as conn:
        draft = conn.execute("""UPDATE social_drafts SET state='uploading'
            WHERE tenant=? AND id=? AND state='local' RETURNING *""", (tenant, draft_id)).fetchone()
        if not draft:
            raise HTTPException(409, "Refresh to check this draft's status.")
    state, remote = "local", None
    try:
        with httpx.Client(base_url=os.getenv("POSTIZ_URL", "https://api.postiz.com/public/v1").rstrip("/") + "/",
                          headers={"Authorization": config["key"]}, timeout=15) as client:
            media = client.post("upload-from-url", json={"url": draft["image"]}).raise_for_status().json()
            post = {"integration": {"id": config["integration"]},
                    "value": [{"content": draft["caption"], "image": [{"id": media["id"], "path": media["path"]}]}],
                    "settings": {"__type": "instagram-standalone" if config.get("standalone") else "instagram",
                                 "post_type": "post", "collaborators": []}}
            # A lost response after the write must not cause an automatic duplicate post.
            state = "check Postiz"
            response = client.post("posts", json={"type": "draft", "date": datetime.now(timezone.utc).isoformat(),
                                                  "shortLink": False, "tags": [], "posts": [post]})
            if 400 <= response.status_code < 500 and response.status_code != 408:
                state = "local"
            remote = response.raise_for_status().json()[0]["postId"]
            state = "draft in Postiz"
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        raise HTTPException(502, "Check Postiz for this draft before retrying." if state != "local"
                            else "Postiz could not accept the photo or draft. Check the channel and photo link.") from None
    finally:
        with db.connect() as conn:
            conn.execute("UPDATE social_drafts SET state=?,remote_id=? WHERE id=?", (state, remote, draft_id))
    return {"state": state, "id": remote}
