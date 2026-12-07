# Business services (Rust)

Three small services behind the existing Python API. They only listen on this machine and need `SERVICE_TOKEN`.

```
WhatsApp / web ──> Python API (keys, campaigns, real estate) ──┐
Telegram ────────────────────────────────> assistant :8103 <───┘
                                             │  │
                          knowledge :8101 <──┘  └──> work :8102
```

| Crate | Job | May depend on |
|---|---|---|
| `core` | Rules: tenants, search, tasks, chat workflow. Outside things are traits. | nothing outside |
| `adapters` | Disk (redb), open-model API, reranker, speech, Telegram | `core` |
| `apps` | HTTP routes and three programs | both |

## Rules the code enforces (a model can't override them)

- Every number must belong to the product it is said about, and claims such as "discount" or "in stock" must be in the source.
  Otherwise the customer gets the shop's own rows instead. The product is known from its full name, from the one product
  asked about, or from a word only some products have ("linen"). When none of these says which product, as in "It costs
  ₹450" after a question about several, the number only has to belong to one of the products found.
- Price list (CSV) columns named cost, margin, supplier and similar are never indexed. Pasted text is not filtered.
- With no matching document the model isn't called. An enquiry becomes a task instead.
- A model can't start a campaign. The owner types or says a one-time code, from the same chat, within 5 minutes,
  and only if the campaign hasn't changed since they were asked.
- Dates come from the owner's words, worked out in code.
- Each client's index is separate. A Telegram chat does nothing until paired with a one-time code.

Not enforced: claims outside the trade's list in `packs/`. Review real chats in a pilot.

## Run

Property brokers can try the first Rust migration slice through the authenticated
`POST /listings/rust-preview` backend route. Send `city`, `bhk` and `max_price` in
rupees, with optional `locality`, `min_price` and `ready_to_move`. The backend
reads that broker's SQLite inventory and returns up to three matches, a search note,
and a reply assembled from listing fields. The minimum price informs ranking as in
the existing Python search. Results over the maximum are labelled individually.
The preview does not send messages, update leads, or book appointments.

For rollout, set `PROPERTY_RUST_SHADOW` to a comma-separated list of broker IDs to
compare Rust and Python result order in backend logs while serving Python results.
Set `PROPERTY_RUST_PILOTS` to broker IDs that should serve Rust search results.
Both variables are empty by default. Include a broker in both lists to keep
comparison logging during the pilot. Rust service errors fall back to Python
search. Remove a broker from the pilot list to switch them back.

The same rollout also controls property lead scoring. Shadow mode compares the
complete score and factor explanations while keeping the Python score for lead
updates. Pilot mode uses the Rust score and falls back to Python on a service
error. Lead storage and hot-lead alerts continue through the existing backend.

Weekly property follow-ups also use these broker flags for shortlist selection.
Rust receives listing IDs, previously sent listing IDs and the budget fallback
indicator. Shadow mode logs selection differences, and pilot mode uses Rust
with Python fallback. The existing backend handles quiet-lead eligibility,
opt-outs, scheduling, delivery and the sent-history ledger.

Property visit checks use the same rollout flags. Rust validates the proposed
weekday or tomorrow before broker approval, then checks opening hours and
local appointment overlaps when an approved booking or reschedule executes.
Rust also suggests available slots from a single read of local appointments and
the Google Calendar busy windows for the requested day. Shadow mode compares
decisions and slot lists, and service errors fall back to Python using the same
calendar snapshot. The existing backend still owns Google Calendar API calls,
broker approval, appointment storage, and cancellation.

Deployed, `backend/run.py` starts everything and needs only `SVC_LLM_URL` and `SVC_LLM_MODEL` (see `deploy/GARMENTS.md`). By hand:

Set the same `SERVICE_TOKEN` (32+ random characters) for all four programs, and:

| Program | Settings |
|---|---|
| `knowledge` | optional `EMBED_URL/MODEL/KEY`, `RERANK_URL/MODEL/KEY` (keyword search only without them) |
| `work` | none |
| `assistant` | `ADMIN_API_KEY`, `LLM_URL/MODEL/KEY`; optional `STT_URL/MODEL/KEY`, `TELEGRAM_BOT_TOKEN` |
| Python | `KNOWLEDGE_URL`, `WORK_URL`, `ASSISTANT_URL` if not the defaults. Without `SERVICE_TOKEN` it behaves as before. |

Windows: `./dev.sh test`, `./dev.sh build --release`. Elsewhere: `cargo test` (Linux needs OpenSSL headers).
Run one copy of each service. Pending confirmations are in memory and are dropped on restart, which is the safe direction.

Re-upload documents after adding or changing the embedding model: old vectors of a different size are ignored.

## Open source

Own code GPL-3.0 (the original project's licence). Models are your choice of any OpenAI-compatible server: for example
Qwen (Apache-2.0), bge-m3 and bge-reranker-v2-m3, Whisper. Check each model's own licence; "open weights" is not always
open source. **WhatsApp and Telegram's servers are not open source**, and a hosted model is open but not private.
