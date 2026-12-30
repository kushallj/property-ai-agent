// Today, messages, leads and payments. Loaded before owner.js, which holds the shared helpers (entry, action, postData).
const rupees = paise => '₹' + (paise / 100).toLocaleString('en-IN', {minimumFractionDigits: paise % 100 ? 2 : 0});
const ago = iso => {
  if (!iso) return '';
  const hours = (Date.now() - new Date(iso)) / 36e5;
  return hours < 1 ? Math.max(1, Math.round(hours * 60)) + ' min' : hours < 48 ? Math.round(hours) + ' h' : Math.round(hours / 24) + ' days';
};
const make = (tag, text = '', cls = '') => Object.assign(document.createElement(tag), {textContent: text, className: cls});
const stat = (box, label, value, note = '') => {
  const card = make('div', '', 'stat');
  card.append(make('span', label, 'small muted'), make('b', value), make('span', note, 'small muted'));
  $(box).append(card);
};
const readFile = async id => {
  const file = $(id).files[0];
  if (!file) throw new Error('Choose a file first.');
  return file.text();
};

async function loadToday() {
  const id = ownerId, data = await api('/today');
  if (id !== ownerId) return;
  const box = $('#todayWaiting');
  box.replaceChildren();
  if (!data.waiting.length) box.append(make('p', 'Nothing is waiting for you.', 'muted'));
  for (const item of data.waiting) {
    entry('#todayWaiting', item.count + ' · ' + item.title, item.why + (item.since ? ' Oldest: ' + ago(item.since) + '.' : ''),
      item.panel ? {Open: () => { showPanel(item.panel); return ''; }} : {});
    const level = make('span', {now: 'Now', today: 'Today', soon: 'Soon'}[item.level], 'pill ' + item.level);
    level.style.flex = 'none';
    box.lastChild.prepend(level);
  }
  if (data.unread.length) box.append(make('div', "Couldn't read: " + data.unread.join(', ') + '. These are missing, not zero.', 'msg'));
  $('#todayNumbers').replaceChildren();
  for (const n of data.numbers) {
    stat('#todayNumbers', n.label, n.yesterday, 'usually ' + n.usual + (n.signal === 'good' ? ', unusually good' : n.signal === 'bad' ? ', worth a look' : ''));
  }
  $('#todayAgree').replaceChildren(...data.agreement.map(a =>
    make('p', a.what + ': you accepted ' + a.accepted + ', changed ' + a.changed + ', refused ' + a.refused + '. ' + a.advice, 'muted small')));
}

function countMessages(list) {
  $('#msgCount').hidden = !list.length;
  $('#msgCount').textContent = list.length;
}

async function loadMessages() {
  const id = ownerId, list = await api('/messages');
  if (id !== ownerId) return;
  countMessages(list);
  const box = $('#msgRows');
  box.replaceChildren();
  if (!list.length) box.append(make('p', 'No messages need you.', 'muted'));
  for (const chat of list) {
    const row = make('div', '', 'talk'), who = make('div', '', 'controls');
    who.append(make('b', chat.name || chat.phone || 'Website visitor'), make('span', chat.topic, 'pill ' + (chat.urgent ? 'now' : 'today')),
      make('span', [chat.name && chat.phone, 'waiting ' + ago(chat.since)].filter(Boolean).join(', '), 'muted small'));
    row.append(who, make('p', chat.why, 'muted'));
    for (const m of chat.messages) row.append(make('blockquote', m.text));
    const buttons = make('div', '', 'controls'), done = make('button', 'Dealt with', 'ghost');
    const where = {thread_id: chat.thread_id, last_id: chat.last_id};
    done.onclick = () => action(done, async () => { await postData('/messages/done', where); await loadMessages(); return 'Marked as dealt with.'; });
    if (chat.can_reply) {
      const label = make('label', chat.suggestion ? 'Your approved answer. Check that it fits.' : 'Your reply'), text = document.createElement('textarea');
      text.value = chat.suggestion;
      text.maxLength = 4096;
      label.append(text);
      const send = make('button', 'Send on WhatsApp');
      send.onclick = () => action(send, async () => {
        const result = await postData('/messages/reply', {...where, text: text.value});
        await loadMessages();
        return result.outcome === 'check' ? 'The connection dropped while sending. Check WhatsApp before you reply again.' : 'Sent.';
      });
      row.append(label);
      buttons.append(send, make('span', 'WhatsApp allows a reply for another ' + chat.hours_left + ' h', 'muted small'));
    } else {
      row.append(make('div', chat.blocked, 'msg'));
    }
    if (chat.phone) {
      const call = make('a', 'Call');
      call.href = 'tel:' + chat.phone;
      call.style.color = 'var(--brand)';
      buttons.append(call);
    }
    buttons.append(done);
    row.append(buttons);
    box.append(row);
  }
}

