// The office floor. Every customer, slip of paper and ring of the bell is a real event from the server, except during a
// practice rush, which the page labels as practice.
"use strict";

const PAINT = {
  wallA: "#d9ebe0", wallB: "#c8dfd2", dadoA: "#5f9f8b", dadoB: "#4d8c78", line: "#2f6253", tileA: "#eef1ec", tileB: "#dbe2db", grout: "#c3ccc4", edge: "#98a79d",
  woodTop: "#c98f55", woodL: "#9a6434", woodR: "#b0763f", ink: "#1c2540", blue: "#1b3a8c", yellow: "#ffc83d", red: "#b3202a", green: "#1f8a5b", paper: "#fbfdfc",
};
const SKIN = ["#8d5a3b", "#a8714a", "#c08a5f", "#d6a47a"];
const CLOTH = ["#e0524d", "#2f7fd1", "#f08a24", "#3a9d6a", "#8b5cc4", "#d14b8f", "#3c4f76", "#0f9aa8"];
const DESKS = {
  reception: { x: 3.1, y: 6.0, w: 2.3, look: "riya" },
  sales: { x: 7.0, y: 6.8, w: 1.9, look: "arjun" },
  accounts: { x: 1.9, y: 2.0, w: 1.9, look: "munim" },
  follow: { x: 8.9, y: 1.5, w: 1.9, look: "meera" },
  calls: { x: 8.8, y: 4.7, w: 1.7, look: "kabir" },
  manager: { x: 5.3, y: 3.1, w: 2.1, look: "owner" },
};
const DOOR = { x: 0.1, y: 7.9 };
const ROOM = { w: 11, d: 9 };

class Floor {
  constructor(canvas, { onDesk }) {
    this.c = canvas; this.g = canvas.getContext("2d"); this.back = document.createElement("canvas");
    this.people = []; this.slips = []; this.bubbles = new Map(); this.busy = {}; this.plates = {}; this.info = { name: "", items: [], lang: "hi" };
    this.queue = []; this.bell = this.ring = 0; this.waiting = 0; this.t0 = performance.now(); this.hover = "";
    canvas.addEventListener("click", e => { const d = this.at(e); if (d) onDesk(d); });
    canvas.addEventListener("pointermove", e => { this.hover = this.at(e); canvas.style.cursor = this.hover ? "pointer" : ""; });
    new ResizeObserver(() => this.size()).observe(canvas.parentElement);
    this.size();
    const loop = now => { if (!document.hidden) this.frame(now); requestAnimationFrame(loop); };
    requestAnimationFrame(loop);
  }

  // ---------- geometry: x runs right and down, y runs left and down, z is up ----------
  size() {
    const w = this.c.parentElement.clientWidth, h = this.c.parentElement.clientHeight, r = Math.min(window.devicePixelRatio || 1, 2);
    if (!w || !h) return;
    for (const c of [this.c, this.back]) { c.width = w * r; c.height = h * r; }
    this.r = r; this.w = w; this.h = h;
    this.u = Math.min(w / (ROOM.w + ROOM.d + 0.6), h / ((ROOM.w + ROOM.d) / 2 + 4.1));
    this.ox = w / 2 + (ROOM.d - ROOM.w) * this.u / 2;
    this.oy = (h - this.u * ((ROOM.w + ROOM.d) / 2 + 4.1)) / 2 + this.u * 3.75;
    this.static();
  }
  p(x, y, z = 0) { return [this.ox + (x - y) * this.u, this.oy + (x + y) * this.u / 2 - z * this.u]; }
  poly(g, pts, fill, stroke) {
    g.beginPath(); pts.forEach((q, i) => i ? g.lineTo(...q) : g.moveTo(...q)); g.closePath();
    if (fill) { g.fillStyle = fill; g.fill(); }
    if (stroke) { g.strokeStyle = stroke; g.lineWidth = Math.max(0.6, this.u * 0.02); g.stroke(); }
  }
  box(g, x, y, z, w, d, h, top, left, right) {
    const P = (a, b, c) => this.p(a, b, c);
    this.poly(g, [P(x, y + d, z), P(x + w, y + d, z), P(x + w, y + d, z + h), P(x, y + d, z + h)], left);
    this.poly(g, [P(x + w, y, z), P(x + w, y + d, z), P(x + w, y + d, z + h), P(x + w, y, z + h)], right);
    this.poly(g, [P(x, y, z + h), P(x + w, y, z + h), P(x + w, y + d, z + h), P(x, y + d, z + h)], top);
  }
  // Draw on a wall as if it were flat. side "x" is the right-hand wall, "y" the left-hand wall.
  wall(g, side, along, up, draw) {
    g.save();
    const [sx, sy] = side === "x" ? this.p(along, 0, up) : this.p(0, along, up);
    g.transform(1, side === "x" ? 0.5 : -0.5, 0, 1, sx, sy);
    draw(g, this.u); g.restore();
  }
  font(px, weight = 700) { return `${weight} ${Math.max(6, px).toFixed(1)}px "Nirmala UI","Noto Sans Devanagari","Kohinoor Devanagari",system-ui,sans-serif`; }

