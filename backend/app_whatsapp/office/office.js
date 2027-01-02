"use strict";
const T = {
  lift: ["Lift the shutter", "शटर उठाइए"], ready: ["Your new office is ready. {n} people are waiting inside.", "आपका नया ऑफिस तैयार है। अंदर {n} लोग काम पर हैं।"],
  nokey: ["This office needs its link", "इस ऑफिस का लिंक चाहिए"], nokey2: ["Open the full office link you were given. It ends with a long code after #.", "जो पूरा ऑफिस लिंक मिला था, वही खोलिए। उसमें # के बाद एक लंबा कोड है।"],
  report: ["Today's report", "आज का हिसाब"], rush: ["Call 50 customers", "50 ग्राहक बुलाइए"], soundOn: ["Sound on", "आवाज़ चालू"], soundOff: ["Sound off", "आवाज़ बंद"], other: ["हिन्दी", "English"],
  talk: ["Tell your office: \"{a} {p} rupees\", \"closed tomorrow\", \"Ramesh owes 5000\"", "ऑफिस से बोलिए: \"{a} {p} रुपये\", \"कल बंद है\", \"रमेश के 5000 बाकी\""], send: ["Tell", "बोलिए"], listening: ["Listening…", "सुन रहे हैं…"], mic: ["Speak", "बोलिए"],
  you: ["You", "आप"], t_manager: ["Your desk", "आपकी मेज़"], t_connect: ["Connect", "जोड़िए"],
  l_manager: ["{n} waiting for you", "{n} बात आपके लिए"], l_manager0: ["Nothing waiting", "सब ठीक है"], l_reception: ["Answered {n} today", "आज {n} जवाब दिए"], l_sales: ["{n} in prices given", "{n} के दाम बताए"], l_accounts: ["{n} to collect", "{n} लेने हैं"], l_accounts0: ["Udhaar book", "उधार खाता"],
  l_follow: ["{n} to remind", "{n} को याद दिलाना"], l_follow0: ["Follow-ups", "फॉलो-अप"], l_connect: ["Phone and WhatsApp", "फोन और WhatsApp"],
  desk: ["Needs your answer", "आपका जवाब चाहिए"], empty: ["Nothing is waiting for you. Riya calls you here only when a customer needs your yes, a discount, or an answer she doesn't have.", "अभी आपके लिए कुछ नहीं है। रिया आपको तभी बुलाएगी जब ग्राहक को आपकी हां, छूट या ऐसा जवाब चाहिए जो उसे नहीं पता।"],
  tryit: ["Try it: scan this with your phone and write like a customer.", "आज़माइए: फोन से स्कैन कीजिए और ग्राहक बनकर लिखिए।"], openchat: ["Open the customer chat here", "ग्राहक वाली चैट यहीं खोलिए"], wifi: ["Your phone must be on the same Wi-Fi as this computer.", "फोन इसी Wi-Fi पर होना चाहिए।"],
  order: ["New order", "नया ऑर्डर"], booking: ["Booking", "बुकिंग"], discount: ["Wants a discount", "छूट मांग रहे हैं"], stock: ["Asking about stock", "स्टॉक पूछ रहे हैं"], question: ["Riya doesn't know this", "रिया को यह नहीं पता"], urgent: ["Urgent", "ज़रूरी"],
  yes: ["Yes", "हां"], no: ["No", "नहीं"], answer: ["Tell them", "बता दीजिए"], placeholder: ["Your answer", "आपका जवाब"], offer: ["5% off on 10", "10 पर 5% छूट"], final: ["No, final price", "नहीं, यही दाम"],
  learns: ["Riya will remember this for everyone who asks.", "रिया इसे याद रखेगी और अगली बार खुद बताएगी।"],
  knows: ["{a} of the {b} things your customers usually ask are ready", "आपके ग्राहक जो {b} बातें पूछते हैं, उनमें से {a} तैयार हैं"], teach: ["Teach", "सिखाइए"], taught: ["Learned from you", "आपसे सीखा"], share: ["Your customers' link", "ग्राहकों का लिंक"], copy: ["Copy", "कॉपी"], copied: ["Copied", "कॉपी हो गया"],
  onlyhere: ["This link works only on this Wi-Fi until your provider puts the office online. After that, a ready greeting for WhatsApp Business appears here.", "जब तक ऑफिस ऑनलाइन नहीं होता, यह लिंक सिर्फ इसी Wi-Fi पर चलेगा। उसके बाद WhatsApp Business के लिए तैयार मैसेज यहीं मिलेगा।"],
  greeting: ["Put this in WhatsApp Business as your greeting message. It works today, with no sign-up.", "इसे WhatsApp Business में greeting message बना दीजिए। आज से ही चलेगा, कोई रजिस्ट्रेशन नहीं।"],
  rates: ["Rate list", "रेट लिस्ट"], norates: ["No prices yet. Say \"atta 45 rupees\" below.", "अभी कोई रेट नहीं। नीचे बोलिए: \"आटा 45 रुपये\"।"], over: ["finished", "खत्म"], sold: ["Confirmed today", "आज पक्के ऑर्डर"],
  owed: ["To collect", "लेने हैं"], owed0: ["Nobody owes you anything here yet. Say \"Ramesh owes 5000\" with their phone number, and Munim ji keeps the book and writes the reminder.", "अभी उधार खाता खाली है। बोलिए \"रमेश के 5000 बाकी\" और फोन नंबर। मुनीम जी हिसाब रखेंगे और रिमाइंडर लिखेंगे।"], remind: ["Remind on WhatsApp", "WhatsApp पर याद दिलाएं"], paid: ["Paid", "मिल गए"],
  follow0: ["When someone asks a price and doesn't order, Meera gets a reminder ready here the next day. You send it with one tap.", "जो दाम पूछकर ऑर्डर नहीं करते, मीरा अगले दिन उनके लिए यहां मैसेज तैयार रखेगी। आप एक टैप में भेज दीजिए।"], asked: ["asked about {x}", "{x} पूछा था"], tomorrow: ["Ready tomorrow", "कल तैयार होगा"], nophone: ["No phone number given", "फोन नंबर नहीं दिया"],
  l_calls: ["{n} to call back", "{n} को वापस कॉल"], l_calls1: ["{n} messaged today", "आज {n} को मैसेज"], l_calls0: ["Missed calls", "मिस्ड कॉल"],
  calls0: ["When you can't pick up, the caller's number comes here with a message already written. One tap sends it from your own WhatsApp.", "जब आप फोन नहीं उठा पाते, कॉल करने वाले का नंबर यहां आता है और मैसेज पहले से लिखा होता है। एक टैप में वह आपके अपने WhatsApp से चला जाता है।"],
  rang: ["Called {t}", "{t} पर कॉल आया"], callback: ["Call", "कॉल कीजिए"], sendwa: ["Send the WhatsApp", "WhatsApp भेजिए"], calldone: ["Done", "हो गया"],
  addcall: ["Couldn't pick up a call? Write the number", "कोई फोन नहीं उठा पाए? नंबर लिखिए"], number: ["Phone number", "फोन नंबर"], add: ["Write it down", "लिख लीजिए"], addknown: ["This number is already taken care of today.", "यह नंबर आज देखा जा चुका है।"],
  callauto: ["Let it happen by itself", "यह अपने आप हो"], callauto2: ["Your phone service, or an app on your Android phone, can report every missed call to this address. The person who set up your office can connect it. Don't share the address.", "आपकी फोन सर्विस या Android फोन का एक ऐप हर मिस्ड कॉल इस पते पर बता सकता है। जिसने ऑफिस बनाया है, वह इसे जोड़ देगा। यह पता किसी को न दें।"], callwifi: ["For now it works only on this Wi-Fi.", "अभी यह सिर्फ इसी Wi-Fi पर चलता है।"],
  newcall: ["You missed a call. I've kept the number.", "एक कॉल छूट गया। नंबर लिख लिया है।"],
  cphone: ["Your office on your phone", "ऑफिस आपके फोन पर"], cphone2: ["Scan this yourself. Don't share it: whoever has this link can run your office.", "इसे आप ही स्कैन कीजिए। किसी को न दें: यह लिंक जिसके पास है, वह आपका ऑफिस चला सकता है।"],
  ctg: ["Telegram", "Telegram"], ctg2: ["Your own bot in two taps. It also asks you for your yes and sends the day's report at 8 pm.", "दो टैप में आपका अपना बॉट। आपकी हां भी वहीं पूछेगा और रात 8 बजे हिसाब भेजेगा।"], cwa: ["Your WhatsApp number", "आपका WhatsApp नंबर"],
  cwa2: ["Scan once from your WhatsApp Business app. You keep the number and keep using the app. When you reply yourself, Riya stays quiet.", "अपने WhatsApp Business ऐप से एक बार स्कैन कीजिए। नंबर और ऐप वही रहेंगे। जब आप खुद जवाब देंगे, रिया चुप रहेगी।"],
  connect: ["Connect", "जोड़िए"], connected: ["Connected", "जुड़ गया"], check: ["I've finished, check now", "हो गया, जांचिए"], notyet: ["Not finished yet. Complete the steps in the other tab, then check again.", "अभी पूरा नहीं हुआ। दूसरी टैब में काम पूरा करके फिर जांचिए।"], server: ["Your provider still has to switch this on.", "यह अभी आपके प्रोवाइडर को चालू करना है।"], newphone: ["Link another phone", "दूसरा फोन जोड़िए"], makebot: ["Linked. Now tap the button in Telegram to create the bot.", "जुड़ गया। अब Telegram में बटन दबाकर बॉट बनाइए।"],
  practice: ["Practice: these are not real customers, and nothing is saved. Riya's answers are the real ones she would give.", "अभ्यास: ये असली ग्राहक नहीं हैं और कुछ सेव नहीं होता। जवाब वही हैं जो रिया सच में देगी।"],
  came: ["{n} customers came at once", "{n} ग्राहक एक साथ आए"], took: ["Riya worked out all {n} answers in {s} seconds.", "रिया ने सारे {n} जवाब {s} सेकंड में तैयार कर दिए।"], r_answered: ["Answered by Riya", "रिया ने जवाब दिया"], r_yes: ["Need your yes", "आपकी हां चाहिए"], r_ask: ["Riya didn't know", "रिया को नहीं पता"], r_urgent: ["Complaint, to you", "शिकायत, सीधे आपको"],
  gaps: ["Teach her this, and run it again", "यह सिखा दीजिए, फिर दोबारा चलाइए"], gapcount: ["{n} customers asked", "{n} ग्राहकों ने पूछा"], again: ["Run it again", "दोबारा चलाइए"], before: ["Before: {a} answered. Now: {b}.", "पहले: {a} जवाब। अब: {b}।"], full: ["Riya had an answer to everything that isn't your decision.", "जो आपका फैसला नहीं है, उस हर सवाल का जवाब रिया के पास था।"],
  minutes: ["If one message takes you", "अगर एक मैसेज में आपके"], minutes2: ["minutes, {n} messages take {h}.", "मिनट लगते हैं, तो {n} मैसेज में {h} लगते हैं।"], hm: ["{h} h {m} min", "{h} घंटा {m} मिनट"], forget: ["Close this office on this device", "इस डिवाइस से ऑफिस हटाइए"],
  neworder: ["There's a new order. I need your yes.", "नया ऑर्डर आया है। आपकी हां चाहिए।"], newask: ["A customer asked something I don't know.", "ग्राहक ने कुछ पूछा है जो मुझे नहीं पता।"], newdisc: ["A customer wants a discount.", "ग्राहक छूट मांग रहे हैं।"], newurgent: ["A customer has a complaint. Please look now.", "एक ग्राहक को शिकायत है। अभी देखिए।"],
  micno: ["The microphone isn't available here. Type it instead, or open this page in Chrome.", "यहां माइक नहीं चल रहा। लिख दीजिए, या Chrome में खोलिए।"],
};
const say = (k, v) => Lang.text(T, k, v).replaceAll("Riya", S?.staff.reception.en ?? "Riya").replaceAll("रिया", S?.staff.reception.hi ?? "रिया"), ORDER = ["manager", "reception", "sales", "accounts", "follow", "calls", "connect"];
const link = new URLSearchParams(location.hash.slice(1)), fromLink = link.get("k") || link.get("key");
if (fromLink) localStorage.setItem("office-key", fromLink);
const key = fromLink || localStorage.getItem("office-key") || "";
const api = (path, body) => call("/office" + path, { key, body });
let S = null, last = 0, tab = "manager", floor = null, drill = null, seen = new Set(), drafts = {}, qrShop = "", qrOffice = "", timer = 0, tgWait = 0;

