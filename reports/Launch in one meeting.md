# Launch in one meeting

How to open a client's AI office while you sit with them. The client speaks once; you don't fill in forms.

## Before your first meeting (once, not per client)

| Step | What you do | Needed for |
|---|---|---|
| 1 | Put this server online over https (the Render steps are in `backend/README_INDIA.md`, about $7.25 a month). On Render the address is found by itself; elsewhere set `PUBLIC_URL`. | Customers outside your Wi-Fi |
| 2 | Keep `ADMIN_API_KEY` with you. `/launch` asks for it once per browser session. | Opening shops |
| 3 | In Telegram, make one new bot with @BotFather and set its token as `TELEGRAM_MANAGER_BOT_TOKEN` on the server. Use a new bot, not @Victorybis_bot. | Telegram for every client |
| 4 | Make a free account at kapso.com, create an API key and set it as `KAPSO_API_KEY`. | WhatsApp on the client's own number |

Steps 3 and 4 can wait. Steps 1 and 2 are enough to sell and to go live with a customer link.

**Practise today without any of this.** Double-click `Start office demo.bat` in the project folder. Your browser opens on the first screen, already unlocked, with a separate demo database. A phone on the same Wi-Fi can scan the code if Windows allows Python through the firewall. The microphone works on the laptop, and on phones only once the server is on https. Use Chrome or Edge: they turn speech into text through their own online service, so you need internet.

## The meeting, about 15 minutes

These times are my plan, not measured with a real client.

**1. Let them speak (2 min).** Open `/launch`, press the red microphone and hand over the laptop.

> हिंदी: "अपनी दुकान के बारे में ऐसे बताइए जैसे किसी दोस्त को बता रहे हों। नाम, जगह, क्या बेचते हैं, कितने में, और समय।"
>
> English: "Tell me about your shop the way you'd tell a friend. The name, the place, what you sell, the prices and your timings."

Their signboard, rate board and timings appear as they talk. Then it asks up to three short questions, one at a time.

Long price list? Photograph it with Google Lens, copy the text and paste it. Or type the shop's website.

**2. They lift the shutter (1 min).** Press "Open", then let the owner press the shutter, not you.

> हिंदी: "यह आपका नया ऑफिस है। शटर आप उठाइए।"
>
> English: "This is your new office. You lift the shutter."

**3. They become the customer (3 min).** The owner scans the code with their own phone and asks a price in their own words. Their message walks into the office and gets its answer. Then they order something, and the bell rings on their desk. They press "हां" and their phone shows the confirmation.

**4. They teach it once (2 min).** Ask something it can't know, such as "सामान वापस होगा?" It says it will ask the owner. The owner speaks the answer. Ask again in English from another phone: it already knows.

> हिंदी: "इसने झूठ नहीं बोला, आपसे पूछा। एक बार बताइए, फिर हमेशा याद रखेगी।"
>
> English: "It didn't make something up. It asked you. Tell it once and it remembers."

**5. Fifty customers (2 min).** Press "50 ग्राहक बुलाइए". The screen says it is practice, so say so too. Fill in how many minutes one message takes the owner, and let them read the total themselves. Teach the missing answers and run it again: the count goes up in front of them.

**6. The sentence that closes (1 min).** Let them speak to the office: "रमेश के पांच हज़ार बाकी", then "चीनी खत्म", then "आज का हिसाब".

> हिंदी: "दुकान आप चलाइए। फोन, हिसाब और याद दिलाना ऑफिस करेगा। आज से चालू कर दूं?"
>
> English: "You run the shop. The office handles messages, udhaar and follow-ups. Shall I switch it on today?"

**7. The call they missed (1 min).** Ask how many calls they miss while serving someone. Open "कबीर", type your own number as if you had called, and let them press "WhatsApp भेजिए". The message is already written and goes from their own phone.

> हिंदी: "जो कॉल छूटा, वह ग्राहक गया नहीं। कबीर ने नंबर लिख लिया, आप एक टैप में जवाब दीजिए।"
>
> English: "A missed call isn't a lost customer. Kabir kept the number. You answer with one tap."

**8. Go live before you leave (3 min).** Open "जोड़िए" and pick one:

- **Today, with no approval from anyone:** copy the ready greeting into WhatsApp Business (Business tools, Greeting message). New customers get the link and the office answers there.
- **Telegram:** they tap one link and one button, and the shop has its own bot. The owner approves orders and gets an 8 pm report there.
- **Their own WhatsApp number:** they open Kapso's sign-up link and scan a code from their WhatsApp Business app. They keep the number and the app. When the owner replies themself, Riya stays quiet for two hours.