  // ---------- the room, redrawn only when something on it changes ----------
  set(info) { const was = JSON.stringify(this.info); Object.assign(this.info, info); if (JSON.stringify(this.info) !== was) this.static(); }
  static() {
    if (!this.u) return;
    const g = this.back.getContext("2d"), u = this.u, P = (x, y, z) => this.p(x, y, z), { w, d } = ROOM, H = 3.55, D = 1.25;
    g.setTransform(this.r, 0, 0, this.r, 0, 0); g.clearRect(0, 0, this.w, this.h);
    this.poly(g, [P(0, 0, D), P(w, 0, D), P(w, 0, H), P(0, 0, H)], PAINT.wallA);
    this.poly(g, [P(0, 0, 0), P(w, 0, 0), P(w, 0, D), P(0, 0, D)], PAINT.dadoA);
    this.poly(g, [P(0, 0, D), P(0, d, D), P(0, d, H), P(0, 0, H)], PAINT.wallB);
    this.poly(g, [P(0, 0, 0), P(0, d, 0), P(0, d, D), P(0, 0, D)], PAINT.dadoB);
    for (const q of [[P(0, 0, D), P(w, 0, D)], [P(0, 0, D), P(0, d, D)]]) { g.beginPath(); g.moveTo(...q[0]); g.lineTo(...q[1]); g.strokeStyle = PAINT.line; g.lineWidth = u * 0.07; g.stroke(); }
    for (let x = 0; x < w; x++) for (let y = 0; y < d; y++) this.poly(g, [P(x, y), P(x + 1, y), P(x + 1, y + 1), P(x, y + 1)], (x + y) % 2 ? PAINT.tileA : PAINT.tileB, PAINT.grout);
    this.poly(g, [P(0, d), P(w, d), P(w, d, -0.28), P(0, d, -0.28)], PAINT.edge);
    this.poly(g, [P(w, 0), P(w, d), P(w, d, -0.28), P(w, 0, -0.28)], "#84948a");

    // the door, with daylight on the floor
    this.poly(g, [P(0, 7.1), P(0, 8.7), P(1.9, 8.7), P(1.9, 7.1)], "rgba(255,214,112,.35)");
    this.poly(g, [P(0, 7.1, 0), P(0, 8.7, 0), P(0, 8.7, 2.5), P(0, 7.1, 2.5)], "#fff0c2", "#8a5a2c");
    this.poly(g, [P(0, 7.1, 0), P(0, 7.28, 0), P(0, 7.28, 2.5), P(0, 7.1, 2.5)], "#8a5a2c");
    // marigold and mango leaves along both walls
    for (let i = 0; i <= 44; i++) {
      const on = i < 22, a = on ? [0, d - i * d / 22] : [(i - 22) * w / 22, 0], drop = 0.16 * Math.abs(Math.sin(i * Math.PI / 4)), [sx, sy] = P(a[0], a[1], H - 0.14 - drop);
      if (i % 2) { g.fillStyle = "#3c8f4a"; g.beginPath(); g.ellipse(sx, sy + u * 0.1, u * 0.055, u * 0.17, 0, 0, 7); g.fill(); }
      g.fillStyle = i % 4 ? "#ff9f1c" : "#ffd23f"; g.beginPath(); g.arc(sx, sy, u * 0.095, 0, 7); g.fill();
    }
    // the painted board with the shop's own name
    const name = this.info.name || "";
    this.wall(g, "y", 6.6, 2.95, (g, u) => {
      const W = u * 5.6, h = u * 1.02;
      g.fillStyle = PAINT.blue; g.fillRect(0, 0, W, h); g.strokeStyle = PAINT.yellow; g.lineWidth = u * 0.05; g.strokeRect(u * 0.09, u * 0.09, W - u * 0.18, h - u * 0.18);
      let px = u * 0.62; g.font = this.font(px, 800); while (g.measureText(name).width > W - u * 0.5 && px > 6) { px *= 0.94; g.font = this.font(px, 800); }
      g.textAlign = "center"; g.textBaseline = "middle";
      g.fillStyle = PAINT.red; g.fillText(name, W / 2 + px * 0.06, h / 2 + px * 0.09); g.fillStyle = PAINT.yellow; g.fillText(name, W / 2, h / 2 + px * 0.03);
    });
    // the rate list, straight from the saved prices
    const items = this.info.items.slice(0, 6);
    this.wall(g, "x", 1.5, 3.05, (g, u) => {
      const W = u * 3.9, h = u * 1.68;
      g.fillStyle = "#7a4a22"; g.fillRect(-u * 0.07, -u * 0.07, W + u * 0.14, h + u * 0.14); g.fillStyle = "#1f4a3d"; g.fillRect(0, 0, W, h);
      g.textBaseline = "middle"; g.fillStyle = PAINT.yellow; g.textAlign = "center"; g.font = this.font(u * 0.27, 800);
      g.fillText(this.info.lang === "hi" ? "आज का रेट" : "Today's rates", W / 2, u * 0.22);
      items.forEach((it, i) => {
        const cx = i % 2 ? W / 2 + u * 0.12 : u * 0.16, y = u * (0.6 + Math.floor(i / 2) * 0.38), price = it.out ? (this.info.lang === "hi" ? "खत्म" : "over") : rupees(it.price);
        g.font = this.font(u * 0.235, 600); g.textAlign = "right"; g.fillStyle = it.out ? "#ff9c8f" : "#fff"; g.fillText(price, cx + W / 2 - u * 0.28, y);
        const room = W / 2 - u * 0.42 - g.measureText(price).width; let n = it.name; while (n.length > 2 && g.measureText(n).width > room) n = n.slice(0, -1);
        g.textAlign = "left"; g.fillStyle = "#dff3e6"; g.fillText(n, cx, y);
      });
    });
    // a calendar
    this.wall(g, "x", 9.3, 2.85, (g, u) => {
      const now = new Date(); g.fillStyle = PAINT.red; g.fillRect(0, 0, u * 0.95, u * 0.34); g.fillStyle = PAINT.paper; g.fillRect(0, u * 0.34, u * 0.95, u * 0.8);
      g.textAlign = "center"; g.textBaseline = "middle"; g.fillStyle = "#fff"; g.font = this.font(u * 0.22); g.fillText(now.toLocaleDateString(this.info.lang === "hi" ? "hi-IN" : "en-IN", { month: "short" }), u * 0.475, u * 0.18);
      g.fillStyle = PAINT.ink; g.font = this.font(u * 0.56, 800); g.fillText(String(now.getDate()), u * 0.475, u * 0.77);
    });
  }

