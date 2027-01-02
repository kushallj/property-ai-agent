# Pitch demo

A single-page, no-backend demo of the agent for broker meetings. Live at https://property-demo-rho.vercel.app

Everything runs in the browser with sample data; nothing is sent and uploaded files never leave the page.

| Tab | What it shows |
|---|---|
| Live agent | WhatsApp chat scenarios (ready buyer, NRI investor, Hinglish browser), live lead score, matched listings, visit booking with broker approval |
| Lead manager | 500 sample leads (or an uploaded Excel/CSV) cleaned, de-duplicated, scored Hot/Warm/Nurture/Dead, call list, auto-assign, re-engagement |
| Campaigns | WhatsApp template campaign to 1,000 contacts: list check, daily limit, live delivered/read/replied, replies flowing into the Lead manager |
| Lead sources | Where leads come from and the live lead from the chat |
| Broker briefing | The 8:30 AM WhatsApp summary to the owner |
| How it works | Agent steps, integrations, rollout plan, ROI calculator |

Type the client's firm name in the "Demo for" box before a meeting.

**Open locally:** open `index.html` in a browser.

**Deploy to Vercel:** from this folder run `npx vercel deploy --prod`, or import the repo in Vercel and set the
root directory to `demo` (no build step).

## Live backend mode

Click **Connect live backend** in the header, keep the URL (`https://property-ai-agent-rzte.onrender.com`) and paste
`ADMIN_API_KEY` from Render → Environment. The key stays in that browser tab only. Then:

- **Live agent** sends messages to the real AI agent (`POST /chat`) and shows its requirement, score, matches and approval requests.
- **Lead manager → Load leads from live backend** pulls the backend's leads into the manager.
- **Campaigns** creates and runs real campaigns on the backend. For safety only an uploaded CSV or leads loaded from
  the backend can be used; the sample contacts have made-up numbers and are never sent.

Live mode works on the Vercel copy only; the claude.ai preview can't call outside servers. The backend must list the
page's address in `CORS_ORIGINS`.

## Garments demo (`garments.html`)

The same idea for garment and fabric shops: customer WhatsApp chat, what was checked against the price list, and the
owner's phone. Tabs for the catalogue with a photo per product, a season campaign to old buyers, today's plan and
reply checks. Prices, shops and counts are samples. Photos added in sample mode are shrunk in the browser only.

**Connect live server** needs a garments shop's API key (not the platform key) and a server with the garments
services switched on. The server must allow this page's address in `CORS_ORIGINS`.

## Office demo (`office.html`)

"Your office, while you sleep": a 35-second scripted night for one business, in English or Hindi. A customer writes at 11:42 PM
on the phone at left while the agents at their desks answer, spot a serious buyer, wait for the owner's YES, win back a missed
call, line up payment reminders and send the 8:30 brief. It ends with a staffing-cost calculator to change with the client.
Pick the trade and type the business name before pressing Play, or preset them: `office.html?trade=garments&lang=hi&firm=Balaji%20Fashions`.
Sample data only; nothing is sent. The live version of the floor is `/team` on the server. Shops opened from `/launch` have
their own office at `/office`.