// ---------- what the floor shows ----------
const plateLine = {
  manager: () => S.asks.length ? say("l_manager", { n: S.asks.length }) : say("l_manager0"), reception: () => say("l_reception", { n: S.today.alone }), sales: () => say("l_sales", { n: rupees(S.today.quoted) }),
  accounts: () => S.owed.total ? say("l_accounts", { n: rupees(S.owed.total) }) : say("l_accounts0"), follow: () => { const n = S.follow.filter(f => f.due).length; return n ? say("l_follow", { n }) : say("l_follow0"); },
  calls: () => S.calls.list.length ? say("l_calls", { n: S.calls.list.length }) : S.calls.messaged ? say("l_calls1", { n: S.calls.messaged }) : say("l_calls0"), connect: () => say("l_connect"),
};
const deskName = id => id === "manager" ? say("t_manager") : id === "connect" ? say("t_connect") : S.staff[id][Lang.now];
function paintFloor() {
  for (const id of Object.keys(DESKS)) floor.plates[id] = { name: id === "manager" ? say("you") : deskName(id), line: plateLine[id]() };
  floor.waiting = S.asks.length; floor.set({ name: S.shop.name, items: S.shop.items, lang: Lang.now });
  $("#floor").setAttribute("aria-label", ORDER.slice(0, 6).map(id => `${deskName(id)}: ${plateLine[id]()}`).join(". "));
}
const waitingAt = id => id === "manager" ? S.asks.length : id === "calls" ? S.calls.list.length : 0;
function paintTabs() {
  $("#tabs").replaceChildren(...ORDER.map(id => el("button", { role: "tab", "aria-selected": String(tab === id), onclick: () => show(id) },
    el("b", {}, deskName(id), waitingAt(id) ? el("em", {}, String(waitingAt(id))) : null), el("span", {}, plateLine[id]()))));
}
function show(id) { tab = id; if (id !== "practice") drill = null; paintTabs(); paintPanel(); if (innerWidth <= 980) $("#ledger").scrollIntoView({ behavior: calm.matches ? "auto" : "smooth", block: "start" }); }

