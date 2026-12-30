const itemForm = $('#editItem'), postForm = $('#postForm'), findForm = $('#findBusinesses');
const answerForm = $('#answerForm');
const postData = (path, data) => api(path, {method: 'POST', body: JSON.stringify(data)});
const values = form => Object.fromEntries(new FormData(form));
let catalogueData, shop, materials, retail, ownerId, recognition;
const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;

function statusText(message, bad = false) {
  const area = $('#ownerStatus');
  area.hidden = !message;
  area.textContent = message;
  area.className = bad ? 'msg bad' : 'msg ok';
}

async function action(button, work) {
  const id = ownerId;
  button.disabled = true;
  statusText('Working…');
  try {
    const result = await work();
    if (id === ownerId) statusText(result);
  } catch (error) {
    if (id === ownerId) statusText(error.message, true);
  } finally {
    button.disabled = false;
  }
}

function entry(container, text, info, actions) {
  const row = document.createElement('div');
  row.className = 'entry';
  const label = document.createElement('span');
  label.textContent = text;
  const detail = document.createElement('small');
  detail.textContent = info;
  label.append(detail);
  row.append(label);
  for (const [title, fn] of Object.entries(actions)) {
    const button = document.createElement('button');
    button.className = 'ghost';
    button.textContent = title;
    button.onclick = () => action(button, fn);
    row.append(button);
  }
  $(container).append(row);
}

function selectItem() {
  const selected = catalogueData?.items[$('#existing').value] || {};
  for (const field of itemForm.querySelectorAll('input')) field.value = selected[field.name] ?? '';
  itemForm.elements.listing_id.readOnly = !!selected.listing_id;
  itemForm.elements.name.readOnly = shop && !!selected.name;
  $('#transcript').textContent = '';
}

async function loadItems() {
  const id = ownerId;
  $('#saveItem').disabled = true;
  const data = await api('/catalogue');
  if (ownerId !== id) return;
  catalogueData = data;
  const picker = $('#existing');
  picker.replaceChildren(new Option(shop ? 'Add a product' : 'Add a listing', ''));
  data.items.forEach((item, i) => picker.add(new Option([item.name, item.listing_id].filter(Boolean).join(' · '), i)));
  selectItem();
  $('#saveItem').disabled = false;
}

$('#existing').onchange = selectItem;
$('#reloadItems').onclick = e => action(e.currentTarget, loadItems);
itemForm.onsubmit = event => {
  event.preventDefault();
  const input = values(itemForm);
  if (!catalogueData) return;
  const key = shop ? 'name' : 'listing_id';
  const match = catalogueData.items.find(item => item[key].toLowerCase() === input[key].trim().toLowerCase());
  if (match && $('#existing').value === '') return statusText('Choose the existing item above to update it.', true);
  if (!confirm('Save ' + input.name + ' at ₹' + Number(input.price).toLocaleString('en-IN') +
      (retail ? '' : shop ? ' with minimum order ' + input.moq : ' in ' + input.locality + ', ' + input.city) + '?')) return;
  action($('#saveItem'), async () => {
    await postData('/catalogue', {...input, revision: catalogueData.revision});
    await loadItems();
    if (shop && !materials) loadPhotos();
    return 'Saved ' + input.name;
  });
};

function fillVoice(text) {
  const speech = text.replace(/[०-९]/g, n => n.charCodeAt(0) - 2406).replace(/(\d),(?=\d)/g, '$1');
  const price = speech.match(/(?:price|rate|rupees|कीमत|दाम|रेट|₹)\s*(\d+(?:\.\d+)?)\s*(lakh|lac|crore|लाख|करोड़)?/i);
  const minimum = speech.match(/(?:minimum(?: order)?|moq|कम से कम|मिनिमम(?: ऑर्डर)?)\s*(\d+)/i);
  if (price) {
    const factor = /crore|करोड़/i.test(price[2]) ? 10000000 : price[2] ? 100000 : 1;
    itemForm.elements.price.value = Math.round(Number(price[1]) * factor);
    const name = speech.slice(0, price.index).replace(/[\s,]+$/, '');
    if (name && !itemForm.elements.name.readOnly) itemForm.elements.name.value = name;
  }
  if (shop && minimum) itemForm.elements.moq.value = minimum[1];
  $('#transcript').textContent = 'Heard “' + text + '”. Check each field before saving.';
}
$('#dictate').onclick = () => {
  if (!Speech) return statusText('Voice input is unavailable here. Use the keyboard microphone in any field.', true);
  if (recognition) return recognition.stop();
  recognition = new Speech();
  recognition.lang = $('#speechLocale').value;
  recognition.onresult = e => fillVoice(e.results[0][0].transcript);
  recognition.onerror = () => statusText('Could not hear you. Check microphone access or type the details.', true);
  recognition.onend = () => { recognition = null; $('#dictate').textContent = 'Speak details'; };
  recognition.start();
  $('#dictate').textContent = 'Stop listening';
};