**Missed calls by themselves** (when the server is on https): copy the address under "कबीर" into their phone service's missed-call setting. In Exotel it goes in a Passthru step after nobody answers. On a plain Android phone, an app such as MacroDroid can send it: trigger "Call Missed", then a web request to the address with `&phone=` and the caller's number at the end. I haven't tried MacroDroid on a phone, so try it on yours first. Without either, the owner types the number in.

Last, they scan the code under "Your office on your phone", so the office goes home with them.

## WhatsApp without your own Meta approval

Your Meta business verification was rejected and your test number was blocked when I last checked (30 December 2026). You can't connect clients through your own Meta app now. Kapso uses its own approved app, so your clients don't depend on yours.

| | Kapso plan | Kapso cost a month |
|---|---|---|
| Your first client | Free: 1 number, 2,000 messages | $0 |
| 3 clients | Pro: 3 numbers, 100,000 messages | $25 |
| 10 clients | Pro, plus $10 for each extra number | $95 |
| 50 clients | Platform: 50 numbers, your brand | $299 |

Check before you promise:

- The client needs WhatsApp Business app 2.24.17 or newer, and a number with some real use. Meta can refuse a very new one.
- Group chats aren't included, broadcast lists switch off, and linked devices (WhatsApp Web) must be linked again.
- Since 1 October 2026 Meta gives each number 1,000 free replies a month. After that the client's card is charged, reported as about ₹0.115 a reply in India. 3,000 replies would be about ₹230.

## What makes this different

Meta launched its own free AI for small Indian shops on WhatsApp in May 2026, so "AI replies to your customers" is no longer something to sell. Sell the office:

- It is ready from one spoken paragraph, in Hindi, Hinglish or English.
- It never invents. What it doesn't know goes to the owner, and it learns the answer once.
- Orders, bookings and discounts wait for the owner's yes.
- Udhaar, stock and holidays are updated by speaking.
- Missed calls wait in the office with a message already written, until someone answers them.
- The owner can see the work happening.

## When they object

| They say | You say |
|---|---|
| "Meta gives this free." | "वह जवाब देता है। यह ऑर्डर आपसे पक्का करवाता है, उधार याद रखता है और शाम को हिसाब देता है।" / "That one replies. This one gets your yes on orders, tracks udhaar and reports every evening." |
| "What if it says something wrong?" | Ask it something strange and let them watch it ask the owner. |
| "My staff won't learn it." | "बोलना आता है? बस उतना ही।" / "Can they talk? That's all it needs." |
| "My customers call, they don't message." | "जो कॉल छूटता है, कबीर उसका नंबर लिख लेता है और मैसेज तैयार रखता है।" / "Kabir keeps every number you miss, with the message ready to send." |
| "I don't want to change my number." | They don't. |
| "I'll think about it." | Leave the customer link working for a week and show them the questions that came in. |

## Scaling

- **Your cost:** 10 clients need about $95 for Kapso and $7.25 for the server. At ₹90 to the dollar (my assumption) that is about ₹920 a client.
- **Price to try:** ₹4,999 to open the office, then ₹1,999 a month. That is my suggestion, not tested. For comparison, Wati Pro is reported at about ₹4,900 a month.
- **No AI bill:** answers come from what the owner said, so a busy day costs you nothing extra.
- **Capacity:** on your laptop, 100 test shops on one server answered about 1,400 messages a minute with no failures. That excludes WhatsApp and Telegram's own delivery time.
- **Move by market:** after one kirana or salon says yes, open the next shop on the same street. The screen already knows 13 trades.

## What is not proven yet

- Real WhatsApp and real Telegram. Both are tested against copies of their replies, not live, because they need your keys.
- Missed calls reported by a real phone service or an Android app. Typing a number in works.
- The microphone with a real voice in a noisy shop. Typing always works as a backup.
- Photos and voice notes from customers. It asks them to type.

## Where the facts came from

- Kapso: [pricing](https://kapso.com/pricing), [docs](https://docs.kapso.ai)
- Meta: [WhatsApp platform docs](https://developers.facebook.com/documentation/business-messaging/whatsapp/), [free Business AI in India](https://about.fb.com/news/2026/05/introducing-business-ai-on-whatsapp-for-small-businesses-in-india/)
- Telegram: [managed bots](https://core.telegram.org/bots/features)
- Missed calls: [Exotel Passthru](https://docs.exotel.com/voice-apis/working-with-passthru-applet), [MacroDroid's Call Missed trigger](https://macrodroidforum.com/wiki/index.php/Trigger:_Call_Missed)
- The ₹0.115 reply price and Wati's price come from other companies' blogs, so check both before quoting them.
- What's selling: on TrustMRR's AI list the top earners find leads or do outreach (Postiz about $586k a month, GojiberryAI $424k, AiSDR $151k). On Product Hunt in December, Buffy (you approve every payment) and own.page (paste one link, get a site) did well. Approve-everything and set-up-from-one-input came from there.