// ---------- the panel ----------
function problem(where, e) { where.append(el("p", { class: "note bad", role: "alert" }, e.message)); }
async function act(button, job) {
  const box = button.closest("section,.entry,form") || $("#ledger"); box.querySelectorAll(".note.bad").forEach(n => n.remove()); button.disabled = true;
  try { await job(); } catch (e) { problem(box, e); } finally { button.disabled = false; }
}
function dictate(button, field, then) {
  if (Ear.live) { Ear.stop(); return; }
  if (!Ear.works) { flash(say("micno")); field.focus(); return; }
  speechSynthesis?.cancel(); button.classList.add("on"); const old = field.placeholder; field.placeholder = say("listening");
  Ear.start({ lang: Lang.now, onText: (done, live) => { field.value = [done, live].filter(Boolean).join(" "); field.dispatchEvent(new Event("input")); },
    onEnd: (bad, done) => { button.classList.remove("on"); field.placeholder = old; if (bad) flash(say("micno")); else if (done && then) then(); } });
}
const micFor = (field, then) => { const b = el("button", { type: "button", class: "mic", "aria-label": say("mic"), onclick: () => dictate(b, field, then) }); b.innerHTML = MIC; return b; };

function askCard(a) {
  const fresh = !seen.has(a.no); seen.add(a.no);
  const who = a.name || (a.phone ? "+" + a.phone : say("customer")), send = body => button => act(button, async () => { await api(`/asks/${a.no}`, body()); delete drafts[a.no]; await refresh(); });
  const card = el("div", { class: "entry" + (fresh ? " fresh" : "") }, el("div", { class: "who" }, el("span", {}, who), el("span", { class: "tag " + ({ urgent: "red", order: "green", booking: "green", discount: "gold" }[a.kind] || "") }, say(a.kind))),
    el("q", {}, ["order", "booking"].includes(a.kind) ? a.what : a.text));
  if (a.kind === "booking" && a.text !== a.what) card.append(el("p", { class: "small soft" }, `"${a.text}"`));
  if (["order", "booking"].includes(a.kind)) {
    const yes = send(() => ({ yes: true })), no = send(() => ({ yes: false }));
    card.append(el("div", { class: "row" }, el("button", { class: "yes grow", onclick: e => yes(e.currentTarget) }, say("yes")), el("button", { class: "no grow", onclick: e => no(e.currentTarget) }, say("no"))));
  } else {
    const field = el("input", { placeholder: say(a.kind === "discount" ? "offer" : "placeholder"), maxlength: "600", value: drafts[a.no] || "", oninput: e => { drafts[a.no] = e.target.value; } }), go = send(() => ({ text: field.value, yes: a.kind === "discount" ? true : null }));
    const button = el("button", {}, say("answer"));
    const form = el("form", { class: "row", onsubmit: e => { e.preventDefault(); go(button); } }, micFor(field), field, button);
    card.append(form);
    if (a.kind === "discount") { const no = send(() => ({ yes: false })); card.append(el("button", { class: "no", onclick: e => no(e.currentTarget) }, say("final"))); }
    if (a.kind === "question") card.append(el("p", { class: "small soft" }, say("learns")));
  }
  return card;
}
T.customer = ["Customer", "ग्राहक"];
function gapForm(g, after) {
  const field = el("input", { placeholder: say("placeholder"), maxlength: "600", value: drafts[g.topic] || "", oninput: e => { drafts[g.topic] = e.target.value; } }), button = el("button", {}, say("teach"));
  return el("form", { class: "entry", onsubmit: e => { e.preventDefault(); if (!field.value.trim()) return field.focus(); act(button, async () => { await api("/facts", { topic: g.topic, text: field.value }); delete drafts[g.topic]; await refresh(); after?.(g); }); } },
    el("div", { class: "who" }, el("label", {}, g[Lang.now]), g.count ? el("span", { class: "tag" }, say("gapcount", { n: g.count })) : null), el("div", { class: "row" }, micFor(field), field, button));
}
function copyRow(text) { const b = el("button", { class: "plain", onclick: async () => { await navigator.clipboard.writeText(text); b.textContent = say("copied"); setTimeout(() => { b.textContent = say("copy"); }, 1500); } }, say("copy")); return b; }
function qrBox(svg, ...beside) { const q = el("div"); q.innerHTML = svg; return el("div", { class: "qr" }, q, el("div", { style: "display:grid;gap:8px;min-width:0" }, ...beside)); }
const tryBox = () => qrBox(qrShop, el("p", {}, say("tryit")), S.same_wifi ? el("p", { class: "small soft" }, say("wifi")) : null, el("a", { href: `/try/${S.shop.code}`, target: "_blank", rel: "noopener" }, say("openchat")));