  // ---------- people ----------
  person(g, sx, sy, s, look, { busy = 0, step = 0, sit = false, shirt, skin, flip = 1 } = {}) {
    const t = this.now, R = (x, y, w, h, r) => { g.beginPath(); g.roundRect(x, y, w, h, r); g.fill(); }, O = (x, y, r, ry = r) => { g.beginPath(); g.ellipse(x, y, r, ry, 0, 0, 7); g.fill(); };
    const L = { riya: ["#e8a013", "#a8714a", "#2a1a14"], arjun: ["#2f6fc4", "#a8714a", "#1d1512"], munim: ["#f7f4ea", "#c08a5f", "#d9d9d9"], meera: ["#c7357d", "#b97f54", "#231712"], kabir: ["#16858a", "#b97f54", "#1d1512"], owner: ["#f4f6f8", "#a8714a", "#241a15"] }[look] || [shirt, skin, "#231712"];
    const bob = sit ? Math.sin(t * (busy ? 9 : 1.6)) * s * (busy ? 0.02 : 0.012) : Math.abs(Math.sin(step * 7)) * s * 0.06;
    g.save(); g.translate(sx, sy - bob); g.scale(flip, 1);
    if (!sit) { g.fillStyle = "rgba(28,37,64,.16)"; O(0, bob, s * 0.3, s * 0.1); g.fillStyle = "#35405c"; const k = Math.sin(step * 7) * s * 0.1; R(-s * 0.16 + k, -s * 0.38, s * 0.13, s * 0.38, s * 0.05); R(s * 0.03 - k, -s * 0.38, s * 0.13, s * 0.38, s * 0.05); }
    const y = sit ? -s * 0.2 : -s * 0.32;
    g.fillStyle = L[0]; R(-s * 0.29, y - s * 0.62, s * 0.58, s * 0.66, s * 0.2);
    if (look === "munim") { g.fillStyle = "#5b3a24"; R(-s * 0.29, y - s * 0.6, s * 0.19, s * 0.6, s * 0.09); R(s * 0.1, y - s * 0.6, s * 0.19, s * 0.6, s * 0.09); }
    if (look === "meera") { g.fillStyle = "#ffc83d"; g.beginPath(); g.moveTo(-s * 0.29, y - s * 0.5); g.lineTo(s * 0.27, y - s * 0.02); g.lineTo(s * 0.29, y - s * 0.2); g.lineTo(-s * 0.18, y - s * 0.61); g.fill(); }
    if (look === "owner") { g.fillStyle = PAINT.blue; R(-s * 0.045, y - s * 0.58, s * 0.09, s * 0.36, s * 0.03); }
    g.fillStyle = L[1];
    if (sit) { const a = busy ? Math.sin(t * 14) * s * 0.035 : 0; O(-s * 0.3, y - s * 0.12 + a, s * 0.085); O(s * 0.3, y - s * 0.12 - a, s * 0.085); } else { O(-s * 0.31, y - s * 0.2, s * 0.07); O(s * 0.31, y - s * 0.2, s * 0.07); }
    const h = y - s * 0.86;
    if (look === "riya" || look === "meera") { g.fillStyle = L[2]; O(0, h - s * 0.02, s * 0.3, s * 0.31); if (look === "riya") O(0, h - s * 0.33, s * 0.13); else R(s * 0.14, h, s * 0.13, s * 0.55, s * 0.06); }
    g.fillStyle = L[1]; O(0, h, s * 0.25, s * 0.27);
    g.fillStyle = L[2];
    if (look === "munim") { g.fillStyle = "#23345f"; R(-s * 0.25, h - s * 0.34, s * 0.5, s * 0.2, s * 0.06); g.fillStyle = "#e8e8e8"; R(-s * 0.13, h + s * 0.08, s * 0.26, s * 0.07, s * 0.035); g.strokeStyle = "#2b2b2b"; g.lineWidth = s * 0.025; for (const e of [-1, 1]) { g.beginPath(); g.arc(e * s * 0.1, h - s * 0.01, s * 0.075, 0, 7); g.stroke(); } }
    else { g.beginPath(); g.ellipse(0, h - s * 0.09, s * 0.265, s * 0.2, 0, Math.PI, 0); g.fill(); }
    if (look === "arjun" || look === "owner") { g.fillStyle = L[2]; R(-s * 0.1, h + s * 0.08, s * 0.2, s * 0.05, s * 0.025); }
    g.fillStyle = "#20160f"; const shut = (t * 0.7 + (look || shirt || "").length) % 4 < 0.12 ? 0.008 : 0.034;
    O(-s * 0.095, h, s * 0.03, s * shut); O(s * 0.095, h, s * 0.03, s * shut);
    if (look === "riya") { g.strokeStyle = PAINT.ink; g.lineWidth = s * 0.045; g.beginPath(); g.arc(0, h - s * 0.02, s * 0.29, Math.PI * 1.08, -Math.PI * 0.08); g.stroke(); g.fillStyle = PAINT.red; O(-s * 0.28, h + s * 0.02, s * 0.06, s * 0.09); O(-s * 0.1, h + s * 0.17, s * 0.035); }
    if (look === "meera") { g.fillStyle = PAINT.red; O(0, h - s * 0.1, s * 0.03); }
    g.restore();
  }
  desk(g, id) {
    const d = DESKS[id], u = this.u, t = this.now, busy = this.busy[id] > t, [cx, cy] = this.p(d.x + d.w / 2 - 0.25, d.y - 0.5);
    const glow = id === "manager" && this.waiting > 0;
    if (glow || this.hover === id) { g.fillStyle = glow ? `rgba(255,200,61,${0.3 + 0.18 * Math.sin(t * 4)})` : "rgba(27,58,140,.14)"; const m = 0.5; this.poly(g, [this.p(d.x - m, d.y - 1.15), this.p(d.x + d.w + m, d.y - 1.15), this.p(d.x + d.w + m, d.y + 0.9 + m), this.p(d.x - m, d.y + 0.9 + m)], g.fillStyle); }
    const big = id === "manager";
    this.box(g, d.x + d.w / 2 - 0.5, d.y - 1.0, 0.35, 0.9, 0.14, big ? 1.35 : 0.95, big ? "#8e1f28" : "#3f567f", big ? "#a8252f" : "#4a6392", big ? "#741820" : "#34496d");
    this.person(g, cx, cy - u * 0.28, u * 1.12, d.look, { busy, sit: true });
    this.box(g, d.x, d.y, 0, d.w, 0.85, 0.82, PAINT.woodTop, PAINT.woodL, PAINT.woodR);
    const on = (x, y, z = 0.82) => this.p(d.x + x, d.y + y, z);
    if (id === "reception") { this.box(g, d.x + 0.25, d.y + 0.2, 0.82, 0.75, 0.1, 0.48, "#26324f", busy ? "#7fe0b6" : "#9fd0ff", "#1b2540"); const [x, y] = on(1.7, 0.4); g.fillStyle = PAINT.red; g.beginPath(); g.roundRect(x - u * 0.2, y - u * 0.17, u * 0.4, u * 0.2, u * 0.06); g.fill(); }
    if (id === "sales") { this.box(g, d.x + 0.3, d.y + 0.3, 0.82, 0.5, 0.36, 0.1, "#dfe7ee", "#a9b6c2", "#8e9ca9"); const [x, y] = on(1.3, 0.45); g.fillStyle = "#fff"; g.fillRect(x - u * 0.2, y - u * 0.12, u * 0.4, u * 0.2); g.fillStyle = PAINT.green; g.fillRect(x - u * 0.15, y - u * 0.06, u * 0.22, u * 0.035); g.fillRect(x - u * 0.15, y, u * 0.28, u * 0.035); }
    if (id === "accounts") { this.box(g, d.x + 0.35, d.y + 0.2, 0.82, 0.95, 0.5, 0.13, "#c9252f", "#8c161e", "#a31b24"); const a = on(0.42, 0.45, 0.96), b = on(1.22, 0.45, 0.96); g.strokeStyle = PAINT.yellow; g.lineWidth = u * 0.045; g.beginPath(); g.moveTo(...a); g.lineTo(...b); g.stroke(); }
    if (id === "follow") { const [x, y] = on(0.6, 0.42); g.fillStyle = PAINT.ink; g.beginPath(); g.roundRect(x - u * 0.11, y - u * 0.34, u * 0.22, u * 0.4, u * 0.04); g.fill(); g.fillStyle = busy ? "#7fe0b6" : "#9fd0ff"; g.fillRect(x - u * 0.08, y - u * 0.3, u * 0.16, u * 0.3); this.box(g, d.x + 1.2, d.y + 0.3, 0.82, 0.34, 0.34, 0.06, "#ffe27a", "#dcb93f", "#c9a733"); }
    if (id === "calls") {
      const [x, y] = on(0.55, 0.42), ringing = this.ring > t, tilt = ringing ? Math.sin(t * 46) * 0.14 : 0;
      this.box(g, d.x + 0.25, d.y + 0.2, 0.82, 0.6, 0.45, 0.16, "#d5313c", "#8c161e", "#a31b24");
      g.save(); g.translate(x, y - u * (ringing ? 0.3 : 0.24)); g.rotate(tilt); g.fillStyle = "#7d131b"; g.beginPath(); g.roundRect(-u * 0.3, -u * 0.07, u * 0.6, u * 0.12, u * 0.06); g.fill(); g.beginPath(); g.roundRect(-u * 0.32, -u * 0.06, u * 0.17, u * 0.2, u * 0.05); g.roundRect(u * 0.15, -u * 0.06, u * 0.17, u * 0.2, u * 0.05); g.fill(); g.restore();
      if (ringing && !calm.matches) { g.strokeStyle = PAINT.red; g.lineWidth = u * 0.045; for (const s of [-1, 1]) for (const r of [0.48, 0.62]) { g.beginPath(); g.arc(x, y - u * 0.25, u * r, s > 0 ? -0.5 : Math.PI - 0.5, s > 0 ? 0.5 : Math.PI + 0.5); g.stroke(); } }
      const [px, py] = on(1.25, 0.45); g.fillStyle = "#fff"; g.fillRect(px - u * 0.17, py - u * 0.14, u * 0.34, u * 0.22); g.fillStyle = PAINT.blue; for (const i of [0, 1, 2]) g.fillRect(px - u * 0.12, py - u * (0.1 - i * 0.06), u * (0.24 - i * 0.05), u * 0.025);
    }
    if (big) {
      const [x, y] = on(0.5, 0.4), ring = this.bell > t ? Math.sin(t * 50) * 0.16 : 0; g.save(); g.translate(x, y); g.rotate(ring); g.fillStyle = "#e0a526"; g.beginPath(); g.arc(0, 0, u * 0.19, Math.PI, 0); g.fill(); g.fillStyle = "#a87410"; g.fillRect(-u * 0.22, 0, u * 0.44, u * 0.05); g.beginPath(); g.arc(0, -u * 0.22, u * 0.045, 0, 7); g.fill(); g.restore();
      const [q, w] = on(1.5, 0.45); g.fillStyle = "rgba(255,255,255,.75)"; g.fillRect(q - u * 0.07, w - u * 0.24, u * 0.14, u * 0.24); g.fillStyle = "#b5692b"; g.fillRect(q - u * 0.06, w - u * 0.18, u * 0.12, u * 0.17);
      if (!calm.matches) { g.strokeStyle = "rgba(255,255,255,.8)"; g.lineWidth = u * 0.03; g.beginPath(); for (let i = 0; i < 9; i++) g.lineTo(q + Math.sin(t * 2.5 + i) * u * 0.05, w - u * (0.27 + i * 0.045)); g.stroke(); }
    }
    // nameplate on the front of the desk
    const plate = this.plates[id] || {}, [px, py] = this.p(d.x + 0.08, d.y + 0.85, 0.74);
    g.save(); g.transform(1, 0.5, 0, 1, px, py);
    const W = u * (d.w - 0.16); g.fillStyle = "#fff6d8"; g.beginPath(); g.roundRect(0, 0, W, u * 0.56, u * 0.05); g.fill();
    g.fillStyle = PAINT.ink; g.textAlign = "center"; g.textBaseline = "middle";
    if (u < 34) { g.font = this.font(u * 0.42, 800); g.fillText(plate.name || "", W / 2, u * 0.29, W * 0.94); }  // on a phone only the name is readable
    else {
      g.font = this.font(u * 0.27, 800); g.fillText(plate.name || "", W / 2, u * 0.17, W * 0.94);
      g.fillStyle = "#5a5f4e"; g.font = this.font(u * 0.19, 600); g.fillText(plate.line || "", W / 2, u * 0.42, W * 0.94);
    }
    g.restore();
    if (glow) { const [bx, by] = this.p(d.x + d.w, d.y, 1.5); g.fillStyle = PAINT.red; g.beginPath(); g.arc(bx, by, u * 0.3, 0, 7); g.fill(); g.fillStyle = "#fff"; g.textAlign = "center"; g.textBaseline = "middle"; g.font = this.font(u * 0.34, 800); g.fillText(this.waiting > 99 ? "99+" : this.waiting, bx, by + u * 0.02); }
  }

