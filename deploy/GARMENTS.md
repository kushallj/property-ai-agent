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

## Going back
- **Services only:** clear `SVC_LLM_URL` and save.
- **Everything:** in Render, open Deploys and roll back to the earlier one. The older code ignores the new files on disk.

## Know before selling
- Columns named cost, margin, supplier and similar are dropped from CSV price lists. Pasted text is not filtered.
- Customer messages go to the model host you choose. Check its privacy terms and its price per message.
- Not tested with real accounts: voice notes, Telegram, WhatsApp, embeddings and reranking, any hosted model.
- `deploy/lightsail` still runs the Python server only.