async function loadLeads() {
  const id = ownerId, [list, need, approvals] = await Promise.all([api('/leads'), api('/leads/learning'), api('/approvals')]);
  if (id !== ownerId) return;
  $('#leadLearning').textContent = need.good || need.not_a_fit ?
    'Mark leads as you speak to them. After ' + need.good + ' more good and ' + need.not_a_fit + ' more not a fit, the order learns what you look for.' :
    'The order is half lead score, half what you have marked good before.';
  $('#approvalRows').replaceChildren();
  for (const a of approvals.filter(x => x.status === 'pending')) {
    const decide = approve => async () => {
      await postData('/approvals/' + a.code, {approve});
      await loadLeads();
      return approve ? 'Visit approved. The customer has been told.' : 'Visit declined. The customer has been told.';
    };
    entry('#approvalRows', 'Visit request\n' + a.summary, 'Waiting ' + ago(a.created_at), {Approve: decide(true), Decline: decide(false)});
  }
  $('#leadRows').replaceChildren();
  if (!list.length) $('#leadRows').append(make('p', 'No leads yet. They appear when customers write to your assistant.', 'muted'));
  const words = {good: 'Marked good', won: 'Won', not_a_fit: 'Not a fit'};
  for (const lead of list.slice(0, 100)) {
    const wants = [lead.bhk && lead.bhk + 'BHK', [lead.locality, lead.city].filter(Boolean).join(', '),
      lead.max_price && 'up to ₹' + lead.max_price.toLocaleString('en-IN'), lead.timeline].filter(Boolean).join(', ');
    const info = [words[lead.outcome] || lead.band + ' lead, score ' + lead.score, lead.fit_reason,
      lead.other_chats && 'also in ' + lead.other_chats + ' other chat' + (lead.other_chats > 1 ? 's' : '')].filter(Boolean).join('. ');
    const mark = (outcome, said) => async () => {
      await postData('/leads/' + encodeURIComponent(lead.thread_id) + '/outcome', {outcome});
      await loadLeads();
      return said;
    };
    entry('#leadRows', (lead.name || 'Unknown') + ' ' + (lead.phone || '') + (wants ? '\n' + wants : ''), info,
      lead.outcome ? {'Clear mark': mark('', 'Mark cleared.')} :
        {Good: mark('good', 'Marked good.'), Won: mark('won', 'Marked won.'), 'Not a fit': mark('not_a_fit', 'Marked not a fit. They get no more shortlists.')});
  }
}