const PANEL = {
  manager: () => S.asks.length ? [el("section", {}, el("h2", {}, say("desk")), ...S.asks.map(askCard))] : [el("section", {}, el("h2", {}, say("t_manager")), el("p", {}, say("empty"))), el("section", { class: "entry" }, tryBox())],
  reception: () => [
    el("section", {}, el("h2", {}, deskName("reception")), el("p", {}, say("knows", { a: S.ready.answers, b: S.ready.of })), ...S.gaps.map(g => gapForm(g))),
    el("section", { class: "entry" }, el("h3", {}, say("share")), tryBox(), el("p", { style: "overflow-wrap:anywhere" }, S.link), ...(S.same_wifi ? [el("p", { class: "note" }, say("onlyhere"))] : [el("p", { class: "small soft" }, say("greeting")), el("textarea", { readonly: "", rows: "3", "aria-label": say("share") }, greeting()), copyRow(greeting())])),
    S.shop.taught.length ? el("section", { class: "entry" }, el("h3", {}, say("taught")), ...S.shop.taught.slice(-8).reverse().map(x => el("div", { class: "entry" }, el("p", { class: "soft" }, x.q), el("p", {}, x.answer)))) : null],
  sales: () => [el("section", {}, el("h2", {}, deskName("sales")), S.today.sold ? el("p", { class: "big" }, rupees(S.today.sold)) : null, S.today.sold ? el("p", { class: "soft" }, say("sold")) : null, el("h3", {}, say("rates")),
    S.shop.items.length ? el("table", {}, el("tbody", {}, ...S.shop.items.map(i => el("tr", {}, el("td", {}, i.name), el("td", {}, i.out ? el("span", { class: "tag red" }, say("over")) : rupees(i.price) + (i.unit ? " / " + i.unit : "")))))) : el("p", {}, say("norates")))],
  accounts: () => [el("section", {}, el("h2", {}, deskName("accounts")), S.owed.rows.length ? el("p", { class: "big" }, rupees(S.owed.total)) : el("p", {}, say("owed0")), S.owed.rows.length ? el("p", { class: "soft" }, say("owed")) : null),
    ...S.owed.rows.map(r => el("div", { class: "entry" }, el("div", { class: "who" }, el("span", {}, r.name), el("span", {}, rupees(r.amount))), el("p", { class: "small soft" }, ledger(r.blocked || r.why)),
      el("div", { class: "row" }, r.link ? el("button", { class: "plain", onclick: e => { window.open(r.link, "_blank", "noopener"); act(e.currentTarget, async () => { await api(`/reminded/${r.id}`, {}); await refresh(); }); } }, say("remind")) : null, el("button", { class: "yes", onclick: e => act(e.currentTarget, async () => { await api(`/paid/${r.id}`, {}); Sound.cash(); await refresh(); }) }, say("paid")))))],
  follow: () => [el("section", {}, el("h2", {}, deskName("follow")), el("p", {}, say("follow0"))), ...S.follow.slice(0, 20).map(f => el("div", { class: "entry" }, el("div", { class: "who" }, el("span", {}, f.name), f.due ? null : el("span", { class: "tag" }, say("tomorrow"))), el("p", {}, say("asked", { x: f.about })),
    f.link ? el("button", { class: "plain", onclick: e => { window.open(f.link, "_blank", "noopener"); act(e.currentTarget, async () => { await api("/followed", { thread_id: f.thread_id }); await refresh(); }); } }, say("remind")) : f.phone ? null : el("p", { class: "small soft" }, say("nophone"))))],
  calls: () => {
    const field = el("input", { type: "tel", inputmode: "tel", maxlength: "20", autocomplete: "off", placeholder: say("number"), "aria-label": say("number"), value: drafts.call || "", oninput: e => { drafts.call = e.target.value; } }), add = el("button", {}, say("add"));
    const done = c => e => act(e.currentTarget, async () => { await api(`/missed/${c.id}/done`, {}); await refresh(); }), when = c => new Date(c.at).toLocaleString(Lang.now === "hi" ? "hi-IN" : "en-IN", { weekday: "short", hour: "numeric", minute: "2-digit" });
    return [el("section", {}, el("h2", {}, deskName("calls")), el("p", {}, say("calls0"))),
      ...S.calls.list.map(c => el("div", { class: "entry" }, el("div", { class: "who" }, el("span", {}, c.phone), el("span", { class: "small soft" }, say("rang", { t: when(c) }))),
        el("div", { class: "caller" }, el("button", { class: "yes", onclick: e => { window.open(c.link, "_blank", "noopener"); done(c)(e); } }, say("sendwa")), el("a", { class: "call", href: "tel:" + c.phone }, say("callback")), el("button", { class: "plain", onclick: done(c) }, say("calldone"))))),
      el("form", { class: "entry", onsubmit: e => { e.preventDefault(); if (!field.value.trim()) return field.focus(); act(add, async () => { const r = await api("/missed", { phone: field.value }); drafts.call = ""; if (r.outcome === "skipped") throw new Error(say("addknown")); await refresh(); }); } }, el("h3", {}, say("addcall")), el("div", { class: "row" }, field, add)),
      el("section", { class: "entry" }, el("h3", {}, say("callauto")), el("p", { class: "small soft" }, say("callauto2")), el("p", { class: "small", style: "overflow-wrap:anywhere" }, S.calls.webhook), S.same_wifi ? el("p", { class: "note" }, say("callwifi")) : null, copyRow(S.calls.webhook))];
  },
  connect: () => {
    const c = S.channels, go = (path, body) => e => { const tabNow = window.open("about:blank"); act(e.currentTarget, async () => { try { const { url } = await api(path, body); if (tabNow) { tabNow.opener = null; tabNow.location = url; } else location.href = url; } catch (x) { tabNow?.close(); throw x; } }); };
    return [el("section", {}, el("h2", {}, say("cphone")), qrBox(qrOffice, el("p", {}, say("cphone2")))),
      el("section", { class: "entry" }, el("h3", {}, say("ctg")), el("p", {}, say("ctg2")), c.telegram.bot ? el("div", { style: "display:grid;gap:8px" }, el("p", { class: "note good" }, say("connected") + ": ", el("a", { href: "https://t.me/" + c.telegram.bot, target: "_blank", rel: "noopener" }, "@" + c.telegram.bot)), c.telegram.ready ? el("button", { class: "link", onclick: go("/telegram", {}) }, say("newphone")) : null) : c.telegram.owner ? el("p", { class: "note" }, say("makebot")) : c.telegram.ready ? el("button", { onclick: go("/telegram", {}) }, say("connect")) : el("p", { class: "note" }, say("server"))),
      el("section", { class: "entry" }, el("h3", {}, say("cwa")), el("p", {}, say("cwa2")), c.whatsapp.connected ? el("p", { class: "note good" }, say("connected") + (c.whatsapp.number ? ": " + c.whatsapp.number : "")) : c.whatsapp.ready ? el("div", { class: "row" }, el("button", { onclick: go("/whatsapp", { lang: Lang.now }) }, say("connect")), el("button", { class: "plain", onclick: e => act(e.currentTarget, async () => { const r = await api("/whatsapp/check", {}); if (!r.connected) throw new Error(say("notyet")); await refresh(); }) }, say("check"))) : el("p", { class: "note" }, say("server"))),
      el("section", { class: "entry" }, el("button", { class: "link", onclick: () => { localStorage.removeItem("office-key"); location.replace("/office"); } }, say("forget")))];
  },
  practice: () => {
    const r = drill.result, done = drill.done, max = Math.max(...Object.values(r.tally), 1), now = drill.tally, mins = Number(localStorage.getItem("office-minutes")) || 2, total = Math.round(mins * r.count);
    const time = el("b", {}, span(total)), field = el("input", { type: "number", min: "1", max: "30", value: String(mins), style: "width:72px;flex:none;min-width:0", "aria-label": say("minutes"), oninput: e => { const m = Math.min(30, Math.max(0, Number(e.target.value))); localStorage.setItem("office-minutes", m); time.textContent = span(Math.round(m * r.count)); } });
    const [a, b] = say("minutes2", { n: r.count, h: "\u0000" }).split("\u0000");
    return [el("section", {}, el("h2", {}, say("came", { n: r.count })), el("p", {}, say("took", { n: r.count, s: Math.max(0.01, r.ms / 1000).toFixed(2) })),
      el("div", { class: "bars" }, ...["answered", "yes", "ask", "urgent"].map(k => el("div", { class: k }, el("span", {}, say("r_" + k)), el("i", { style: `width:${now[k] / max * 100}%` }), el("b", {}, String(now[k]))))),
      done && drill.before !== null ? el("p", { class: "note good" }, say("before", { a: drill.before, b: r.tally.answered })) : null),
      done ? el("section", { class: "entry" }, el("div", { class: "row" }, el("span", {}, say("minutes")), field, el("span", {}, a, time, b))) : null,
      done ? el("section", { class: "entry" }, r.gaps.length ? el("h3", {}, say("gaps")) : el("p", { class: "note good" }, say("full")), ...r.gaps.filter(g => !drill.taught.has(g.topic)).slice(0, 4).map(g => gapForm(g, x => { drill.taught.add(x.topic); paintPanel(); })), el("button", { onclick: () => rush(r.tally.answered) }, say("again"))) : null];
  },
};
// The ledger's reasons arrive in English; say the common ones in Hindi.
const LEDGER = [[/^Due today$/, "आज का उधार"], [/^(\d+) days? late$/, "$1 दिन से बाकी"], [/^Contacted today$/, "आज याद दिलाया"], [/^Contacted (\d+) days? ago$/, "$1 दिन पहले याद दिलाया"], [/^Already had the .*$/, "याद दिला चुके हैं"],
  [/^No phone number saved\.$/, "फोन नंबर नहीं है। नीचे नाम और नंबर बोल दीजिए।"], [/^They asked you to stop.*$/, "इन्होंने मैसेज के लिए मना किया है। कॉल कीजिए।"]];