  // ---------- speech ----------
  speak(who, text, seconds = 4.5, tone = "") { if (text) this.bubbles.set(who, { text, until: this.now + seconds, born: this.now, tone }); }
  bubble(g, sx, sy, b) {
    const u = this.u, px = Math.max(10.5, u * 0.29), most = Math.min(u * 6.2, this.w * 0.5); g.font = this.font(px, 600);
    const lines = [""]; for (const word of b.text.split(/\s+/)) { const next = lines.at(-1) ? lines.at(-1) + " " + word : word; if (g.measureText(next).width > most && lines.at(-1)) { if (lines.length === 3) { lines[2] += "…"; break; } lines.push(word); } else lines[lines.length - 1] = next; }
    const W = Math.max(...lines.map(l => g.measureText(l).width)) + px * 1.3, H = lines.length * px * 1.32 + px * 0.8, a = Math.min(1, (this.now - b.born) * 6, (b.until - this.now) * 3);
    const x = Math.max(4, Math.min(this.w - W - 4, sx - W / 2)), y = Math.max(4, sy - H - px * 0.7);
    g.save(); g.globalAlpha = Math.max(0, a); g.fillStyle = { us: PAINT.blue, good: PAINT.green, bad: PAINT.red }[b.tone] || "#fff"; g.strokeStyle = "rgba(28,37,64,.35)"; g.lineWidth = 1;
    g.beginPath(); g.roundRect(x, y, W, H, px * 0.6); g.moveTo(sx - px * 0.4, y + H - 0.5); g.lineTo(sx, y + H + px * 0.55); g.lineTo(sx + px * 0.4, y + H - 0.5); g.fill(); if (!b.tone) { g.beginPath(); g.roundRect(x, y, W, H, px * 0.6); g.stroke(); }
    g.fillStyle = b.tone ? "#fff" : PAINT.ink; g.textAlign = "left"; g.textBaseline = "middle"; lines.forEach((l, i) => g.fillText(l, x + px * 0.65, y + px * (1.06 + i * 1.32))); g.restore();
  }