async function loadPayments() {
  const id = ownerId, data = await api('/payments');
  if (id !== ownerId) return;
  $('#payStats').replaceChildren();
  stat('#payStats', 'Owed to you', rupees(data.owed));
  stat('#payStats', 'Overdue', rupees(data.overdue));
  stat('#payStats', 'To contact now', data.customers.filter(c => c.act).length);
  $('#howForm').elements.how_to_pay.value = data.how_to_pay;
  $('#payRows').replaceChildren();
  if (!data.customers.length) $('#payRows').append(make('p', 'No unpaid invoices. Add them below.', 'muted'));
  const today = new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10);
  for (const c of data.customers) {
    const buttons = {}, first = c.id;
    const contacted = how => postData('/payments/invoices/' + first + '/contacted', {how});
    if (c.act && c.stage === 'Call them') buttons['I called them'] = async () => { await contacted('call'); await loadPayments(); return 'Noted.'; };
    else if (c.act && !c.blocked) buttons['Write reminder'] = async () => {
      const ready = await postData('/payments/invoices/' + first + '/reminder', {});
      showReminder(row, first, ready.text);
      return 'Check the message, then open it in WhatsApp.';
    };
    entry('#payRows', c.customer + ' owes ' + rupees(c.owed), [c.act && c.stage, c.why, c.act && c.blocked].filter(Boolean).join('. '), buttons);
    const row = $('#payRows').lastChild, details = make('details');
    details.style.flexBasis = '100%';
    details.append(make('summary', c.invoices.length + ' unpaid invoice' + (c.invoices.length > 1 ? 's' : '')));
    for (const x of c.invoices) {
      const line = make('div', '', 'controls');
      const state = {disputed: 'disputed', hold: 'on hold'}[x.state] || (x.promised ? 'promised for ' + x.promised : 'due ' + x.due);
      line.append(make('span', x.number + ': ' + rupees(x.left) + ', ' + state));
      const act = (title, work) => { const b = make('button', title, 'ghost'); b.onclick = () => action(b, work); line.append(b); };
      const change = (act, day) => async () => { await postData('/payments/invoices/' + x.id + '/change', {action: act, day}); await loadPayments(); return 'Saved.'; };
      act('Record payment', async () => {
        const amount = prompt('Amount received for ' + x.number + ' in ₹', x.left / 100);
        if (amount === null) return '';
        await postData('/payments/invoices/' + x.id + '/paid', {amount, day: today});
        await loadPayments();
        return 'Payment recorded.';
      });
      act('Promised', async () => {
        const day = prompt('Which day did they promise? (year-month-day)', today);
        return day === null ? '' : change('promise', day.trim())();
      });
      if (x.state === 'open') act('Disputed', change('dispute')); else act('Reopen', change('reopen'));
      act('Cancel', async () => confirm('Cancel invoice ' + x.number + '? It leaves this list.') ? change('cancel')() : '');
      details.append(line);
    }
    row.append(details);
  }
  $('#creditRows').replaceChildren();
  if (data.credits.length) $('#creditRows').append(make('h3', 'Bank credits to match'));
  for (const c of data.credits) {
    const settle = invoice => async () => { await postData('/payments/bank/' + c.id, {invoice}); await loadPayments(); return invoice ? 'Payment recorded.' : 'Set aside.'; };
    entry('#creditRows', rupees(c.amount) + ' on ' + c.day + '\n' + c.text, c.why + (c.label ? ': ' + c.label : ''),
      {...(c.invoice ? {'Yes, record it': settle(c.invoice)} : {}), 'Not an invoice': settle(null)});
  }
  if (data.recent.length) $('#creditRows').append(make('h3', 'Recently recorded'));
  for (const p of data.recent) entry('#creditRows', rupees(p.amount) + ' from ' + p.customer, p.number + ', ' + p.day, {
    Undo: async () => { await postData('/payments/' + p.id + '/undo', {}); await loadPayments(); return 'Payment removed.'; }});
}