const ledger = text => { if (text === "No phone number saved." && Lang.now === "en") return "No phone number yet. Say the name and number below."; if (Lang.now === "en") return text; const hit = LEDGER.find(([r]) => r.test(text)); return hit ? text.replace(...hit) : text; };
const span = m => say("hm", { h: Math.floor(m / 60), m: m % 60 });
const greeting = () => Lang.now === "hi" ? `नमस्ते! ${S.shop.name} में आपका स्वागत है। दाम, समय या ऑर्डर के लिए यहां लिखिए, तुरंत जवाब मिलेगा: ${S.link}` : `Hello! Welcome to ${S.shop.name}. For prices, timings or an order, write here for an instant reply: ${S.link}`;
function paintPanel() {
  const box = $("#ledger"), typing = box.contains(document.activeElement) && ["INPUT", "TEXTAREA"].includes(document.activeElement.tagName) ? [...box.querySelectorAll("input,textarea")].indexOf(document.activeElement) : -1, at = box.scrollTop;
  box.replaceChildren(...PANEL[drill ? "practice" : tab]().filter(Boolean)); box.scrollTop = at;
  if (typing >= 0) { const f = box.querySelectorAll("input,textarea")[typing]; f?.focus(); if (f?.type === "text") f.setSelectionRange(f.value.length, f.value.length); }
}