async function loadResearch() {
  const id = ownerId, lists = await api('/research');
  if (id !== ownerId) return;
  $('#researchRows').replaceChildren();
  $('#sourcePreview').replaceChildren();
  for (const item of lists) {
    const schedule = item.next_search ? 'Pause daily search' : 'Search daily';
    entry('#researchRows', item.name + ' · ' + item.total + ' sources',
      item.query + (item.failures ? ' · Waiting to retry' : ''), {
      [schedule]: async () => {
        await postData('/research/' + item.id + '/daily?enabled=' + !item.next_search, {});
        await loadResearch();
        return item.next_search ? 'Daily searches paused.' : 'Next search in 24 hours.';
      },
      'Review sources': async () => {
        const sources = await api('/research/' + item.id + '/sources');
        if (id !== ownerId) return;
        const preview = $('#sourcePreview');
        preview.replaceChildren();
        for (const source of sources) {
          const link = document.createElement('a');
          link.textContent = source.title;
          link.href = source.url;
          link.target = '_blank';
          link.rel = 'noopener noreferrer';
          link.style.color = 'var(--brand)';
          const summary = document.createElement('p');
          summary.textContent = source.snippet;
          preview.append(link, summary, document.createElement('br'));
        }
        preview.scrollIntoView({block:'start'});
        return 'Showing ' + sources.length + ' recent sources.';
      },
      'Find more': () => searchList({query: item.query, name: item.name}),
      'Download CSV': async () => {
        const data = await api('/research/' + item.id + '/export.csv');
        const link = document.createElement('a');
        link.href = URL.createObjectURL(new Blob(['\ufeff', data], {type: 'text/csv;charset=utf-8'}));
        link.download = 'campaign-' + item.id + '-prospects.csv';
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
        return 'CSV prepared for review.';
      }
    });
  }
}

async function searchList(input) {
  const result = await postData('/research', input);
  await loadResearch();
  return result.added + ' new sources saved. Duplicate links skipped.' +
    (result.partial ? ' Some searches failed. Choose Find more to retry.' : '');
}
$('#suggestQuery').onclick = () => {
  findForm.elements.query.value = ME.business_type === 'construction' ? 'Dehradun (roofing OR construction companies) -jobs' :
    shop ? 'Delhi (boutiques OR apparel) stores -jobs' :
    '("relocation agency" OR "corporate housing") Bengaluru -jobs';
};
findForm.onsubmit = e => {
  e.preventDefault();
  action(e.submitter, () => searchList(values(findForm)));
};

async function loadAnswers() {
  const id = ownerId, rows = await api('/answers');
  if (id !== ownerId) return;
  $('#answerRows').replaceChildren();
  for (const row of rows) {
    const note = row.active ? 'Approved · ' + row.hits + ' replies reused' : 'Review · seen ' + row.seen + ' times';
    entry('#answerRows', row.question + '\n' + row.answer, note, {
      Edit: () => {
        answerForm.elements.question.value = row.question;
        answerForm.elements.answer.value = row.answer;
        answerForm.elements.answer.focus();
      },
      Remove: async () => {
        if (!confirm('Remove this saved question and answer?')) return;
        await postData('/answers', {question: row.question});
        await loadAnswers();
        return 'Removed.';
      }
    });
  }
}
answerForm.onsubmit = e => {
  e.preventDefault();
  action(e.submitter, async () => {
    await postData('/answers', values(answerForm));
    answerForm.reset();
    await loadAnswers();
    return 'Approved for repeat questions.';
  });
};

