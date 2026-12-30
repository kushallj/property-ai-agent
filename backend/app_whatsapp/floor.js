// The office floor: one desk per agent, drawn as a top-down plan. Used by /start and /office.
// Floor.draw(el, desks, lang) renders; a desk lights up (marigold lamp, person at the desk) when its state is
// "working", shows a count badge when "waiting", and is greyed out when "off". Text is always set as text, never HTML.
(function () {
  const NS = 'http://www.w3.org/2000/svg';
  const W = 760, DESK_W = 200, DESK_H = 96, GAP_X = 40, GAP_Y = 64, TOP = 70, COLS = 3;

  function el(name, attrs, parent) {
    const n = document.createElementNS(NS, name);
    for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, v);
    if (parent) parent.appendChild(n);
    return n;
  }
  function text(parent, x, y, value, cls, anchor) {
    const t = el('text', { x, y, class: cls, 'text-anchor': anchor || 'start' }, parent);
    t.textContent = value;
    return t;
  }

  function place(i, n) {
    // Reception sits alone by the door; the rest fill rows of three above it.
    if (i === 0) return { x: (W - DESK_W) / 2, y: TOP + Math.ceil((n - 1) / COLS) * (DESK_H + GAP_Y) };
    const j = i - 1, row = Math.floor(j / COLS), col = j % COLS;
    const inRow = Math.min(COLS, n - 1 - row * COLS);
    const rowW = inRow * DESK_W + (inRow - 1) * GAP_X;
    return { x: (W - rowW) / 2 + col * (DESK_W + GAP_X), y: TOP + row * (DESK_H + GAP_Y) };
  }

  function draw(container, desks, lang) {
    const n = desks.length;
    const rows = Math.ceil((n - 1) / COLS) + 1;
    const H = TOP + rows * (DESK_H + GAP_Y) + 30;
    container.textContent = '';
    const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, class: 'floor', role: 'img' }, container);
    const title = el('title', {}, svg);
    title.textContent = lang === 'hi' ? 'आपका ऑफ़िस: हर एजेंट अपनी डेस्क पर' : 'Your office: each agent at their desk';
    el('rect', { x: 8, y: 8, width: W - 16, height: H - 16, rx: 6, class: 'walls' }, svg);
    // the door, at the bottom middle
    el('path', { d: `M ${W / 2 - 46} ${H - 8} h 92`, class: 'door' }, svg);
    el('path', { d: `M ${W / 2 - 46} ${H - 8} a 46 46 0 0 1 46 -46`, class: 'swing' }, svg);
    text(svg, 26, 40, lang === 'hi' ? 'ऑफ़िस' : 'Office', 'plan-label');
    desks.forEach((d, i) => {
      const p = place(i, n);
      const g = el('g', { class: `desk ${d.state || 'idle'}`, 'data-key': d.key, transform: `translate(${p.x} ${p.y})` }, svg);
      el('rect', { x: 0, y: 0, width: DESK_W, height: DESK_H, rx: 4, class: 'top' }, g);
      el('circle', { cx: 24, cy: 24, r: 22, class: 'glow' }, g);
      el('circle', { cx: 24, cy: 24, r: 7, class: 'lamp' }, g);
      el('rect', { x: DESK_W - 62, y: 12, width: 46, height: 30, rx: 3, class: 'screen' }, g);
      // the agent, seen from above: shoulders and head on the chair side of the desk
      const who = el('g', { class: 'person', transform: `translate(${DESK_W / 2} ${DESK_H + 16})` }, g);
      el('ellipse', { cx: 0, cy: 8, rx: 22, ry: 10, class: 'shoulders' }, who);
      el('circle', { cx: 0, cy: 0, r: 11, class: 'head' }, who);
      text(g, 46, 30, d.name, 'name');
      text(g, 46, 48, lang === 'hi' ? d.role_hi : d.role_en, 'role');
      const line = lang === 'hi' ? d.line_hi : d.line_en;
      if (line) text(g, 14, 76, line.length > 34 ? line.slice(0, 33) + '…' : line, 'line');
      if (d.waiting) {
        const b = el('g', { class: 'badge', transform: `translate(${DESK_W - 8} 0)` }, g);
        el('circle', { cx: 0, cy: 0, r: 13 }, b);
        text(b, 0, 5, String(d.waiting), 'badge-n', 'middle');
      }
      const tip = el('title', {}, g);
      tip.textContent = `${d.name} · ${lang === 'hi' ? d.role_hi : d.role_en}\n${lang === 'hi' ? d.does_hi : d.does_en}`;
    });
    return svg;
  }

  function light(container, key, on) {
    const g = container.querySelector(`.desk[data-key="${key}"]`);
    if (g) g.classList.toggle('working', on !== false);
  }

  window.Floor = { draw, light };
})();
