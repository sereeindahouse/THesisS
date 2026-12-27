// web/app.js with a stub page (2026-12-09 review): no browser, server, network or model.
// Usage: node tests/page_script_harness.js web/app.js <scenario>; prints «ok» or fails with an assertion.
'use strict';
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const source = fs.readFileSync(process.argv[2], 'utf8');
const scenario = process.argv[3];
// Hidden in web/index.html before the script runs.
const HIDDEN = new Set(['logLine', 'piiWarn', 'updated', 'followupBar', 'micStop', 'capture', 'dataView', 'kData', 'entry', 'app']);
const elements = new Map(), handlers = new Map(), requests = [];

function node(id) {
  const item = {
    id, value: '', textContent: '', innerHTML: '', className: '', placeholder: '', title: '', type: '',
    hidden: HIDDEN.has(id), disabled: false, checked: false, open: false, children: [], dataset: {}, style: {},
    scrollHeight: 0, playbackRate: 1,
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    setAttribute() {}, removeAttribute() {}, focus() {}, scrollTo() {}, scrollIntoView() {}, showModal() {}, close() {},
    pause() {}, load() {}, play() { return Promise.resolve(); }, remove() {},
    append(...items) { item.children.push(...items); }, replaceChildren(...items) { item.children = items; },
    closest() { return node(id + ':parent'); },
    addEventListener(kind, handler) { handlers.set(id + ':' + kind, handler); },
    requestSubmit() { handlers.get(id + ':submit')({ preventDefault() {} }); },
  };
  if (id && !elements.has(id)) elements.set(id, item);
  return id ? elements.get(id) : item;
}
const $ = id => node(id);

function reply(status, value) {
  return { ok: status >= 200 && status < 300, status, json: async () => value };
}
const status = { voice: { tts_ready: true, gemini: { ready: true } }, content_updated: '2026-11-20',
                 public: { enabled: false }, question_log: { enabled: false } };
if (scenario === 'public') status.public = { enabled: true, key_box: false, voice: false, listen: false,
                                             teacher_media: false, dataset_tab: false, knowledge_panel: true };
if (scenario === 'doors' || scenario === 'returned') Object.assign(status, { staff_page: true, key_box: false });
if (scenario === 'log') status.question_log = { enabled: true, review_queue: false, delete_by: '2027-03-31' };

const context = vm.createContext({
  console, URL, URLSearchParams, Set, Map, Number, String, Error, Promise, Date, JSON, AbortController, Blob,
  setTimeout: () => 0, clearTimeout() {},
  document: { getElementById: $, createElement: () => node(null), querySelectorAll: () => [], querySelector: () => null,
              addEventListener(kind, handler) { handlers.set('document:' + kind, handler); } },
  window: { addEventListener(kind, handler) { handlers.set('window:' + kind, handler); }, matchMedia: () => ({ matches: true }), MediaRecorder: function () {} },
  navigator: { mediaDevices: { getUserMedia() {} } },
  location: { search: scenario === 'linked' ? '?q=' + encodeURIComponent('Номын сан хаана вэ?') : '', href: '' },
  sessionStorage: { store: scenario === 'returned' ? { 'nmct-entered': 'visitor' } : {}, getItem(key) { return this.store[key] ?? null; }, setItem(key, value) { this.store[key] = String(value); } },
  history: { steps: [null], get state() { return this.steps.at(-1); }, pushState(state) { this.steps.push(state); }, replaceState(state) { this.steps[this.steps.length - 1] = state; },
             back() { this.steps.pop(); handlers.get('window:popstate')({ state: this.state }); } },
  CSS: { escape: value => value },
  async fetch(path, options = {}) {
    requests.push({ path, body: options.body ? JSON.parse(options.body) : null });
    if (path === '/api/status') return scenario === 'broken' ? reply(500, { error: 'Алдаа.' }) : reply(200, status);
    if (path === '/api/knowledge') return reply(200, { tree: [], datasets: [{ kind: 'staff', title: 'Ажилтан', lines: [] }] });
    if (path === '/api/voice/gemini/session') return reply(200, { ready: true, retry_after_seconds: 0, csrf_token: 't' });
    if (path === '/api/route') return reply(200, { query: options.body && JSON.parse(options.body).query, answer: 'Хариулт.',
      ...(scenario === 'talk' ? { turn_id: String(requests.filter(request => request.path === '/api/route').length).repeat(32), more: 'Бүтнээр нь' } : {}) });
    return reply(404, { error: 'Ийм хуудас алга.' });
  },
});
context.globalThis = context;
vm.runInContext(source, context, { filename: 'web/app.js' });
const run = code => vm.runInContext(code, context);
const settle = async () => { for (let i = 0; i < 20; i++) await new Promise(resolve => setImmediate(resolve)); };
const routeBodies = () => requests.filter(request => request.path === '/api/route').map(request => request.body);
async function send(text) {
  run('asking = false');
  $('query').value = text;
  handlers.get('form:submit')({ preventDefault() {} });
  await settle();
}