// ---------- talking to the office ----------
let flashing = 0;
function flash(text, voice = false) { const p = $("#reply"); p.textContent = text; p.hidden = false; clearTimeout(flashing); flashing = setTimeout(() => { p.hidden = true; }, Math.max(4500, text.length * 75)); if (voice) Mouth.say(text, /[\u0900-\u097f]/.test(text) ? "hi" : Lang.now); }
async function tell() {
  const field = $("#say"), text = field.value.trim(); if (!text) { field.focus(); return; }
  $("#send").disabled = true;
  try { const r = await api("/say", { text, lang: Lang.now }); flash(r.text, true); if (r.done) field.value = ""; if (r.kind === "owed") tab = "accounts"; if (["price", "stock"].includes(r.kind)) tab = "sales"; drill = null; await refresh(); }
  catch (e) { flash(e.message); } finally { $("#send").disabled = false; }
}
async function rush(before = null) {
  $("#rush").disabled = true;
  try {
    const result = await api("/practice", { count: 50 });
    drill = { result, before, done: false, taught: new Set(), tally: { answered: 0, yes: 0, ask: 0, urgent: 0 } };
    $("#banner").textContent = say("practice"); $("#banner").hidden = false; paintPanel();
    if (innerWidth <= 980) $(".floor").scrollIntoView({ block: "start" });
    const mine = drill;
    floor.rush(result.customers, r => { mine.tally[r.result]++; if (drill === mine) paintPanel(); }, () => {
      mine.done = true; $("#banner").hidden = true; $("#rush").disabled = false; if (drill === mine) paintPanel(); Sound.cash();
      Mouth.say(say("came", { n: result.count }) + ". " + say("r_answered") + ": " + result.tally.answered + ".");
    });
  } catch (e) { $("#rush").disabled = false; $("#banner").hidden = true; flash(e.message); }
}