async function loadSocial() {
  const id = ownerId, data = await api('/instagram');
  if (id !== ownerId) return;
  $('#igConnection').textContent = data.connected ? 'Send a draft to Postiz for review and scheduling.' :
    'Drafts are saved here. Connect Postiz to schedule them on Instagram.';
  $('#socialRows').replaceChildren();
  $('#dmRows').textContent = data.receiving ? 'No recent messages.' : 'Connect Instagram messaging to receive enquiries here.';
  if (data.inbox.length) $('#dmRows').replaceChildren();
  for (const dm of data.inbox) {
    entry('#dmRows', [dm.message, dm.reply].filter(Boolean).join('\n'),
      new Date(dm.received * 1000).toLocaleString() + ' · ' + dm.state, {});
  }
  for (const row of data.drafts) {
    const buttons = { 'Use as template': () => {
      postForm.elements.caption.value = row.caption;
      postForm.elements.image.value = row.image;
      $('#postTips').textContent = '';
    }};
    if (data.connected && row.state === 'local') buttons['Send draft to Postiz'] = async () => {
      try { await postData('/instagram/' + row.id + '/postiz', {}); }
      finally { await loadSocial(); }
      return 'Draft saved in Postiz.';
    };
    entry('#socialRows', row.caption, row.state, buttons);
  }
}
$('#refreshInbox').onclick = e => action(e.currentTarget, loadSocial);
$('#suggestPost').onclick = () => {
  const item = catalogueData?.items[$('#existing').value];
  if (!item) return statusText('Choose an existing product or listing in Catalogue first.', true);
  const price = Number(item.price).toLocaleString('en-IN');
  postForm.elements.caption.value = shop ?
    item.name + ' · ₹' + item.price + (item.unit ? ' per ' + item.unit : '') +
    (retail ? '\nOrder on our website with cash on delivery, or DM us with questions.' :
    '\nMinimum order ' + item.moq + (item.unit ? ' ' + item.unit : '') + '. DM me for dispatch details.') :
    item.bhk + ' BHK at ' + item.name + ' in ' + item.locality + ', ' + item.city +
    '\n₹' + price + '. DM me to arrange a site visit.';
  $('#postTips').textContent = '';
  statusText('');
};
postForm.oninput = () => { $('#postTips').textContent = ''; };
$('#checkPost').onclick = e => action(e.currentTarget, async () => {
  const report = await postData('/instagram/check', {caption: postForm.elements.caption.value});
  $('#postTips').textContent = ['Feed preview', report.visible, ...report.checks.filter(c => c.status !== 'PASS')
    .map(c => '• ' + c.detail)].join('\n');
  return report.characters + ' characters · ' + report.hashtags.length + ' hashtags';
});
postForm.onsubmit = e => {
  e.preventDefault();
  action(e.submitter, async () => {
    const row = await postData('/instagram', values(postForm));
    await loadSocial();
    return 'Draft ' + row.id + ' · ' + row.state;
  });
};

async function showPanel(panel) {
  const id = ownerId;
  for (const section of document.querySelectorAll('#desk section')) section.hidden = section.id !== panel;
  for (const btn of document.querySelectorAll('#desk nav button')) btn.setAttribute('aria-pressed', btn.dataset.panel === panel);
  statusText('');
  try {
    if (panel !== 'catalogue' || !catalogueData)
      await ({catalogue:loadItems, research:loadResearch, answers:loadAnswers, instagram:loadSocial, ...DESK})[panel]();
  } catch (error) {
    if (ownerId === id && !$('#' + panel).hidden) statusText(error.message, true);
  }
}
for (const btn of document.querySelectorAll('#desk nav button')) btn.onclick = () => showPanel(btn.dataset.panel);

function openDesk(me) {
  if (ownerId === me.id) return;
  ownerId = me.id;
  materials = me.business_type === 'construction';
  retail = me.business_type === 'jewellery';
  shop = me.business_type === 'garments' || materials || retail;
  $('#unitLabel').hidden = itemForm.elements.unit.disabled = !materials;
  itemForm.elements.unit.required = materials;
  catalogueData = null;
  for (const form of [itemForm, findForm, answerForm, postForm]) form.reset();
  for (const id of ['existing','answerRows','socialRows','dmRows','researchRows','sourcePreview','postTips','transcript']) $('#' + id).replaceChildren();
  $('#catalogueTitle').textContent = shop ? 'Products and prices' : 'Property listings';
  $('#example').textContent = materials ? 'Try “Roof sheet, price 75, minimum order 100”. Check the unit before saving.' :
    retail ? 'Try “Silver kada, price 999”.' :
    shop ? 'Try “Cotton kurti, price 550, minimum order 20”.' :
    'Try “Orchid Heights, price 85 lakh”. Fill in the location and listing ID below.';
  for (const group of document.querySelectorAll('#desk .property')) {
    group.hidden = shop;
    for (const input of group.querySelectorAll('input')) input.disabled = shop;
  }
  $('#minOrder').hidden = itemForm.elements.moq.disabled = !shop || retail;
  itemForm.elements.moq.required = shop && !retail;
  openPanels(me);
  showPanel('today');
}
