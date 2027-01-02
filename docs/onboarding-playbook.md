# Open a client's office in ten minutes

How to set up a property, garments, jewellery or building-materials business while you sit with the owner, and how to show
them the demo first. For any other shop (kirana, salon, clinic, coaching) use `/launch` and follow
[Launch in one meeting](../reports/Launch%20in%20one%20meeting.md). The one-time setup below serves both.
Hindi lines are there to read out as they are.

## What's new

| Before | Now |
|---|---|
| Register the client's WhatsApp on Meta yourself, copy the phone number ID and token, paste keys | The owner scans one QR code and logs in with Facebook. They can keep using the WhatsApp Business app on the same number. |
| Make a Telegram bot in BotFather, copy the token | Two taps on the owner's phone. No token to copy. |
| Type their business details into forms | Paste anything they already have (WhatsApp Business profile, Google listing, visiting card, price list), or say it into the mic. Hours, address, UPI, GSTIN, prices and the business type are read instantly, in Hindi or English, without an AI call. |
| The assistant knew nothing until set up | Approved answers for "timings", "where are you", "how to pay" exist from the first second, so the first test question is answered instantly and for free. |
| No sense of progress | A stopwatch, and an office floor where each agent's desk lights up as it joins. The owner gets a WhatsApp from their new office the moment it opens. |
| Missed calls were lost | New: every missed caller gets a WhatsApp within seconds, and the owner is told. |

Pages: `/start` (you, with the platform key), `/team` (the owner, with their own key), `demo/office.html` (the pitch, no backend).

## One-time setup (you, once)

1. **PUBLIC_URL**: the server's https address. On Render leave it empty, unless you use your own domain.
2. **Kapso** (WhatsApp without becoming a Meta Tech Provider): sign up at kapso.ai, create a project, copy its API key into
   `KAPSO_API_KEY`. `KAPSO_WEBHOOK_SECRET` is made for you (set your own long random string only if you want one). Check Kapso's current plan and limits before your
   first paying client; Meta's message charges are separate (see "Costs to tell the owner").
   Optional: in Kapso's dashboard add a platform webhook for `whatsapp.phone_number.created` pointing at
   `https://<server>/webhook/kapso` with your own `KAPSO_WEBHOOK_SECRET` as its secret. It catches numbers whose owner closed the page before Kapso sent them back.
3. **Telegram manager bot**: in @BotFather create one new bot for the platform (not @Victorybis_bot, which is in use) and put
   its token in `TELEGRAM_MANAGER_BOT_TOKEN`. When the server starts, it finds the bot's name, allows it to make bots for
   others and tells Telegram where to send messages. If that last part is refused, switch on bot management for the bot in
   @BotFather and restart.
4. **Missed-call template** (optional): in WhatsApp Manager create a Utility template, for example
   `missed_call_reply`: "Sorry we missed your call to {{1}}. Reply here and we'll help you right away, or tell us a good time to call back."
   Once approved, set `MISSED_CALL_TEMPLATE=missed_call_reply:en`. Without it, missed callers outside WhatsApp's 24-hour window
   aren't messaged; the owner is told to call back.

Nothing above is needed to try `/start`: without Kapso or Telegram set, those steps say what's missing, and a number already on
your own Meta app can be connected by pasting its phone number ID.

## In the owner's office (about ten minutes)

Open `https://<server>/start` on your laptop, paste the platform key once, and turn the language to हिं if the owner prefers.

1. **Ask for their WhatsApp Business profile or visiting card** and paste the text, or press "Speak instead" and read it out.
   Check what was found (the chips under the box), fix the name or type if needed, and put the owner's own WhatsApp number in.
   Press **Open the office**. The desks light up one by one.
   > "Dekhiye, aapki team aa gayi. Riya aapke customers ko jawab degi, Arjun missed calls sambhalega, Meera payment ki yaad dilayegi."
2. **Connect WhatsApp**: press "Show the WhatsApp QR code". The owner scans it with the phone that has the business WhatsApp,
   logs in with Facebook and follows Meta's screens (about three minutes). Choose "keep using the WhatsApp Business app" if they
   want to keep chatting from their phone. The step ticks itself when done.
   > "Apna WhatsApp Business wala phone lijiye, camera se ye QR scan kijiye. Aapka WhatsApp waise hi chalta rahega."