  // ---------- what happens ----------
  slip(from, to, color = "#fff", then) { const a = DESKS[from] || from, b = DESKS[to] || to; this.slips.push({ a, b, color, born: this.now, then }); }
  customer(id) {
    let c = this.people.find(p => p.id === id && !p.leaving);
    if (!c) {
      const n = [...id].reduce((a, ch) => (a * 31 + ch.charCodeAt(0)) >>> 0, 7), taken = this.people.filter(p => !p.leaving && !p.rush).map(p => p.slot); let slot = 0; while (taken.includes(slot)) slot++;
      c = { id, slot, x: DOOR.x, y: DOOR.y, tx: 3.0 + (slot % 4) * 0.85, ty: 7.75 + Math.floor(slot / 4) % 2 * 0.75, skin: SKIN[n % 4], shirt: CLOTH[(n >> 3) % 8], step: 0, speed: 3.2 };
      if (calm.matches) { c.x = c.tx; c.y = c.ty; }
      this.people.push(c);
    }
    c.seen = this.now; return c;
  }
  event(e) { this.queue.push(e); }
  play(e) {
    const t = this.now, text = e.text.replace(/^[^:]{1,40}: /, ""), busy = (d, s = 4) => { this.busy[d] = t + s; };
    if (e.kind === "message") { const c = this.customer(e.thread_id); c.say = text; busy("reception"); Sound.tick(); return 0.7; }
    if (e.kind === "ask") { this.slip(e.desk === "manager" ? "reception" : e.desk, "manager", PAINT.yellow, () => { this.bell = this.now + 0.9; Sound.bell(); }); return 0.5; }
    if (["yes", "no", "answered"].includes(e.kind)) { busy("manager", 2); this.speak("manager", text, 4, e.kind === "no" ? "bad" : "good"); this.slip("manager", "reception", e.kind === "yes" ? "#a5e6c2" : "#fff"); const c = this.people.find(p => p.id === e.thread_id); if (c) { c.seen = t; if (e.kind === "yes") { c.happy = t + 4; Sound.cash(); } } return 0.8; }
    if (e.kind === "learned") { busy("reception"); this.speak("reception", this.info.lang === "hi" ? "सीख लिया! अब मैं खुद बताऊंगी।" : "Learned it! I'll answer this myself now.", 4, "good"); return 0.9; }
    if (e.kind === "owed") { busy("accounts", 5); this.speak("accounts", text || e.text, 4.5, "us"); return 0.6; }
    if (e.kind === "missed") {
      const hi = this.info.lang === "hi", n = e.text; this.ring = t + 1.4; Sound.ring(); busy("calls", 6);
      setTimeout(() => this.speak("calls", e.value ? (hi ? `${n} का कॉल छूटा। WhatsApp भेज दिया।` : `Missed ${n}. I've sent them a WhatsApp.`) : (hi ? `${n} का कॉल छूटा। मैसेज तैयार है।` : `Missed ${n}. The message is ready.`), 5, e.value ? "good" : "us"), 900); return 1.2;
    }
    if (e.kind === "connected") { this.speak("reception", e.text, 5, "good"); return 0.6; }
    if (e.desk === "sales") { this.slip("reception", "sales"); busy("sales", 5); setTimeout(() => this.speak("sales", e.text, 5, "us"), 500); return 0.9; }
    busy(e.desk); this.speak(e.desk, e.text, 4.5, "us"); return 0.8;
  }
  // Practice customers walk in, get their real (rehearsed) answer, and leave by result.
  rush(list, onOne, onEnd) {
    this.people = this.people.filter(p => !p.rush); let i = 0, left = list.length; const gap = Math.max(45, Math.min(220, 9000 / list.length));
    const one = () => {
      if (i >= list.length) return;
      const r = list[i++], n = i;
      const arrive = () => { onOne(r, n); if (n % 4 === 1) this.speak("reception", r.reply, 2.2, "us"); this.busy.reception = this.now + 1; if (r.result === "yes" || r.result === "ask" || r.result === "urgent") this.slip("reception", "manager", { yes: PAINT.yellow, ask: "#9fd0ff", urgent: "#ff9c8f" }[r.result]); if (!--left) setTimeout(onEnd, 900); };
      if (calm.matches) arrive();
      else this.people.push({ id: "rush" + n, rush: true, mark: r.result, arrive, x: DOOR.x, y: DOOR.y + Math.random() * 0.7 - 0.35, tx: 2.6 + Math.random() * 3.2, ty: 7.1 + Math.random() * 1.5, skin: SKIN[n % 4], shirt: CLOTH[(n * 5) % 8], step: Math.random(), speed: 6.5, say: n % 3 === 1 ? r.text : "" });
      setTimeout(one, gap);
    };
    one();
  }

