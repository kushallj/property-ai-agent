# Deploying the garments services

The root `Dockerfile` puts the Python server and three Rust services in one container, on the same Render service and
disk. Nothing extra to rent. The services stay **off** until you give them a model, so deploying is safe on its own.

## Steps
1. **Build check.** Push the `garments-deploy` branch. GitHub builds the image on Linux and starts it with 512 MB.
   Go on only if it is green.
2. **Merge to `main`.** Render builds and switches over. Because the service has a disk, expect a minute or so offline.
   The Rust build makes deploys slower than before.
3. **Check** `/platform/services` with your platform key. It should say `"enabled": false`.
4. **Choose a model host** that serves an open model in the OpenAI format. In Render's Environment tab fill in
   `SVC_LLM_URL` (ends in `/v1`), `SVC_LLM_MODEL` and `SVC_LLM_KEY`. Only you should type the key.
   If every answer is the fallback message, the host may reject `reasoning_effort`: set `SVC_LLM_REASONING` to `omit`.
5. **Check again**: all three should be `up`.
6. **Add a client** with business type `garments`, upload their price list, and ask it ten real questions, including
   some it should refuse, before connecting a WhatsApp number.

Optional: `SVC_STT_*` (voice notes), `SVC_EMBED_*` and `SVC_RERANK_*` (search by meaning), `TELEGRAM_BOT_TOKEN`.

## Product photos
Shops add one photo per product under **Product photos** in their dashboard. Each upload is shrunk to at most
1280 pixels (about 200 KB), turned upright, and stripped of the location the phone saved in it. Customers who ask
"kurti ka photo bhejo" get it on WhatsApp, and "Use in campaign" puts it in a campaign's header.

Without R2, photos are kept on the Render disk (1 GB, about 8 shops of 500 photos). To move them to Cloudflare R2
(10 GB free, about 80 such shops):

1. Sign up at dash.cloudflare.com with your email. Cloudflare may ask for a card to turn on R2, even on the free plan.
2. **R2 Object Storage → Create bucket**, named for example `shop-photos`, location Asia-Pacific.
3. In the bucket: **Settings → Public access → R2.dev subdomain → Allow**. Copy the `https://pub-….r2.dev` address.
4. **R2 → Manage API tokens → Create API token**: permission *Object Read & Write*, only this bucket. Copy the
   Access Key ID and Secret Access Key. The secret is shown once.
5. In Render's Environment tab set `R2_ACCOUNT_ID` (shown on the R2 page), `R2_BUCKET`, `R2_ACCESS_KEY_ID`,
   `R2_SECRET_ACCESS_KEY` and `R2_PUBLIC_URL`, then save.

Photos uploaded before the switch stay on the disk and keep working; upload them again to move them to R2.
The r2.dev address has rate limits meant for testing; for many shops, connect a domain you own to the bucket later.

## Buyer KYC
When a buyer wants to order ("500 piece bhej do", "order confirm"), the assistant answers their question and then
asks, one at a time, for their GST number, firm name, billing address and city, and transport and delivery city.
Rate and photo questions never trigger it. Buyers without GST can say "no GST". A question in the middle is still
answered. When it's done you get a WhatsApp alert and an "Order from ... KYC done" task. The dashboard's **Buyer
KYC** section lists everyone, exports a CSV and deletes a buyer's details on request. Say "kyc" on WhatsApp or
Telegram for a summary.

**GST checks.** Every number gets a free offline check: 15 characters, a real state code and the check character,
which catches typing mistakes. It does not prove the business is registered. To also check the GST portal (legal
name, Active or Cancelled), sign up with a GST verification provider (a GSP or GST API service; usually a few rupees
per check) and set in Render:

- `GST_VERIFY_URL`: the provider's lookup address with `{gstin}` where the number goes, starting with `https://`
- `GST_VERIFY_KEY`: your key from the provider (only you should type it)
- `GST_VERIFY_HEADER`: only if the provider wants the key in a header other than `Authorization: Bearer`

The reply is read by the field names the GST portal uses (`lgnm`, `tradeNam`, `sts`, `pradr`) and common English
ones. This has not been tested with a real provider yet: check one lookup with your provider before relying on it.

**Personal data.** A GST number contains the PAN of the business, which for a sole proprietor is the owner's own
PAN. Details are kept per shop, only that shop's key can read them, and they are never written into reply records.
Ask buyers only for what you need, and delete details when a buyer asks.

## Going back
- **Services only:** clear `SVC_LLM_URL` and save.
- **Everything:** in Render, open Deploys and roll back to the earlier one. The older code ignores the new files on disk.

## Know before selling
- Columns named cost, margin, supplier and similar are dropped from CSV price lists. Pasted text is not filtered.
- Customer messages go to the model host you choose. Check its privacy terms and its price per message.
- Not tested with real accounts: voice notes, Telegram, WhatsApp, embeddings and reranking, any hosted model.
- `deploy/lightsail` still runs the Python server only.