(async () => {
  await settle();
  if (scenario === 'local') {
    // Profile and log off: the page as before — no notice, no warning, no no_log, the key box and microphone there.
    assert.equal($('logLine').hidden, true);
    assert.equal($('piiWarn').hidden, true);
    assert.equal($('keyBox').hidden, false);
    // A copy without the staff page has nothing to choose: straight to the chat.
    assert.deepEqual([$('entry').hidden, $('app').hidden], [true, false]);
    assert.equal($('micStart').hidden, false);
    await send('Утас 99112233 хэнийх вэ?');
    assert.equal($('piiWarn').hidden, true);
    assert.deepEqual(routeBodies().at(-1), { query: 'Утас 99112233 хэнийх вэ?' });
    // The full data-set view is offered on the local page.
    assert.ok($('kData').children.some(card => (card.children || []).some(child => child.textContent === 'Бүгдийг харах')));
  } else if (scenario === 'doors') {
    // The first thing a person sees is «Зочин» or «Админ»; the page behind stays closed until one is chosen.
    assert.deepEqual([$('entry').hidden, $('app').hidden, $('keyBox').hidden], [false, true, true]);
    handlers.get('enterVisitor:click')();
    assert.deepEqual([$('entry').hidden, $('app').hidden], [true, false]);
    assert.equal(run('entered()'), true);
    // The phone's own «Back» leads to this first screen, not out of the site; so does the name at the top.
    run('history.back()');
    assert.deepEqual([$('entry').hidden, $('app').hidden], [false, true]);
    handlers.get('enterVisitor:click')();
    assert.deepEqual([$('entry').hidden, $('app').hidden, run('history.steps.length')], [true, false, 2]);
    handlers.get('toEntry:click')();
    assert.equal(run('history.steps.length'), 1);
    assert.deepEqual([$('entry').hidden, $('app').hidden], [false, true]);
    assert.equal($('loading').hidden, true);
    handlers.get('enterStaff:click')();
    assert.equal(run('location.href'), '/admin');
  } else if (scenario === 'returned' || scenario === 'linked' || scenario === 'broken') {
    // The same tab again, a link that carries a question, and a server that does not answer: never an empty page.
    assert.deepEqual([$('entry').hidden, $('app').hidden], [true, false]);
  } else if (scenario === 'answer') {
    // How the server's plain text is laid out: nothing said is lost, what was asked for stands first and large.
    const words = (one, between) => one.children.length ? one.children.map(child => words(child, ' | ')).join(between) : one.textContent;
    const drawn = text => run('renderAnswer')(text).children.map(one => [one.className || 'text', words(one, ' / ')]);
    assert.deepEqual(drawn('Номын сан: 10-р давхар, 1006 тоот. Ажлын цаг 08:00–18:00.\nАжилтнууд:\n• А.Сарнай — Номын санч\n• Б.Болор — Туслах'),
                     [['lead', 'Номын сан: 10-р давхар, 1006 тоот.'], ['text', 'Ажлын цаг 08:00–18:00.'], ['text', 'Ажилтнууд'], ['people', 'А.Сарнай | Номын санч / Б.Болор | Туслах']]);
    assert.deepEqual(drawn('Тийм, болно.\n\nУтас: 7000\nБайр: 4-р давхар\nЛавлах газар: Сургалтын алба.\n(Эх сурвалж: сургуулийн сайт.)'),
                     [['lead', 'Тийм, болно.'], ['facts', 'Утас / 7000 / Байр / 4-р давхар'], ['where', 'Лавлах газар: Сургалтын алба.'], ['hint said-source', 'Эх сурвалж: сургуулийн сайт.']]);
    // A sentence that the next one turns around is not set large alone.
    assert.deepEqual(drawn('Сайн инженер номноос мэдлэг авдаг. Харин шилдэг нь туршиж сурдаг.'), [['text', 'Сайн инженер номноос мэдлэг авдаг. Харин шилдэг нь туршиж сурдаг.']]);
  } else if (scenario === 'talk') {
    // 12/26: the numbers of the replies on the page go with the next message, never their text; the rest of a long answer is
    // one press away.
    await send('Элсэлтийн журам харуулаач');
    assert.equal(routeBodies()[0].talk, undefined);
    await send('цааш нь');
    assert.deepEqual([...routeBodies()[1].talk], ['1'.repeat(32)]);
    assert.ok(!JSON.stringify(routeBodies()[1]).includes('Хариулт.'));
    const pressed = [], look = one => { if (one.textContent === 'Бүтнээр нь') pressed.push(one); (one.children || []).forEach(look); };
    [...elements.values()].forEach(look); run('turns').forEach(turn => look(turn.body));
    assert.ok(pressed.length);
  } else if (scenario === 'public') {
    assert.deepEqual([$('entry').hidden, $('app').hidden], [true, false]);
    // The school's name opens no staff door here (review 12/26).
    handlers.get('toEntry:click')();
    assert.deepEqual([$('entry').hidden, $('app').hidden], [true, false]);
    assert.equal($('keyBox').hidden, true);
    assert.equal($('micStart').hidden, true);
    assert.equal($('updated').textContent, 'Мэдээллийг шинэчилсэн: 2026-11-20');
    // /api/dataset/* is never public: no full-view button.
    assert.ok(!$('kData').children.some(card => (card.children || []).some(child => child.textContent === 'Бүгдийг харах')));
  } else if (scenario === 'log') {
    assert.equal($('logLine').hidden, false);
    for (const text of ['Сургалтын төлбөр 1 200 000 төгрөг үү?', '2400000₮ төлөх үү', '2025 2026 оны хичээлийн жил хэзээ эхлэх вэ',
                        'төлбөр 350000 үү', '2026-12-09-нд нээлттэй юу', '2025-2026 оны элсэлт']) {
      assert.equal(run('personalKinds')(text).join(), '', text);
    }
    for (const [text, kind] of [['Утас 9911 - 2233 руу', 'утасны дугаар'], ['Утас 99.11.22.33', 'утасны дугаар'],
                                ['99112233 саяхан солигдсон', 'утасны дугаар'], ['bat@gmail руу бич', 'имэйл'],
                                ['УБ99112233 регистр', 'регистрийн дугаар']]) {
      assert.ok(run('personalKinds')(text).includes(kind), text);
    }
    // A warned question goes as typed when the visitor sends it again unchanged.
    const before = routeBodies().length;
    await send('Ресепшний утас 7011 1234 мөн үү');
    assert.equal($('piiWarn').hidden, false);
    assert.equal(routeBodies().length, before);
    await send('Ресепшний утас 7011 1234 мөн үү');
    assert.equal(routeBodies().at(-1).query, 'Ресепшний утас 7011 1234 мөн үү');
    await send('Сургалтын төлбөр 1 200 000 төгрөг үү?');
    assert.equal(routeBodies().at(-1).query, 'Сургалтын төлбөр 1 200 000 төгрөг үү?');
    // «Хадгалуулахгүй» sends no_log: true.
    handlers.get('noLog:click')();
    await send('Номын сан хаана вэ?');
    assert.equal(routeBodies().at(-1).no_log, true);
  } else if (scenario === 'errors') {
    const plainError = run('plainError');
    assert.equal(plainError(429, { code: 'gemini_http_429', error: 'Дуу таних үйлчилгээ түр ачаалалтай байна.' }),
                 'Дуу таних үйлчилгээ түр ачаалалтай байна.');
    assert.equal(plainError(429, null), run('BUSY_MESSAGE'));
    assert.equal(plainError(429, { code: 'daily_limit_reached', error: 'Өнөөдрийн хязгаар.' }), 'Өнөөдрийн хязгаар.');
    assert.match(plainError(413, null), /30 секундээс/);
    assert.match(plainError(502, null), /түр ажиллахгүй/);
    await assert.rejects(run('readReply')(reply(429, { code: 'daily_limit_reached', error: 'Өнөөдрийн хязгаар.' })),
                         error => error.code === 'daily_limit_reached' && error.message === 'Өнөөдрийн хязгаар.');
  } else {
    throw new Error('unknown scenario ' + scenario);
  }
  console.log('ok');
})().catch(error => { console.error(error); process.exit(1); });