// ---------- keeping up ----------
async function refresh() {
  const first = !S, next = await api(`/state?since=${last}`), old = new Set((S?.asks || []).map(a => a.no)), fresh = next.asks.filter(a => !old.has(a.no));
  const shown = s => JSON.stringify([s.asks, s.owed, s.follow, s.calls, s.shop, s.ready, s.channels, s.today]), was = S && shown(S); S = next;
  if (!first) for (const e of next.events) floor?.event(e);
  last = next.last;
  if (first) S.asks.forEach(a => seen.add(a.no));
  document.title = (S.asks.length ? `(${S.asks.length}) ` : "") + S.shop.name;
  if (floor) {
    paintFloor();
    if (was !== shown(S)) { if (fresh.length && !first && !drill) { if (tab !== "manager" && !$("#ledger").contains(document.activeElement)) tab = "manager"; } paintTabs(); if (!drill) paintPanel(); }
    if (!first && fresh.length) setTimeout(() => Mouth.say(say({ order: "neworder", booking: "neworder", discount: "newdisc", urgent: "newurgent" }[fresh[0].kind] || "newask")), 1600);
    else if (!first && next.events.some(e => e.kind === "missed")) setTimeout(() => Mouth.say(say("newcall")), 1600);
  }
}
async function poll() {
  try { await refresh(); $("#office").removeAttribute("data-off"); } catch (e) { if (e.status === 401 || e.status === 403) return gate(e.message); flash(e.message); await new Promise(r => setTimeout(r, 4000)); }
  timer = setTimeout(poll, document.hidden ? 6000 : 1500);
}
function gate(extra = "") { clearTimeout(timer); $("#office").hidden = $("#shutter").hidden = true; $("#gate").hidden = false; $("#gateTitle").textContent = say("nokey"); $("#gateText").textContent = say("nokey2") + (extra ? ` (${extra})` : ""); }
function words() {
  document.documentElement.lang = Lang.now; $("#hear").textContent = say("report"); $("#rush").textContent = say("rush"); $("#sound").textContent = say(Mouth.on ? "soundOn" : "soundOff"); $("#sound").setAttribute("aria-pressed", Mouth.on);
  $("#lang").textContent = say("other"); const first = S?.shop.items.find(i => !i.out) || { name: Lang.now === "hi" ? "आटा" : "Atta", price: 45 }, hint = say("talk", { a: first.name, p: first.price }); $("#say").placeholder = hint; $("#say").setAttribute("aria-label", hint); $("#send").textContent = say("send"); $("#mic").setAttribute("aria-label", say("mic")); $("#pull").textContent = say("lift"); $("#shutterLine").textContent = say("ready", { n: Object.keys(S?.staff || {}).length || 5 });
  if (S && floor) { paintFloor(); paintTabs(); paintPanel(); }
}
async function begin() {
  if (!key) return gate();
  if (fromLink) history.replaceState(null, "", "/office" + location.hash);
  try { await refresh(); } catch (e) { return e.status === 404 ? location.replace("/team#key=" + encodeURIComponent(key)) : gate(e.status === 401 ? "" : e.message); }  // property, garments and the like have a team page
  const svg = async w => (await fetch("/office/qr?what=" + w, { headers: { "X-API-Key": key } })).text();
  [qrShop, qrOffice] = await Promise.all([svg("shop"), svg("office")]);
  $("#mic").innerHTML = MIC; $("#name").textContent = $("#shutterName").textContent = S.shop.name; $("#office").hidden = false;
  floor = new Floor($("#floor"), { onDesk: show }); words();
  const opened = "office-open-" + S.shop.code;
  if (!sessionStorage.getItem(opened)) {
    const shutter = $("#shutter"); shutter.hidden = false; $("#pull").focus(); let from = null;
    const lift = () => { if (shutter.classList.contains("up")) return; sessionStorage.setItem(opened, "1"); shutter.style.transform = ""; shutter.classList.add("up"); Sound.shutter(2.1); setTimeout(() => { shutter.hidden = true; Sound.bell(); const hello = Lang.now === "hi" ? `नमस्ते! ${S.shop.name} के नए ऑफिस में स्वागत है।` : `Welcome to the new office of ${S.shop.name}.`; floor.speak("reception", hello, 6, "us"); Mouth.say(hello); }, 2150); };
    shutter.addEventListener("pointerdown", e => { from = e.clientY; }); shutter.addEventListener("pointermove", e => { if (from !== null && !shutter.classList.contains("up")) { const up = Math.max(0, from - e.clientY); shutter.style.transform = `translateY(${-up}px)`; if (up > innerHeight * 0.22) { from = null; lift(); } } });
    addEventListener("pointerup", () => { if (from !== null && !shutter.classList.contains("up")) shutter.style.transform = ""; from = null; }); $("#pull").addEventListener("click", lift);
  }
  timer = setTimeout(poll, 1500);
}
$("#lang").onclick = () => { Lang.set(Lang.now === "hi" ? "en" : "hi"); words(); };
$("#sound").onclick = () => { Mouth.on = !Mouth.on; words(); };
$("#hear").onclick = async () => { try { flash((await api(`/report?lang=${Lang.now}`)).text, true); } catch (e) { flash(e.message); } };
$("#rush").onclick = () => rush();
$("#mic").onclick = () => dictate($("#mic"), $("#say"), tell);
$("#talk").onsubmit = e => { e.preventDefault(); tell(); };
begin();