function showReminder(row, invoice, text) {
  row.querySelector('.reminder')?.remove();
  const box = make('div', '', 'talk reminder'), label = make('label', 'Reminder'), area = document.createElement('textarea');
  box.style.flexBasis = '100%';
  area.value = text;
  area.rows = 9;
  label.append(area);
  const open = make('button', 'Open in WhatsApp'), sent = make('button', 'I sent it', 'ghost'), buttons = make('div', '', 'controls');
  open.onclick = () => {
    const tab = window.open('about:blank', '_blank');  // opened in the click, or the browser blocks it
    action(open, async () => {
      try {
        const ready = await postData('/payments/invoices/' + invoice + '/reminder', {text: area.value});
        if (tab) { tab.opener = null; tab.location = ready.link; }
        return 'Send it in WhatsApp, then press “I sent it”.';
      } catch (error) { tab?.close(); throw error; }
    });
  };
  sent.onclick = () => action(sent, async () => {
    await postData('/payments/invoices/' + invoice + '/contacted', {how: 'whatsapp'});
    await loadPayments();
    return 'Noted. They won’t be suggested again for 3 days.';
  });
  buttons.append(open, sent);
  box.append(label, buttons);
  row.append(box);
}

$('#todayRefresh').onclick = e => action(e.currentTarget, async () => { await loadToday(); return ''; });
$('#msgRefresh').onclick = e => action(e.currentTarget, async () => { await loadMessages(); return ''; });
$('#leadRefresh').onclick = e => action(e.currentTarget, async () => { await loadLeads(); return ''; });
$('#payRefresh').onclick = e => action(e.currentTarget, async () => { await loadPayments(); return ''; });
$('#invoiceForm').onsubmit = e => {
  e.preventDefault();
  action(e.submitter, async () => {
    await postData('/payments/invoices', values(e.target));
    e.target.reset();
    await loadPayments();
    return 'Invoice added.';
  });
};
$('#howForm').onsubmit = e => {
  e.preventDefault();
  action(e.submitter, async () => { await postData('/payments/settings', values(e.target)); return 'Payment details saved.'; });
};
$('#invoiceUpload').onclick = e => action(e.currentTarget, async () => {
  const r = await postData('/payments/invoices/import', {csv: await readFile('#invoiceFile')});
  await loadPayments();
  return r.added + ' invoices added' + (r.already_there ? ', ' + r.already_there + ' were already here' : '') + '.' +
    (r.problem_count ? ' ' + r.problem_count + ' rows skipped: ' + r.problems.slice(0, 3).join('; ') : '');
});
$('#bankUpload').onclick = e => action(e.currentTarget, async () => {
  const r = await postData('/payments/bank', {csv: await readFile('#bankFile')});
  await loadPayments();
  return r.added + ' new credits found. Confirm each one.' + (r.problems.length ? ' Skipped: ' + r.problems.slice(0, 3).join('; ') : '');
});
$('#chatFile').onchange = () => { $('#chatUsLabel').hidden = true; $('#chatUs').replaceChildren(); };
$('#chatLearn').onclick = e => action(e.currentTarget, async () => {
  const r = await postData('/answers/learn', {text: await readFile('#chatFile'), us: $('#chatUs').value || ''});
  if (r.senders) {
    $('#chatUs').replaceChildren(...r.senders.map(s => new Option(s, s)));
    $('#chatUsLabel').hidden = false;
    return 'Choose which name is your business, then press Find answers again.';
  }
  await loadAnswers();
  const left = Object.entries(r.skipped).map(([why, n]) => n + ' ' + why).join(', ');
  return r.added + ' suggested answers added for you to approve.' + (left ? ' Left out: ' + left + '.' : '');
});

const DESK = {today: loadToday, messages: loadMessages, leads: loadLeads, payments: loadPayments};

function openPanels(me) {
  document.querySelector('#desk [data-panel=leads]').hidden = me.business_type !== 'real_estate';
  for (const id of ['todayWaiting', 'todayNumbers', 'todayAgree', 'msgRows', 'leadRows', 'approvalRows', 'payStats', 'payRows', 'creditRows']) $('#' + id).replaceChildren();
  for (const id of ['invoiceForm', 'howForm']) $('#' + id).reset();
  $('#chatUsLabel').hidden = true;
  $('#msgCount').hidden = true;
  api('/messages').then(list => { if (ownerId === me.id) countMessages(list); }).catch(() => {});
}