3. **Telegram (optional)**: "Show the Telegram QR code". They scan it, press Start, then "Create my business bot".
4. **Let the owner ask something** in the chat box, like a customer would. The first questions (timings, address) are answered
   from the saved answers at once.
5. **Done**: the screen shows how long it took and the owner's key. Give them the key privately. Their phone also gets
   "Your office is open!" from their own assistant. Open `/team` with them: their agents at their desks, live.
6. **Missed calls**: copy the missed-call address from the last step into their phone system's missed-call webhook
   (Exotel, MyOperator, Knowlarity, Tata Smartflo and most call-tracking numbers have one). It accepts JSON or form posts with the
   caller in a field such as `From`, `CallFrom`, `caller` or `caller_number`.

For property clients, tick "Start with sample listings" to show the agent working before their own inventory is uploaded.
Prices found in the pasted text are used only where nothing has to be guessed: for jewellery they become the price list (when the
catalogue service is on); for garments and building materials only items with a minimum order in the text ("MOQ 50", "min 100")
are loaded, and the owner adds the rest in `/admin`. The assistant never quotes a minimum order it wasn't given.

## The demo (before the sale)

Open `demo/office.html` (also deployable with the other demo pages). Type the client's business name, pick their trade and
language, and press Play. In 35 seconds it shows one night: a customer writes at 11:42 PM, the assistant answers from the
price list, a serious buyer is spotted and the owner approves on WhatsApp, a missed call is won back at 9:14, payment reminders
are lined up and the 8:30 brief arrives. It ends with a calculator: enquiries a day and one front-desk salary give the cost of
answering everything round the clock with people. Links can preset it: `office.html?trade=garments&lang=hi&firm=Balaji%20Fashions`.

Talk track, 30 seconds:
> "Raat ke 11:42 baje ek customer ne message kiya, aap so rahe the. Riya ne 9 second mein, aapki apni rate list se jawab diya.
> Jo bhi booking ya paisa hai, uspe aapka YES chahiye. Subah 8:30 baje ek message mein poora din. Ab sochiye, roz 60 enquiry
> chaubis ghante sambhalne ke liye kitne log chahiye."

What to promise, and what not to: every reply comes from the business's own list or rules; bookings, payments and anything
sensitive wait for the owner; customers who say STOP are never messaged again. Don't promise sales figures. The demo's numbers
are an example; change the calculator to the client's own.

## Costs to tell the owner

- Meta charges per message delivered. Since 1 October 2026, replies to customers ("service" messages) are billed beyond a free
  allowance of 1,000 a month per number (per Kapso's pricing notes; check Meta's current rate card). Templates (campaigns,
  missed-call messages outside 24 hours) are always charged.
- With coexistence, messages the owner sends from the WhatsApp Business app stay free; messages sent by the platform are billed.
  A number in coexistence sends at most 20 messages a second, which is plenty for a shop.
- Meta's terms bar general-purpose chatbots on WhatsApp. These assistants answer only for the business, which is allowed; keep
  it that way in any custom instructions.

## If something doesn't work

| What you see | What to do |
|---|---|
| "Kapso isn't set up on this server" | Add `KAPSO_API_KEY`, or use "The number is already on our own Meta app" and paste the phone number ID |
| "Set PUBLIC_URL…" | Add the server's https address and redeploy |
| WhatsApp step never ticks | Ask the owner what the last screen said. Kapso sends them back to a page saying "WhatsApp connected" or why not; scan again if the link expired |
| Customers' messages aren't answered after connecting | A number now counts as connected only once its messages are set to arrive here. If `KAPSO_WEBHOOK_SECRET` changed after connecting (or `KAPSO_API_KEY`, when no secret is set), messages are refused: put the old value back |
| Telegram QR says "not switched on" | Add `TELEGRAM_MANAGER_BOT_TOKEN` and restart the server |
| The test chat says to connect an AI model | Saved answers work; set `OPENAI_API_KEY` (property) or the `SVC_LLM_*` settings (garments, jewellery) for everything else |
