// Shared by /launch, /office and /try: calls, speech in and out, and sounds made on the spot (no files to download).
"use strict";
const $ = (s, root = document) => root.querySelector(s);

function el(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k in node && typeof v !== "string") node[k] = v;
    else node.setAttribute(k, v);
  }
  node.append(...kids.filter(k => k !== null && k !== undefined && k !== false));
  return node;
}

async function call(path, { key = "", body, method } = {}) {
  let r;
  try {
    r = await fetch(path, {
      method: method || (body ? "POST" : "GET"),
      headers: { ...(key ? { "X-API-Key": key } : {}), ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw Object.assign(new Error("No connection to the server. Check the internet and try again."), { status: 0 });
  }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const why = typeof data.detail === "string" ? data.detail : "That didn't work. Check what you entered.";
    throw Object.assign(new Error(why), { status: r.status });
  }
  return data;
}

const Lang = {
  now: localStorage.getItem("office-lang") === "en" ? "en" : "hi",
  set(v) { this.now = v; localStorage.setItem("office-lang", v); document.documentElement.lang = v; },
  // {"key": ["English", "हिन्दी"]}
  text(table, key, values = {}) {
    const pair = table[key];
    if (!pair) return key;
    return (this.now === "hi" ? pair[1] : pair[0]).replace(/\{(\w+)\}/g, (_, k) => values[k] ?? "");
  },
};

// ---------- listening ----------
const Ear = {
  kind: window.SpeechRecognition || window.webkitSpeechRecognition,
  live: null,
  get works() { return Boolean(this.kind) && window.isSecureContext; },
  // onText(finalText, stillSpeaking) ; onEnd(problem)
  start({ lang, long = false, onText, onEnd }) {
    this.stop();
    const r = new this.kind();
    let done = "", stopped = false, problem = "";
    r.lang = lang === "en" ? "en-IN" : "hi-IN";
    r.interimResults = true;
    r.continuous = long;
    r.onresult = e => {
      let fresh = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        if (e.results[i].isFinal) done += (done ? ". " : "") + e.results[i][0].transcript.trim();
        else fresh += e.results[i][0].transcript;
      }
      onText(done, fresh.trim());
    };
    r.onerror = e => { if (!["no-speech", "aborted"].includes(e.error)) { problem = e.error; stopped = true; } };
    r.onend = () => {
      if (long && !stopped) { try { r.start(); return; } catch { /* the browser refused; finish */ } }
      if (this.live === handle) this.live = null;
      onEnd(problem, done);
    };
    const handle = { stop() { stopped = true; r.stop(); } };
    this.live = handle;
    r.start();
    return handle;
  },
  stop() { this.live?.stop(); this.live = null; },
};

// ---------- speaking ----------
const Mouth = {
  get on() { return localStorage.getItem("office-sound") !== "off"; },
  set on(v) { localStorage.setItem("office-sound", v ? "on" : "off"); if (!v) speechSynthesis?.cancel(); },
  say(text, lang = Lang.now) {
    if (!this.on || !window.speechSynthesis) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    const want = lang === "hi" ? "hi" : "en";
    const voices = speechSynthesis.getVoices();
    u.voice = voices.find(v => v.lang === `${want}-IN` && /natural|neerja|swara|google/i.test(v.name)) || voices.find(v => v.lang === `${want}-IN`) || voices.find(v => v.lang.startsWith(want)) || null;
    u.lang = `${want}-IN`;
    speechSynthesis.speak(u);
  },
};
window.speechSynthesis?.getVoices();

const Sound = {
  ctx: null,
  ready() { this.ctx ||= new (window.AudioContext || window.webkitAudioContext)(); this.ctx.resume(); return this.ctx; },
  tone(freq, at, length, level = 0.12, type = "sine") {
    const c = this.ready(), o = c.createOscillator(), g = c.createGain(), t = c.currentTime + at;
    o.type = type; o.frequency.value = freq;
    g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(level, t + 0.008); g.gain.exponentialRampToValueAtTime(0.0001, t + length);
    o.connect(g).connect(c.destination); o.start(t); o.stop(t + length + 0.05);
  },
  bell() { if (Mouth.on) try { this.tone(1568, 0, 1.1); this.tone(3136, 0, 0.6, 0.05); this.tone(4186, 0, 0.35, 0.03); } catch { /* sound is a nicety */ } },
  ring() { if (Mouth.on) try { for (const at of [0, 0.5]) for (let i = 0; i < 6; i++) this.tone(i % 2 ? 1180 : 940, at + i * 0.055, 0.07, 0.07, "triangle"); } catch { /* same */ } },
  tick() { if (Mouth.on) try { this.tone(620, 0, 0.07, 0.05, "triangle"); } catch { /* same */ } },
  cash() { if (Mouth.on) try { [1047, 1319, 1568, 2093].forEach((f, i) => this.tone(f, i * 0.09, 0.5, 0.08)); } catch { /* same */ } },
  shutter(seconds) {
    if (!Mouth.on) return;
    try {
      const c = this.ready(), n = Math.floor(c.sampleRate * seconds), b = c.createBuffer(1, n, c.sampleRate), d = b.getChannelData(0);
      for (let i = 0; i < n; i++) {
        const t = i / c.sampleRate, slat = Math.pow(Math.max(0, Math.sin(t * 2 * Math.PI * (9 + 8 * t / seconds))), 6);
        d[i] = (Math.random() * 2 - 1) * (0.10 + 0.5 * slat) * Math.min(1, t * 8) * Math.min(1, (seconds - t) * 5);
      }
      const s = c.createBufferSource(), f = c.createBiquadFilter(), g = c.createGain();
      f.type = "bandpass"; f.frequency.value = 900; f.Q.value = 0.7; g.gain.value = 0.35;
      s.buffer = b; s.connect(f).connect(g).connect(c.destination); s.start();
    } catch { /* same */ }
  },
};

const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
const rupees = n => "₹" + Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 });
const MIC = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 15a4 4 0 0 0 4-4V6a4 4 0 0 0-8 0v5a4 4 0 0 0 4 4Zm7-4a1 1 0 1 0-2 0 5 5 0 0 1-10 0 1 1 0 1 0-2 0 7 7 0 0 0 6 6.9V21a1 1 0 1 0 2 0v-3.1A7 7 0 0 0 19 11Z"/></svg>';
document.documentElement.lang = Lang.now;