  at(e) {
    const b = this.c.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top;
    return Object.keys(DESKS).find(id => { const d = DESKS[id], [cx, cy] = this.p(d.x + d.w / 2, d.y, 0.8); return Math.abs(x - cx) < this.u * (d.w * 0.75) && y > cy - this.u * 1.6 && y < cy + this.u * 1.5; }) || "";
  }
  frame(ms) {
    const g = this.g, dt = Math.min(0.4, (ms - (this.last || ms)) / 1000); this.last = ms; this.now = (ms - this.t0) / 1000;
    if (!this.u) return;
    if (this.queue.length && this.now > (this.next || 0)) this.next = this.now + this.play(this.queue.shift());
    g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, this.c.width, this.c.height); g.drawImage(this.back, 0, 0); g.setTransform(this.r, 0, 0, this.r, 0, 0);
    const things = Object.keys(DESKS).map(id => ({ z: DESKS[id].x + DESKS[id].w / 2 + DESKS[id].y + 0.4, draw: () => this.desk(g, id) }));
    for (const p of this.people) {
      const dx = p.tx - p.x, dy = p.ty - p.y, far = Math.hypot(dx, dy), go = p.speed * dt;
      if (far > 0.03) { const k = Math.min(1, go / far); p.x += dx * k; p.y += dy * k; p.step += dt * p.speed * 0.55; p.flip = dx - dy < 0 ? -1 : 1; }
      else if (!p.there) { p.there = this.now; if (p.say) this.speak(p.id, p.say, p.rush ? 1.5 : 5); p.say = ""; p.arrive?.(); }
      else if (p.say) { this.speak(p.id, p.say, 5); p.say = ""; }
      if (!p.leaving && p.there && (p.rush ? this.now - p.there > 1.3 : this.now - p.seen > 40)) { p.leaving = true; p.tx = p.rush && p.mark === "answered" ? 11.2 : DOOR.x; p.ty = p.rush && p.mark === "answered" ? 8.4 : DOOR.y; }
      things.push({ z: p.x + p.y, draw: () => {
        const [sx, sy] = this.p(p.x, p.y), u = this.u; this.person(g, sx, sy, u * 0.95, "", { step: far > 0.03 ? p.step : 0, shirt: p.shirt, skin: p.skin, flip: p.flip || 1 });
        const mark = p.rush && p.there ? p.mark : p.happy > this.now ? "answered" : "";
        if (mark) { const y = sy - u * 1.85; g.fillStyle = { answered: PAINT.green, yes: "#d99a00", ask: "#2f7fd1", urgent: PAINT.red }[mark]; g.beginPath(); g.arc(sx, y, u * 0.24, 0, 7); g.fill(); g.fillStyle = "#fff"; g.textAlign = "center"; g.textBaseline = "middle"; g.font = this.font(u * 0.3, 800); g.fillText({ answered: "✓", yes: "₹", ask: "?", urgent: "!" }[mark], sx, y + u * 0.02); }
      } });
    }
    this.people = this.people.filter(p => !(p.leaving && Math.hypot(p.tx - p.x, p.ty - p.y) < 0.05));
    things.sort((a, b) => a.z - b.z).forEach(x => x.draw());
    this.slips = this.slips.filter(s => {
      const k = Math.min(1, (this.now - s.born) / 0.75), e = k * k * (3 - 2 * k), x = s.a.x + 1 + (s.b.x - s.a.x) * e, y = s.a.y + (s.b.y - s.a.y) * e, [sx, sy] = this.p(x, y, 1.5 + Math.sin(k * Math.PI) * 1.5), u = this.u;
      g.save(); g.translate(sx, sy); g.rotate(Math.sin(k * 9) * 0.3); g.fillStyle = s.color; g.strokeStyle = "rgba(28,37,64,.4)"; g.lineWidth = 1; g.fillRect(-u * 0.17, -u * 0.22, u * 0.34, u * 0.44); g.strokeRect(-u * 0.17, -u * 0.22, u * 0.34, u * 0.44); g.restore();
      if (k >= 1) s.then?.(); return k < 1;
    });
    for (const [who, b] of this.bubbles) {
      if (b.until < this.now) { this.bubbles.delete(who); continue; }
      const d = DESKS[who], p = d ? null : this.people.find(x => x.id === who); if (!d && !p) { this.bubbles.delete(who); continue; }
      const [sx, sy] = d ? this.p(d.x + d.w / 2 - 0.25, d.y - 0.5, 1.75) : this.p(p.x, p.y, 1.75); this.bubble(g, sx, sy, b);
    }
  }
}
