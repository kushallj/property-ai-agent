// The quick start at /start. Talks only to this server, with the platform key kept in this browser tab.
(function () {
  const $ = (id) => document.getElementById(id);
  const T = {
    en: {
      title: 'Open a new office in ten minutes', sub: 'Paste what the business already has. The team sets itself up while you talk to the owner.',
      keyph: 'Platform key (ADMIN_API_KEY)', unlock: 'Unlock', s1: 'Tell us about the business',
      s1hint: 'Their WhatsApp Business profile, Google listing, visiting card or price list. Hindi or English. Or press the mic and say it.',
      mic: 'Speak instead', micOn: 'Listening… press to stop', name: 'Business name', trade: 'Business type', t_real_estate: 'Property',
      t_garments: 'Garments', t_jewellery: 'Jewellery', t_construction: 'Building materials', owner: "Owner's personal WhatsApp (for approvals)",
      ownerHint: "This number came from the text. If it is the shop's own WhatsApp, put the owner's personal number here: the office can't send approvals to itself.",
      assistant: "Assistant's name", sample: 'Start with sample listings for the demo', create: 'Open the office', creating: 'Opening…',
      s2: 'Connect WhatsApp', s2hint: 'The owner scans this with their phone camera and logs in with Facebook. They can keep using the WhatsApp Business app on the same number.',
      waLink: 'Show the WhatsApp QR code', waScan: "Scan with the phone that has the business's WhatsApp.", openLink: 'Or open the link',
      waiting: 'Waiting for the phone…', manual: 'The number is already on our own Meta app', pnid: 'Phone number ID',
      token: "Access token (blank = platform's)", save: 'Save', s3: 'Telegram bot (optional)',
      s3hint: "Two taps on the owner's phone make the business its own Telegram bot. No token to copy.", tgLink: 'Show the Telegram QR code',
      tgScan: 'Scan, press Start, then press “Create my business bot”.', s4: 'Ask the assistant something',
      s4hint: 'Let the owner try it. Nothing is sent to anyone.', tryph: 'Type like a customer would', send: 'Send', s5: 'The office is open',
      keyOnce: 'The owner’s key, shown only now. They use it at /office and /admin.',
      missedHint: "For missed-call WhatsApps, paste this into their phone system's missed-call webhook:", seeOffice: 'Open their office view',
      again: 'Set up another business', noBiz: 'Your new office', timerIdle: 'setup time', timerLive: 'to open the office',
      found: { hours: 'Hours', closed: 'Weekly off', address: 'Address', city: 'City', upi: 'UPI', gstin: 'GSTIN', instagram: 'Instagram', website: 'Website', items: 'priced items', answers: 'answers ready' },
      missing: 'not found', joined: (a) => `${a.name} took the ${a.role_en} desk`, waDone: 'WhatsApp connected', tgDone: (u) => `Telegram bot @${u} is answering`,
      tested: 'First answer given', live: (m, s) => `Open in ${m} min ${s} s. The owner just got a WhatsApp from their new office.`,
      noKey: 'Paste the platform key first.', notSet: 'Not switched on yet', tries: { real_estate: ['2BHK under 80 lakh?', 'Kab khulte ho?', 'Where is your office?'],
        garments: ['Kurti ka rate kya hai?', 'What are your timings?', 'Where is your shop?'], jewellery: ['Do you have silver payal?', 'Kab khulte ho?', 'Where is your shop?'],
        construction: ['Cement rate?', 'What are your timings?', 'Where are you located?'] },
      aiNote: 'Saved answers work already. Connect an AI model on the server for every other question.',
    },
    hi: {
      title: 'दस मिनट में नया ऑफ़िस खोलिए', sub: 'बिज़नेस के पास जो जानकारी है, वही चिपका दीजिए। आप मालिक से बात कीजिए, टीम अपने आप तैयार हो जाएगी।',
      keyph: 'प्लेटफ़ॉर्म की (ADMIN_API_KEY)', unlock: 'खोलें', s1: 'बिज़नेस के बारे में बताइए',
      s1hint: 'WhatsApp Business प्रोफ़ाइल, Google लिस्टिंग, विज़िटिंग कार्ड या रेट लिस्ट। हिंदी या English। या माइक दबाकर बोलिए।',
      mic: 'बोलकर बताइए', micOn: 'सुन रहे हैं… रोकने के लिए दबाइए', name: 'बिज़नेस का नाम', trade: 'बिज़नेस का प्रकार', t_real_estate: 'प्रॉपर्टी',
      t_garments: 'कपड़ा', t_jewellery: 'ज्वेलरी', t_construction: 'बिल्डिंग मटीरियल', owner: 'मालिक का निजी WhatsApp (मंज़ूरी के लिए)',
      ownerHint: 'यह नंबर ऊपर के टेक्स्ट से लिया है। अगर यह दुकान का ही WhatsApp है, तो मालिक का निजी नंबर डालिए: ऑफ़िस ख़ुद को मंज़ूरी नहीं भेज सकता।',
      assistant: 'असिस्टेंट का नाम', sample: 'डेमो के लिए सैंपल लिस्टिंग डालें', create: 'ऑफ़िस खोलें', creating: 'खुल रहा है…',
      s2: 'WhatsApp जोड़िए', s2hint: 'मालिक अपने फ़ोन के कैमरे से स्कैन करें और Facebook से लॉग इन करें। वही नंबर WhatsApp Business ऐप में भी चलता रहेगा।',
      waLink: 'WhatsApp QR कोड दिखाएँ', waScan: 'उस फ़ोन से स्कैन कीजिए जिसमें बिज़नेस का WhatsApp है।', openLink: 'या लिंक खोलिए',
      waiting: 'फ़ोन का इंतज़ार…', manual: 'नंबर पहले से हमारे Meta ऐप पर है', pnid: 'फ़ोन नंबर ID', token: 'ऐक्सेस टोकन (ख़ाली = प्लेटफ़ॉर्म का)',
      save: 'सेव करें', s3: 'Telegram बॉट (चाहें तो)', s3hint: 'मालिक के फ़ोन पर दो टैप, और बिज़नेस का अपना Telegram बॉट तैयार। कोई टोकन कॉपी नहीं करना।',
      tgLink: 'Telegram QR कोड दिखाएँ', tgScan: 'स्कैन करें, Start दबाएँ, फिर “मेरा बॉट बनाओ” दबाएँ।', s4: 'असिस्टेंट से कुछ पूछिए',
      s4hint: 'मालिक ख़ुद आज़माकर देखें। किसी को कुछ नहीं भेजा जाता।', tryph: 'ग्राहक की तरह लिखिए', send: 'भेजें', s5: 'ऑफ़िस खुल गया',
      keyOnce: 'मालिक की की, सिर्फ़ अभी दिखेगी। इससे वे /office और /admin खोलेंगे।',
      missedHint: 'मिस्ड कॉल पर WhatsApp के लिए, यह पता उनके फ़ोन सिस्टम के मिस्ड-कॉल वेबहुक में डालिए:', seeOffice: 'उनका ऑफ़िस देखें',
      again: 'अगला बिज़नेस जोड़ें', noBiz: 'आपका नया ऑफ़िस', timerIdle: 'सेटअप का समय', timerLive: 'में ऑफ़िस खुला',
      found: { hours: 'समय', closed: 'साप्ताहिक छुट्टी', address: 'पता', city: 'शहर', upi: 'UPI', gstin: 'GSTIN', instagram: 'Instagram', website: 'वेबसाइट', items: 'रेट वाले आइटम', answers: 'जवाब तैयार' },
      missing: 'नहीं मिला', joined: (a) => `${a.name} ने ${a.role_hi} की डेस्क संभाली`, waDone: 'WhatsApp जुड़ गया', tgDone: (u) => `Telegram बॉट @${u} जवाब दे रहा है`,
      tested: 'पहला जवाब दे दिया', live: (m, s) => `${m} मिनट ${s} सेकंड में ऑफ़िस खुला। मालिक को उनके नए ऑफ़िस से WhatsApp मिल गया है।`,
      noKey: 'पहले प्लेटफ़ॉर्म की डालिए।', notSet: 'अभी चालू नहीं', tries: null,
      aiNote: 'पक्के जवाब अभी से काम करते हैं। बाक़ी सवालों के लिए सर्वर पर AI मॉडल जोड़िए।',
    },
  };
  T.hi.tries = T.en.tries;
  let lang = 'en', key = sessionStorage.getItem('platformKey') || '', read = null, tid = null, record = null, nameTouched = false;
  let base = 0, baseAt = 0, live = false, poll = null, debounce = null, recognition = null;
  const t = (k) => T[lang][k];

  function apply() {
    document.documentElement.lang = lang;
    document.querySelectorAll('[data-t]').forEach((n) => { const v = t(n.dataset.t); if (typeof v === 'string') n.textContent = v; });
    document.querySelectorAll('[data-tp]').forEach((n) => { const v = t(n.dataset.tp); if (typeof v === 'string') n.placeholder = v; });
    document.querySelectorAll('.lang button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.lang === lang)));
    showFound();
    drawFloor();
    tries();
  }

  function error(msg) {
    const e = $('error');
    e.hidden = !msg;
    e.textContent = msg || '';
  }

  async function api(path, body, method) {
    if (!key) throw new Error(t('noKey'));
    const r = await fetch(path, { method: method || (body ? 'POST' : 'GET'), headers: { 'X-API-Key': key, 'Content-Type': 'application/json' },
      body: body ? JSON.stringify(body) : undefined });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Error ${r.status}`);
    return data;
  }

  function feed(line) {
    const f = $('feed');
    const row = document.createElement('div');
    const time = document.createElement('time');
    time.textContent = clock(elapsed());
    const span = document.createElement('span');
    span.textContent = line;
    row.append(time, span);
    f.prepend(row);
    while (f.children.length > 6) f.lastChild.remove();
  }

  // ---------- the office ----------
  let desks = [];
  function drawFloor() {
    const team = (record && record.team) || (read && read.team) || [];
    if (!team.length) {
      $('floor').textContent = '';
      return;
    }
    const lit = new Set(desks.filter((d) => d.state === 'working').map((d) => d.key));
    desks = team.map((a) => ({ ...a, state: lit.has(a.key) ? 'working' : 'idle', line_en: lit.has(a.key) ? a.does_en.split(',')[0] : '', line_hi: lit.has(a.key) ? a.does_hi.split(',')[0] : '' }));
    Floor.draw($('floor'), desks, lang);
  }

  function hire(team) {
    desks = team.map((a) => ({ ...a, state: 'idle' }));
    Floor.draw($('floor'), desks, lang);
    team.forEach((a, i) => setTimeout(() => {
      desks[i].state = 'working';
      Floor.light($('floor'), a.key, true);
      feed(T[lang].joined(a));
    }, 500 + i * 520));
  }

  // ---------- timer ----------
  function elapsed() {
    if (!tid) return 0;
    return live ? base : base + Math.floor((Date.now() - baseAt) / 1000);
  }
  function clock(s) {
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  }
  setInterval(() => {
    const n = $('timer');
    n.firstChild.textContent = clock(elapsed());
  }, 500);

  // ---------- step 1: read ----------
  function showFound() {
    const box = $('found');
    box.textContent = '';
    if (!read) return;
    const p = read.profile, F = T[lang].found;
    const bits = [['hours', p.hours], ['closed', (p.closed_on || []).join(', ')], ['address', p.address], ['city', p.city], ['upi', p.upi],
      ['gstin', p.gstin], ['instagram', p.instagram && '@' + p.instagram], ['website', p.website]];
    for (const [k, v] of bits) {
      if (!v && !['hours', 'address'].includes(k)) continue;
      const s = document.createElement('span');
      if (!v) s.className = 'miss';
      s.textContent = `${F[k]}: ${v || T[lang].missing}`;
      box.appendChild(s);
    }
    for (const [n, label] of [[(p.items || []).length, F.items], [read.answers, F.answers]]) {
      const s = document.createElement('span');
      s.textContent = `${n} ${label}`;
      box.appendChild(s);
    }
  }

  async function readNow() {
    const text = $('text').value;
    if (!text.trim()) return;
    try {
      read = await api('/platform/onboarding/read', { text });
      error('');
    } catch (e) {
      error(e.message);
      return;
    }
    const p = read.profile;
    if (!nameTouched && p.name) $('name').value = p.name;
    $('trade').value = p.trade;
    if (!$('owner').value && p.phones && p.phones[0]) { $('owner').value = p.phones[0]; $('ownerHint').hidden = false; }
    if (p.language === 'hi' && lang === 'en' && !sessionStorage.getItem('langChosen')) {
      lang = 'hi';
    }
    $('sampleRow').hidden = p.trade !== 'real_estate';
    bizTitle();
    apply();
    canCreate();
  }

  function canCreate() {
    $('create').disabled = !!tid || !$('name').value.trim(); // one business per page: "Set up another business" starts a new one
  }

  function bizTitle() {
    const n = $('name').value.trim();
    $('biz').textContent = n || t('noBiz');
    $('biz').classList.toggle('empty', !n);
  }

  async function create() {
    if (tid) return;
    const btn = $('create');
    btn.disabled = true;
    btn.textContent = t('creating');
    try {
      const profile = read ? { ...read.profile } : null;
      record = await api('/platform/onboarding', {
        text: $('text').value, profile, name: $('name').value.trim(), trade: $('trade').value, owner_whatsapp: $('owner').value.trim() || null,
        assistant_name: $('assistant').value.trim() || 'Riya', language: lang, sample_listings: $('sample').checked,
      });
    } catch (e) {
      error(e.message);
      btn.disabled = false;
      btn.textContent = t('create');
      return;
    }
    error('');
    tid = record.tenant;
    base = record.seconds;
    baseAt = Date.now();
    $('tenantKey').textContent = record.api_key;
    $('missedUrl').textContent = record.missed_call_webhook;
    $('officeLink').href = '/office#key=' + encodeURIComponent(record.api_key); // the office page reads it once and removes it
    btn.textContent = t('create');
    hire(record.team);
    steps(record);
    if (!record.channels.telegram) {
      $('tgLink').disabled = true;
      $('tgLink').textContent = `${t('tgLink')} · ${t('notSet')}`;
    }
    poll = setInterval(refresh, 4000);
  }

  // ---------- progress ----------
  function steps(r) {
    const done = Object.fromEntries(r.steps.map((s) => [s.step, !!s.done_at]));
    const set = (id, isDone, open) => {
      const li = $(id);
      li.classList.toggle('done', isDone);
      li.classList.toggle('locked', !open && !isDone);
      li.classList.toggle('current', open && !isDone);
    };
    set('s-profile', true, false);
    set('s-whatsapp', done.whatsapp, true);
    set('s-telegram', done.telegram, true);
    set('s-test', done.test && !(r.next === 'test' && !r.live), true);  // one more try stores a step that was missed
    set('s-live', r.live, r.live);
    if (done.whatsapp) $('waQr').hidden = true;
    if (done.telegram) $('tgQr').hidden = true;
  }

  async function refresh() {
    if (!tid) return;
    let r;
    try {
      r = await api(`/platform/onboarding/${encodeURIComponent(tid)}`);
    } catch (e) {
      return;
    }
    if (r.whatsapp_connected && !record.whatsapp_connected) feed(t('waDone'));
    if (r.telegram_connected && !record.telegram_connected) feed(T[lang].tgDone(r.telegram_bot || ''));
    record = { ...record, ...r };
    base = r.seconds;
    baseAt = Date.now();
    steps(r);
    if (r.live) goLive(r);
  }

  function goLive(r) {
    if (live) return;
    live = true;
    base = r.seconds;
    clearInterval(poll);
    $('timerLabel').textContent = t('timerLive');
    $('liveLine').textContent = T[lang].live(Math.floor(r.seconds / 60), r.seconds % 60);
    desks.forEach((d, i) => setTimeout(() => Floor.light($('floor'), d.key, true), i * 120));
    $('s-live').scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  // ---------- step 2 and 3: channels ----------
  function showQr(box, linkEl, data, url) {
    box.querySelector('.code').innerHTML = data.qr; // an SVG made by this server from the link
    linkEl.href = url;
    box.hidden = false;
  }

  async function waLink() {
    try {
      const d = await api(`/platform/onboarding/${encodeURIComponent(tid)}/whatsapp-link`, { language: lang });
      showQr($('waQr'), $('waOpen'), d, d.url);
      error('');
    } catch (e) {
      error(e.message);
    }
  }

  async function waManual() {
    try {
      const r = await api(`/platform/onboarding/${encodeURIComponent(tid)}/whatsapp-manual`, {
        phone_number_id: $('pnid').value.trim(), whatsapp_token: $('watoken').value.trim() || null });
      error('');
      $('watoken').value = '';
      feed(t('waDone'));
      record = { ...record, ...r };
      steps(r);
      if (r.live) goLive(r);
    } catch (e) {
      error(e.message);
    }
  }

  async function tgLink() {
    try {
      const d = await api(`/platform/onboarding/${encodeURIComponent(tid)}/telegram-link`, {});
      showQr($('tgQr'), $('tgOpen'), d, d.start);
      error('');
    } catch (e) {
      error(e.message);
    }
  }

  // ---------- step 4: try ----------
  function tries() {
    const box = $('tries');
    box.textContent = '';
    for (const q of (T[lang].tries[$('trade').value] || [])) {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = q;
      b.onclick = () => ask(q);
      box.appendChild(b);
    }
  }

  function bubble(text, who) {
    const b = document.createElement('div');
    b.className = `bubble ${who}`;
    b.textContent = text;
    $('chat').appendChild(b);
    $('chat').scrollTop = $('chat').scrollHeight;
  }

  async function ask(q) {
    if (!tid || !q.trim()) return;
    bubble(q, 'me');
    try {
      const r = await api(`/platform/onboarding/${encodeURIComponent(tid)}/try`, { message: q });
      bubble(r.reply || t('aiNote'), 'bot');
      if (r.reply && !(record.steps || []).find((s) => s.step === 'test' && s.done_at)) feed(t('tested'));
      record = { ...record, ...r.progress };
      steps(r.progress);
      if (r.progress.live) goLive(r.progress);
    } catch (e) {
      bubble(e.message, 'bot');
    }
  }

  // ---------- mic ----------
  function mic() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      error('This browser has no speech typing. Try Chrome on Android.');
      return;
    }
    if (recognition) {
      recognition.stop();
      return;
    }
    recognition = new SR();
    recognition.lang = lang === 'hi' ? 'hi-IN' : 'en-IN';
    recognition.continuous = true;
    recognition.onresult = (ev) => {
      for (let i = ev.resultIndex; i < ev.results.length; i++) if (ev.results[i].isFinal) $('text').value += (ev.results[i][0].transcript.trim() + '\n');
      clearTimeout(debounce);
      debounce = setTimeout(readNow, 400);
    };
    recognition.onend = () => { recognition = null; $('mic').textContent = t('mic'); };
    recognition.start();
    $('mic').textContent = t('micOn');
  }

  // ---------- wiring ----------
  document.querySelectorAll('.lang button').forEach((b) => b.addEventListener('click', () => {
    lang = b.dataset.lang;
    sessionStorage.setItem('langChosen', '1');
    apply();
  }));
  $('saveKey').onclick = () => {
    key = $('key').value.trim();
    sessionStorage.setItem('platformKey', key);
    $('keybar').hidden = !!key;
    readNow();
  };
  $('keybar').hidden = !!key;
  $('text').addEventListener('input', () => { clearTimeout(debounce); debounce = setTimeout(readNow, 350); });
  $('name').addEventListener('input', () => { nameTouched = true; bizTitle(); canCreate(); });
  $('owner').addEventListener('input', () => { $('ownerHint').hidden = true; });
  $('trade').addEventListener('change', () => { $('sampleRow').hidden = $('trade').value !== 'real_estate'; tries(); });
  $('create').onclick = create;
  $('waLink').onclick = waLink;
  $('waManual').onclick = waManual;
  $('tgLink').onclick = tgLink;
  $('mic').onclick = mic;
  $('tryForm').addEventListener('submit', (e) => { e.preventDefault(); const q = $('tryText').value; $('tryText').value = ''; ask(q); });
  $('again').onclick = () => location.reload();
  apply();
})();
