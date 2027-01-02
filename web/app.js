"use strict";
const $ = id => document.getElementById(id);
const el = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };
const SVG_SPEAKER = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" aria-hidden="true"><path d="m11 4-5 4H3v8h3l5 4V4Z"/><path d="M15 8a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14"/></svg>';

// ---- state -----------------------------------------------------------------------------------
const turns = [];
let asking = false;            // a question is being answered
let voiceBusy = false;         // speech is being recognised or prepared
let voice = {};                // the server's voice state
let sttToken = "";             // this page's token for the speech service routes
let pendingClarification = null;   // {id}: the next short reply answers the assistant's question
const ownedClarifications = new Set();
const ownedAudio = new Set();  // recordings and spoken replies this page created on the server
let transcription = null;      // {id}: the recognised text now in the box came from this recording
let mic = { stream: null, recorder: null, timer: null, epoch: 0, starting: false };
let recorded = null, recordedURL = null;
let speakGeneration = 0, askGeneration = 0, sttRequest = null;
// 2026-12-09 (website report 3.4-2, 3.4-7): the public profile from /api/status; null = the local chat, everything shown.
let profile = null;
const offered = key => !profile || profile[key] === true;
// 2026-12-09 (question log report 3.5 (a)): the log's state from /api/status; off = nothing new on the page.
let questionLog = { enabled: false };
// 2026-12-09 (website report 3.4-9): once the server says today's speech allowance is used up, the button stays off
// on this page; the server's message already says to type the question.
const dayLimit = { stt: false, tts: false };

// 2026-12-09 (website report 3.4-10, 3.7 «Мессеж»): the app's own error codes and a proxy's non-JSON error pages
// become plain messages that say what happened and what to do now.
const BUSY_MESSAGE = "Түр олон асуулт ирлээ. Хэсэг хүлээгээд дахин асууна уу, эсвэл асуултаа бичээрэй.";
function plainError(status, value) {
  const code = typeof value?.code === "string" ? value.code : "";
  const own = typeof value?.error === "string" && value.error.trim() ? value.error : "";
  if (code === "audio_too_long" || code === "audio_too_large" || status === 413) return "Бичлэг хэт урт байна. 30 секундээс богино асуултаар дахин оролдоно уу.";
  if (code === "daily_limit_reached") return own || BUSY_MESSAGE;
  // 2026-12-09: the speech service's own quota message («…нэг минутын дараа…») is more exact than the busy line.
  if (code === "gemini_http_429") return own || BUSY_MESSAGE;
  if (status === 429) return BUSY_MESSAGE;
  if (own) return own;
  if ([502, 503, 504].includes(status)) return "Туслах түр ажиллахгүй байна. Хэсэг хүлээгээд дахин оролдоно уу, эсвэл сургуулийн ресепшнд хандана уу.";
  return "Сервер хүсэлтийг боловсруулж чадсангүй. Дахин оролдоно уу.";
}
async function readReply(response) {
  let value = null;
  try { value = await response.json(); } catch { value = null; }
  if (!response.ok) { const error = Error(plainError(response.status, value)); error.status = response.status; error.code = value?.code; throw error; }
  if (value === null) throw Error("Серверийн хариуг уншиж чадсангүй. Дахин оролдоно уу.");
  return value;
}

async function api(path, body, timeout = 45000) {
  const controller = new AbortController(), timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await fetch(path, { method: body ? "POST" : "GET", headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined, signal: controller.signal });
    return await readReply(response);
  } catch (error) {
    if (error.name === "AbortError") throw Error("Хүлээх хугацаа дууслаа. Сервер ажиллаж байгаа эсэхийг шалгаад дахин оролдоно уу.");
    throw error;
  } finally { clearTimeout(timer); }
}

// ---- the entrance (2026-12-26) ----------------------------------------------------------------
// Opening the page asks who is there: a visitor goes to the questions, staff to the sign-in. Asked once per browser tab,
// so a reload in the middle of a talk does not ask again; the name at the top leads back to this first screen.
const ENTERED_KEY = "nmct-entered";
function entered() { try { return sessionStorage.getItem(ENTERED_KEY) === "visitor"; } catch { return false; } }
let doors = false;      // whether this copy has a staff page to choose
function showChat() { $("loading").hidden = $("entry").hidden = true; $("app").hidden = false; $("query").focus(); }
function showEntry(back) {
  for (const id of ["enterVisitor", "enterStaff"]) $(id).classList.remove("going");
  $("loading").hidden = $("app").hidden = true; $("entry").hidden = false;
  if (back) $("enterVisitor").focus({ preventScroll: true });       // on opening neither side looks chosen already
}
function walkIn(id, then) {
  // The chosen field spreads over the screen first; without motion it is just a click.
  $(id).classList.add("going");
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) then(); else setTimeout(then, 380);
}
$("enterVisitor").addEventListener("click", () => walkIn("enterVisitor", () => {
  try { sessionStorage.setItem(ENTERED_KEY, "visitor"); } catch {}
  history.pushState({ talk: true, pushed: true }, ""); showChat();
}));
$("enterStaff").addEventListener("click", () => walkIn("enterStaff", () => { location.href = "/admin"; }));
$("toEntry").addEventListener("click", () => {
  if (!doors) return;
  if (history.state?.pushed && !history.state.tree) history.back(); else { history.replaceState(null, ""); showEntry(true); }
});
// The phone's own «Back»: from the tree to the talk, from the talk to the first screen, never straight out of the site.
window.addEventListener("popstate", event => {
  const at = event.state, open = $("app").classList.contains("tree-open");
  if (open && !at?.tree) closeTree();
  if (open && at?.talk) $("toggleTree").focus(); else if (doors) at?.talk ? showChat() : showEntry(true);
});
window.addEventListener("pageshow", event => { if (event.persisted && !$("entry").hidden) showEntry(true); });      // «Back» from the staff page

// ---- rendering an answer ---------------------------------------------------------------------
// The server sends plain text. Blank lines separate blocks; a block of «• …» lines is a list, a block of
// «Нэр: утга» lines is a small table, a short first line without a full stop is a heading.
function renderAnswer(text) {
  const box = el("div", undefined, "answer"), lists = [], sources = [];
  for (const block of text.split(/\n\s*\n/)) {
    let lines = block.split("\n").map(line => line.trim()).filter(Boolean);
    // «(Эх сурвалж: …)» stands last, as a quiet line of its own.
    lines = lines.filter(line => { const said = /^\((Эх сурвалж: .+)\)$/.exec(line); if (said) sources.push(said[1]); return !said; });
    if (!lines.length) continue;
    const bullet = line => /^[•\-–]\s+/.test(line);
    const fact = line => !bullet(line) && /^[^:.!?]{2,34}:\s+\S/.test(line) && !/^https?:/.test(line);
    const heading = lines.length > 1 && lines[0].length <= 90 && !bullet(lines[0]) && !fact(lines[0]) && (/[?:]$/.test(lines[0]) || !/[.!…]$/.test(lines[0]));
    if (heading) { box.append(el("h3", lines[0].replace(/:$/, ""))); lines = lines.slice(1); }
    let list = null, facts = null, paragraph = [];
    const flush = () => {
      if (!paragraph.length) return;
      let rest = paragraph.join("\n"); paragraph = [];
      if (!box.children.length) {
        // What was asked for comes first in the text, so a short first sentence stands large: «Сургалтын алба: 4-р давхар,
        // 406 тоот.», the hours after it in the text size. One that the next sentence turns around stays with it.
        const [lead, ...more] = rest.replace(/^([^\n]{12,}?[^\s.]{2}[.!?]) (?=[А-ЯЁӨҮ])/, "$1\n").split("\n");
        if (lead.length <= 120 && !/^(Харин|Гэхдээ|Гэвч|Эсвэл)(?![а-яёөү])/.test(more[0] || "")) { box.append(el("p", lead, "lead")); rest = more.join("\n"); }
      }
      if (rest) box.append(el("p", rest));
    };
    for (const line of lines) {
      if (bullet(line)) { flush(); facts = null; if (!list) { list = el("ul"); lists.push(list); box.append(list); } list.append(el("li", line.replace(/^[•\-–]\s+/, ""))); continue; }
      list = null;
      if (line.endsWith(":") && line.length <= 60) { flush(); facts = null; box.append(el("h3", line.slice(0, -1))); continue; }
      if (line.startsWith("Лавлах газар: ")) { flush(); facts = null; box.append(el("p", line, "where")); continue; }
      if (fact(line) && lines.filter(fact).length >= 2) {
        flush(); if (!facts) { facts = el("dl", undefined, "facts"); box.append(facts); }
        const at = line.indexOf(":"); facts.append(el("dt", line.slice(0, at)), el("dd", line.slice(at + 1).trim())); continue;
      }
      facts = null; paragraph.push(line);
    }
    flush();
  }
  // «Нэр — ажил» lists stand in two columns.
  for (const list of lists) {
    const pairs = [...list.children].map(item => /^([^—]{2,60}?) — ([^—]+)$/.exec(item.textContent));
    if (!pairs.every(Boolean)) continue;
    list.className = "people"; pairs.forEach((pair, at) => list.children[at].replaceChildren(el("b", pair[1]), el("span", pair[2])));
  }
  for (const said of sources) box.append(el("p", said, "hint said-source"));
  return box;
}
function sourceList(citations) {
  const merged = new Map();
  for (const c of citations) {
    const key = c.document_id + "@" + c.version + "@" + c.source_url_or_filename;
    if (!merged.has(key)) merged.set(key, { ...c, locators: new Set() });
    if (c.locator) merged.get(key).locators.add(c.locator);
  }
  const list = el("ul");
  for (const c of merged.values()) {
    const item = el("li"); let url;
    try { url = new URL(c.source_url_or_filename); } catch {}
    if (url && ["https:", "http:"].includes(url.protocol)) { const a = el("a", c.title || c.document_id); a.href = url.href; a.target = "_blank"; a.rel = "noopener noreferrer"; item.append(a); }
    else item.append(el("span", c.title || c.document_id));
    item.append(el("span", (String(c.source_url_or_filename || "").startsWith("school-document:") ? " · сургуулийн өгсөн баримт" : " · сургуулийн сайт") + (c.retrieved_at ? " · " + c.retrieved_at.slice(0, 10) + "-ны байдлаар" : "")));
    if (c.locators.size) item.append(el("div", [...c.locators].join(" · "), "locator"));
    list.append(item);
  }
  return list;
}
function teacherCards(cards) {
  if (!Array.isArray(cards)) return null;
  const list = el("div", undefined, "cards"); let count = 0;
  for (const card of cards) {
    if (!card || typeof card.name !== "string") continue;
    let source; try { source = new URL(card.source_url); } catch { continue; }
    if (source.protocol !== "https:" || source.hostname !== "nmct.edu.mn") continue;
    const box = el("article", undefined, "card");
    if (offered("teacher_media") && typeof card.image_url === "string" && /^\/api\/teacher-media\/teacher-[a-f0-9]{24}$/.test(card.image_url)) {
      const image = document.createElement("img"); image.src = card.image_url; image.alt = card.name + " — сургуулийн сайт дээрх зураг"; image.loading = "lazy";
      image.addEventListener("error", () => image.remove(), { once: true }); box.append(image);
    }
    const info = el("div"); info.append(el("h4", card.name));
    if (typeof card.role === "string") info.append(el("p", card.role));
    if (typeof card.department === "string") info.append(el("p", card.department));
    const link = el("a", "Сайтаас үзэх ↗"); link.href = source.href; link.target = "_blank"; link.rel = "noopener noreferrer"; info.append(link);
    box.append(info); list.append(box); if (++count === 6) break;
  }
  return count ? list : null;
}
function optionButtons(texts, onPick) {
  const options = el("div", undefined, "options");
  for (const text of [...new Set(texts)].filter(t => typeof t === "string" && t.trim()).slice(0, 4)) {
    const button = el("button", text); button.type = "button"; button.dataset.pick = "1";
    button.addEventListener("click", () => onPick(text)); options.append(button);
  }
  return options;
}
// 2026-12-21 (board U1214-2, U1214-3): «Тус болсон уу?» under an answer; «Үгүй» asks what was wrong. The server
// counts one choice per answer by week, without the question or the reply (answer_feedback.py).
const RATE_REASONS = [["wrong", "Хариулт буруу"], ["incomplete", "Хариулт дутуу"], ["other", "Миний асуусан зүйл биш"]];
function rateBox(token) {
  const box = el("div", undefined, "rate"), label = el("span", "Тус болсон уу?"), buttons = el("span", undefined, "rate-buttons");
  box.append(label, buttons);
  const send = async choice => {
    box.querySelectorAll("button").forEach(button => { button.disabled = true; });
    try {
      const reply = await api("/api/feedback", { token, choice }, 15000);
      label.textContent = !reply.counted ? "Энэ хариултын үнэлгээг аль хэдийн авсан эсвэл хугацаа нь өнгөрсөн байна."
        : choice === "helpful" ? "Баярлалаа!" : "Баярлалаа. Хариултыг засахад ашиглана. Яаралтай бол сургуулийн ресепшнд хандана уу.";
      buttons.replaceChildren();
    } catch (error) { label.textContent = "Үнэлгээг илгээж чадсангүй: " + error.message; box.querySelectorAll("button").forEach(button => { button.disabled = false; }); }
  };
  const button = (text, onClick) => { const b = el("button", text); b.type = "button"; b.addEventListener("click", onClick); buttons.append(b); return b; };
  button("Тийм", () => send("helpful"));
  button("Үгүй", () => {
    label.textContent = "Юу нь болоогүй вэ?"; buttons.replaceChildren();
    for (const [choice, text] of RATE_REASONS) button(text, () => send(choice));
  });
  return box;
}
function hasReply(result) { return [result?.answer, result?.clarification?.question, result?.message].some(v => typeof v === "string" && v.trim()); }

function renderTurn(turn, result) {
  turn.result = result; const target = turn.body; target.replaceChildren();
  if (["raw_stt", "edited_stt"].includes(result.input_lineage?.kind) && !turn.lineage) {
    const provenance = el("details"); provenance.append(el("summary", result.input_lineage.kind === "edited_stt" ? "Таньсан текстийг зассан" : "Дуунаас таньсан"), el("div", "Анхны танилт: " + result.input_lineage.raw_text));
    turn.user.append(provenance); turn.lineage = provenance;
  }
  if (result.conversation?.applied && result.conversation.resolved_query !== turn.query) target.append(el("p", "Тодруулсан асуулт: " + result.conversation.resolved_query, "notice"));
  if (typeof result.question_plan?.followup?.rewritten === "string") target.append(el("p", "Өмнөх асуулттай холбож ойлгосон нь: " + result.question_plan.followup.rewritten, "notice"));
  // Said only when it differs from what was typed: the visitor's own words repeated back say nothing.
  const letters = text => String(text).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ""), understoodAs = text => { if (letters(text) !== letters(turn.query)) target.append(el("p", "Ингэж ойлголоо: «" + text + "»", "notice")); };
  if (typeof result.latin_script?.read_as === "string") understoodAs(result.latin_script.read_as);
  if (typeof result.read_as === "string") understoodAs(result.read_as);
  // 11/26: an everyday wording or a word typed without vowels was read as another question — show which one.
  const readAs = result.question_plan?.compound ? [] : (result.question_plan?.parts || []).filter(part => (part.rewrites || []).some(rewrite => rewrite.rule === "everyday_wording" || rewrite.rule === "vowelless_typing"));
  if (readAs.length === 1 && typeof readAs[0].query === "string" && typeof result.latin_script?.read_as !== "string") understoodAs(readAs[0].query);
  const answer = typeof result.answer === "string" && result.answer.trim() ? result.answer : "";
  const note = [result.clarification?.question, result.message].find(v => typeof v === "string" && v.trim()) || "";
  const understood = /^Таны асуултыг/.test(note);     // «Таны асуултыг «…» гэж ойлгож хариуллаа.»
  if (answer) {
    if (note && understood) target.append(el("p", note, "notice"));
    target.append(renderAnswer(answer));
    if (note && !understood && note !== answer) target.append(el("p", note, "where"));
  } else {
    // Nothing found: what is known first, then where to ask in its own box.
    const where = typeof result.referral?.text === "string" && note.endsWith(result.referral.text) ? result.referral.text : "";
    const lead = where ? note.slice(0, note.length - where.length).trim() : note;
    target.append(renderAnswer(lead || (where ? "Энэ талаар мэдээлэл олдсонгүй." : "Энэ асуултын хариу олдсонгүй.")));
    if (where) target.append(el("p", where, "where"));
  }
  if (typeof result.more === "string" && result.more) target.append(optionButtons([result.more], text => submit(text)));     // the rest of a long text, one press away
  const cards = teacherCards(result.teacher_cards); if (cards) target.append(cards);
  const clarify = (result.clarification?.options || []).map(option => {
    if (typeof option?.question !== "string") return null;
    const years = option.question.match(/20\d{2}\s*[–—-]\s*20\d{2}/);
    return result.clarification.kind === "missing_year" && result.conversation?.clarification_id ? (years?.[0] || option.question.match(/20\d{2}/)?.[0] || option.question) : option.question;
  }).filter(Boolean);
  if (clarify.length) target.append(optionButtons(clarify, text => submit(text, { keepClarification: true })));
  else if (Array.isArray(result.suggestions) && result.suggestions.length) target.append(el("p", result.suggestions_kind === "nearest_stored_questions" ? "Та үүнийг асуусан уу?" : "Ингэж асууж болно:", "hint"), optionButtons(result.suggestions, text => submit(text)));
  if (result.citations?.length) {
    const sources = el("details", undefined, "sources"); const unique = new Set(result.citations.map(c => c.source_url_or_filename));
    sources.append(el("summary", "Эх сурвалж · " + unique.size), sourceList(result.citations)); target.append(sources);
    for (const said of target.querySelectorAll(".said-source")) sources.append(said);     // one place for the sources, not two
  } else if (result.answer_kind === "reception_table_lookup" && answer) {
    target.append(el("p", "Эх сурвалж: сургуулиас өгсөн хүснэгт (өрөө, ажилтан, анги, хичээлийн хуваарь)" + (result.reception?.given_on ? ", " + result.reception.given_on : "") + ".", "hint"));
  }
  if (result.knowledge && offered("knowledge_panel")) { target.append(placeLine(result.knowledge)); showPlace(result.knowledge); }
  if (result.speech_notice && offered("listen")) target.append(el("p", result.speech_notice, "hint"));
  if (hasReply(result) && result.can_speak !== false && offered("listen")) {
    const actions = el("div", undefined, "actions"), button = el("button", undefined, "listen"); button.type = "button"; button.innerHTML = SVG_SPEAKER + "<span>Сонсох</span>";
    button.addEventListener("click", () => speak(turn)); actions.append(button); target.append(actions);
  }
  if (typeof result.feedback_token === "string" && /^[0-9a-f]{32}$/.test(result.feedback_token)) target.append(rateBox(result.feedback_token));
  refresh(); showTurn(turn);
}
// ---- the knowledge tree beside the chat (11/26) ----------------------------------------------------------
// The server sends the tree (8 domains since 11/29, with sub-sections and what each holds) and the data sets; every reply
// carries where in the tree it came from (result.knowledge). Nothing here changes an answer.
let knowledge = null;
const COUNT_WORDS = [["pages", "хуудас", "site"], ["sections", "хэсэг", "site"], ["answers", "бэлэн хариулт", "site"], ["rows", "хүснэгтийн мөр", "school"]];
function countBadges(counts) {
  const box = el("div", undefined, "k-counts");
  for (const [key, word, kind] of COUNT_WORDS) if (counts?.[key]) box.append(el("span", counts[key] + " " + word, "k-count " + kind));
  return box;
}
function drawTree() {
  const box = $("kTree"); box.replaceChildren();
  box.append(el("p", (knowledge?.tree || []).length + " хүрээ. Хөх нь сайтын мэдээлэл, ногоон нь сургуулиас өгсөн хүснэгт.", "k-intro"));
  (knowledge?.tree || []).forEach((domain, index) => {
    const card = el("section", undefined, "k-domain"); card.dataset.id = domain.id;
    const head = el("div", undefined, "k-dhead"); head.append(el("span", String(index + 1), "k-num"), el("strong", domain.label));
    card.append(head, countBadges(domain.counts));
    if (domain.children?.length) {
      const chips = el("div", undefined, "k-chips");
      for (const child of domain.children) { const chip = el("span", child.label, "k-chip"); chip.dataset.id = child.id; chips.append(chip); }
      card.append(chips);
    }
    box.append(card);
  });
}
function drawData() {
  const box = $("kData"); box.replaceChildren();
  box.append(el("p", "Туслах зөвхөн доорх мэдээллээс хариулна. Хариулт бүр аль мэдээллээс гарсныг эх сурвалжтай нь харуулдаг.", "k-intro"));
  for (const set of knowledge?.datasets || []) {
    const card = el("article", undefined, "k-set " + set.kind); card.append(el("h4", set.title));
    const list = el("ul"); for (const line of set.lines || []) list.append(el("li", line)); card.append(list);
    if (set.feeds?.length) { const feeds = el("div", undefined, "k-feeds"); for (const name of set.feeds) feeds.append(el("span", name, "k-chip")); card.append(el("p", "Модны хүрээ:", "small"), feeds); }
    // 2026-12-09 (website report 3.4-7): /api/dataset/* is never public, so the public page has no full view.
    if (!profile) {
      const all = el("button", "Бүгдийг харах", "k-all"); all.type = "button";
      all.addEventListener("click", () => openDataView(set.kind)); card.append(all);
    }
    box.append(card);
  }
}
// ---- every row of one data set (11/28: «show our all dataset … now it's just their names») -----------------
const dataCache = {};
let dataShown = null, dataTable = 0;
async function openDataView(kind) {
  $("dataView").hidden = false; $("dvTitle").textContent = "Ачаалж байна…"; $("dvNote").textContent = "";
  $("dvTabs").replaceChildren(); $("dvBody").replaceChildren(); $("dvSearch").value = "";
  try { dataCache[kind] = dataCache[kind] || await api("/api/dataset/" + encodeURIComponent(kind)); }
  catch { $("dvTitle").textContent = "Мэдээллийн санг ачаалж чадсангүй."; return; }
  dataShown = dataCache[kind]; dataTable = 0;
  $("dvTitle").textContent = dataShown.title; $("dvNote").textContent = dataShown.note || "";
  drawDataTabs(); drawDataTable(); $("dvSearch").focus();
}
function drawDataTabs() {
  const tabs = $("dvTabs"); tabs.replaceChildren();
  if ((dataShown.tables || []).length < 2) return;
  dataShown.tables.forEach((table, index) => {
    const button = el("button", table.name, index === dataTable ? "on" : ""); button.type = "button";
    button.addEventListener("click", () => { dataTable = index; drawDataTabs(); drawDataTable(); });
    tabs.append(button);
  });
}
function drawDataTable() {
  const body = $("dvBody"); body.replaceChildren();
  const table = (dataShown.tables || [])[dataTable];
  if (!table) { body.append(el("p", "Мэдээлэл алга.", "dv-count")); return; }
  const words = $("dvSearch").value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
  const rows = table.rows.filter(row => { const text = row.join(" ").toLocaleLowerCase(); return words.every(word => text.includes(word)); });
  body.append(el("div", rows.length + " / " + table.rows.length + " мөр", "dv-count"));
  const grid = el("table"), head = el("tr");
  for (const name of table.columns) head.append(el("th", name));
  const thead = el("thead"); thead.append(head); grid.append(thead);
  const tbody = el("tbody"), long = new Set(table.long || []);
  for (const row of rows.slice(0, 1000)) {
    const line = el("tr");
    row.forEach((value, index) => {
      const cell = el("td"), text = value === null || value === undefined ? "" : String(value);
      if (long.has(index) && text.length > 220) {
        const more = el("details"); more.append(el("summary", text.replace(/\s+/g, " ").slice(0, 200) + "…"), el("div", text)); cell.append(more);
      } else if (/^https?:\/\//.test(text) && !text.includes("\n")) {
        const link = el("a", text); link.href = text; link.target = "_blank"; link.rel = "noopener"; cell.append(link);
      } else cell.textContent = text;
      cell.dataset.label = table.columns[index]; line.append(cell);
    });
    tbody.append(line);
  }
  grid.append(tbody); body.append(grid);
}
function closeDataView() { $("dataView").hidden = true; }
$("dvClose").addEventListener("click", closeDataView);
$("dataView").addEventListener("click", event => { if (event.target === $("dataView")) closeDataView(); });
document.addEventListener("keydown", event => {
  if (event.key !== "Escape" || document.querySelector("dialog[open]")) return;
  if (!$("dataView").hidden) closeDataView(); else if ($("app").classList.contains("tree-open")) leaveTree();
});
$("dvSearch").addEventListener("input", () => { if (dataShown) drawDataTable(); });
function showTab(tab) {
  const tree = tab === "tree";
  $("kTree").hidden = !tree; $("kData").hidden = tree;
  $("kTabTree").classList.toggle("on", tree); $("kTabData").classList.toggle("on", !tree);
  $("kTabTree").setAttribute("aria-selected", String(tree)); $("kTabData").setAttribute("aria-selected", String(!tree));
}
function placeText(place) {
  return place.domain + (place.topic ? " › " + place.topic : "") + (place.source_label ? " · " + place.source_label : "");
}
function showPlace(info) {
  document.querySelectorAll(".k-domain.hit,.k-domain.asked,.k-chip.hit").forEach(node => node.classList.remove("hit", "asked"));
  const now = $("kNow"); now.replaceChildren();
  if (!info) return;
  const found = Array.isArray(info.places) && info.places.length;
  if (found) {
    now.append(el("strong", "Энэ асуултын хариулт олдсон газар:", "ok"));
    for (const place of info.places) {
      now.append(el("div", "✓ " + placeText(place)));
      document.querySelector('.k-domain[data-id="' + CSS.escape(place.domain_id) + '"]')?.classList.add("hit");
      if (place.topic_id) document.querySelector('.k-chip[data-id="' + CSS.escape(place.topic_id) + '"]')?.classList.add("hit");
    }
  } else {
    now.append(el("strong", "Энэ асуултын хариулт олдсонгүй.", "miss"));
    const asked = (info.asked || []).map(item => item.domain);
    now.append(el("div", asked.length ? "Хайсан хүрээ: " + asked.join(", ") : "Асуулт модны аль хүрээнд хамаарахыг тодорхойлж чадсангүй."));
    for (const item of info.asked || []) document.querySelector('.k-domain[data-id="' + CSS.escape(item.domain_id) + '"]')?.classList.add("asked");
  }
  showTab("tree");
  document.querySelector(".k-domain.hit,.k-domain.asked")?.scrollIntoView({ block: "center", behavior: "auto" });
}
function placeLine(info) {
  const button = el("button", undefined, "kplace"); button.type = "button"; button.title = "Мэдлэгийн модноос харах";
  const found = Array.isArray(info?.places) && info.places.length;
  const dot = el("span", undefined, "kdot " + (found ? (info.places[0].source === "table" ? "school" : "site") : "miss"));
  const words = found ? "Мэдлэгийн мод: " + info.places.map(placeText).join("; ") : "Мэдлэгийн мод: олдсонгүй" + ((info?.asked || []).length ? " — хайсан хүрээ: " + info.asked.map(item => item.domain).join(", ") : "");
  button.append(dot, el("span", words));
  button.addEventListener("click", () => { openTree(); showPlace(info); $("kTabTree").focus({ preventScroll: true }); });
  return button;
}
// On a narrow screen the tree covers the talk, so opening it is a step that «Back» undoes.
function openTree() {
  $("app").classList.remove("tree-closed"); $("app").classList.add("tree-open");
  if (!window.matchMedia("(min-width: 1101px)").matches && !history.state?.tree) history.pushState({ ...history.state, tree: true }, "");
}
function leaveTree() { if (history.state?.tree) history.back(); else { closeTree(); $("toggleTree").focus(); } }
function closeTree() { $("app").classList.add("tree-closed"); $("app").classList.remove("tree-open"); }
$("toggleTree").addEventListener("click", () => {
  const app = $("app"), wide = window.matchMedia("(min-width: 1101px)").matches;
  const visible = wide ? !app.classList.contains("tree-closed") : app.classList.contains("tree-open");
  if (visible) leaveTree(); else { openTree(); $("kTabTree").focus({ preventScroll: true }); }
});
$("kClose").addEventListener("click", leaveTree);
$("kTabTree").addEventListener("click", () => showTab("tree"));
$("kTabData").addEventListener("click", () => showTab("data"));
// Loaded once /api/status has said whether the panel is offered (2026-12-09: the public profile may hide it).
async function loadKnowledge() {
  try { knowledge = await api("/api/knowledge"); drawTree(); drawData(); if (offered("dataset_tab") && new URLSearchParams(location.search).get("tab") === "data") showTab("data"); }
  catch { $("kTree").replaceChildren(el("p", "Мэдлэгийн модыг ачаалж чадсангүй.", "k-intro")); }
}
// A long answer is read from its first line: the question goes to the top, not the end of the answer to the bottom.
function showTurn(turn) { turn.user.scrollIntoView({ block: "start", behavior: "smooth" }); }
function scrollDown() { const area = $("scroll"); area.scrollTo({ top: area.scrollHeight, behavior: "smooth" }); }
// Before the first question the box stands at the top with ready questions under it; then it waits below the talk.
function showStart(on) { $("welcome").hidden = !on; $("app").classList.toggle("start", on); sizeBox(); }
function sizeBox() { const box = $("query"); box.style.height = "auto"; box.style.height = Math.min(box.scrollHeight, 160) + "px"; }

// ---- asking ----------------------------------------------------------------------------------
// Question log report 3.5 (a): with the log on, the box asks for no name, register or phone.
const askPlaceholder = () => "Асуултаа бичнэ үү";
function showFollowupBar() { $("followupBar").hidden = !pendingClarification; $("query").placeholder = pendingClarification ? "Тодруулгын хариугаа энд бичээрэй…" : askPlaceholder(); }

// ---- the question log notice (2026-12-09, question log report 3.5 (a), (в), (г); only when the log is on) -------------
// «Хадгалуулахгүй»: one true/false in sessionStorage, no ID; every question of this tab then carries no_log: true.
const NO_LOG_KEY = "nmct-no-log";
function noLogChosen() { try { return sessionStorage.getItem(NO_LOG_KEY) === "true"; } catch { return false; } }
function showLogLine() {
  $("logLine").hidden = !questionLog.enabled;
  if (!questionLog.enabled) return;
  const off = noLogChosen(), until = questionLog.delete_by ? questionLog.delete_by + " хүртэл " : "";
  $("logText").textContent = off ? "Энэ табын асуултыг тоолохгүй байна."
    : (questionLog.review_queue ? "Хариулт олдоогүй асуултыг " + (questionLog.review_days || 14) + " хоног хадгална."
      : "Асуултын үгийг хадгалахгүй, хариулт олдсон эсэхийг л " + until + "тоолно.");
  $("noLog").textContent = off ? "Буцаах" : "Хадгалуулахгүй";
  $("noLog").setAttribute("aria-pressed", String(off));
}
$("noLog").addEventListener("click", () => { try { sessionStorage.setItem(NO_LOG_KEY, String(!noLogChosen())); } catch {} showLogLine(); });
function fillLogDetails() {
  const box = $("logDetailsBody"); box.replaceChildren();
  const section = (title, lines) => { const list = el("ul"); for (const line of lines) list.append(el("li", line)); box.append(el("h3", title), list); };
  section("Юу бүртгэдэг", ["асуусан огноо, цаг (минутгүй), гараг;", "туслах хариулсан, хүн рүү илгээсэн, тодруулсан, эсвэл хариулт олоогүй эсэх;", "ямар төрлийн хариулт өгсөн, хэр удаан хариулсан;", "өмнөх асуултын үргэлжлэл эсэх."]
    .concat(questionLog.feedback ? ["хариултын доорх «Тус болсон уу?»-д дарсан эсэхийг долоо хоногоор тоолно (асуулт, хариултын текстгүй);"] : [])
    .concat(questionLog.review_queue ? ["хариулт олдоогүй асуултын текстийг регистр, утас, имэйл, урт дугаарыг нуусны дараа " + (questionLog.review_days || 14) + " хоног хүртэл."] : []));
  section("Юу хадгалдаггүй", [(questionLog.review_queue ? "бусад асуултын текст" : "асуултын текст") + ", таны нэр, IP хаяг, хөтөч, төхөөрөмж, байршил, cookie, дууны бичлэг, хариултын текст.", "Нэг хүний асуултуудыг хооронд нь холбох дугаар хадгалахгүй."]);
  section("Хэр удаан", [questionLog.delete_by ? questionLog.delete_by + " хүртэл, дараа нь бүгдийг устгана." : "Сургуулийн тогтоосон огноо хүртэл, дараа нь бүгдийг устгана."]);
  section("Татгалзвал", ["Доорх «Хадгалуулахгүй»-г дарна уу. Туслах яг адилхан ажиллана."]);
  section("Автомат шийдвэр", ["Туслах таны талаар ямар ч шийдвэр гаргахгүй. Зөвхөн сургуулийн эх сурвалжаас мэдээлэл хайж харуулна."]);
  if (questionLog.notice_version) box.append(el("p", "Мэдэгдлийн хувилбар: " + questionLog.notice_version, "small"));
}
$("logMore").addEventListener("click", () => { fillLogDetails(); $("logDetails").showModal(); });
$("closeLogDetails").addEventListener("click", () => $("logDetails").close());
// (г): before sending, a register, phone, e-mail or long number in the box is pointed out on a line under it.
// No lookbehind: older phone browsers reject it and the whole script would stop.
// 2026-12-09 review: the same rules as the server's mask() (question_log.py, question log report 3.4 M1, M4–M8):
// digits joined by a space or by «-», «–», «.», «/»; an address without a domain ending («bat@gmail»); money
// («1 200 000 төгрөг», «төлбөр 350000»), school years («2025-2026», «2025 2026») and dates («2026-12-09») stay.
const SEP = "(?:\\s?[-–./]\\s?|\\s)?";
const PERSONAL = [["регистрийн дугаар", /[А-ЯЁӨҮа-яёөүA-Za-z]{2}[\s-]?\d{8}(?!\d)/g], ["имэйл", /[\w.+-]+@[\w-]+(?:\.[\w-]+)*/g],
  ["утасны дугаар", new RegExp("(^|[^\\d])(?:\\+976" + SEP + ")?\\d(?:" + SEP + "\\d){7}(?!\\d)", "g")],
  ["урт дугаар", new RegExp("(^|[^\\d])\\d(?:" + SEP + "\\d){5,}(?!\\d)", "g")]];
const NUMBER_KINDS = new Set(["утасны дугаар", "урт дугаар"]);
const DATE_SPAN = /(^|[^\d])(?:(?:19|20)\d{2}([-./])(?:0?[1-9]|1[0-2])\2(?:0?[1-9]|[12]\d|3[01])|((?:19|20)\d{2})(\s?[-–/]\s?|\s)((?:19|20)\d{2}))(?!\d)/g;
const CURRENCY_AFTER = /^\s?(?:төгрөг|төг(?![а-яёөүa-z])|₮)/i;
const AMOUNT_AFTER = /^\s?(?:сая(?![а-яёөү])|мянган?(?![а-яёөү]))/i;
const FEE_BEFORE = /төлбөр\S*(?:\s+\S+){0,2}\s*$/i;
function moneyAmount(number, after, before) {
  // Eight digits stay only before the currency itself; «төлбөр» before a number covers 6–7 digits (as the server).
  if (number.trim().startsWith("+")) return false;
  const digits = (number.match(/\d/g) || []).length;
  if (CURRENCY_AFTER.test(after)) return true;
  if (digits === 8) return false;
  if (AMOUNT_AFTER.test(after)) return true;
  return digits < 8 && FEE_BEFORE.test(before);
}
function withoutPersonal(text, found) {
  const kept = [];
  let rest = text.replace(DATE_SPAN, (match, before, dateSep, first, yearSep, second) => {
    const date = dateSep || (yearSep && yearSep.trim()) || (Number(second) - Number(first) > 0 && Number(second) - Number(first) <= 10);
    if (!date) return match;
    kept.push(match.slice(before.length)); return before + "\u0000" + (kept.length - 1) + "\u0000";
  });
  for (const [name, pattern] of PERSONAL) {
    rest = rest.replace(pattern, (...args) => {
      const match = args[0], grouped = typeof args[1] === "string", before = grouped ? args[1] : "";
      const offset = grouped ? args[2] : args[1], whole = grouped ? args[3] : args[2];
      if (NUMBER_KINDS.has(name) && moneyAmount(match.slice(before.length), whole.slice(offset + match.length), whole.slice(0, offset + before.length))) return match;
      found?.add(name); return before + " ";
    });
  }
  return rest.replace(/\u0000(\d+)\u0000/g, (match, index) => kept[Number(index)]).replace(/\s{2,}/g, " ").trim();
}
function personalKinds(text) { const found = new Set(); withoutPersonal(text, found); return PERSONAL.map(([name]) => name).filter(name => found.has(name)); }
function stripPersonal(text) { return withoutPersonal(text); }
function hidePersonalWarning() { $("piiWarn").hidden = true; }
// 2026-12-09 review: the check may be wrong («Ресепшний утас 7011 1234 мөн үү?»), so the same text sent again goes as typed.
let warnedText = null;
function warnPersonal(query) {
  if (!questionLog.enabled || noLogChosen()) return false;
  if (warnedText !== null && query === warnedText) { warnedText = null; return false; }
  const kinds = personalKinds(query); if (!kinds.length) { warnedText = null; return false; }
  warnedText = query;
  $("piiText").textContent = "Энд " + kinds.join(" / ") + " байх шиг байна. Туслахад хувийн мэдээлэл хэрэггүй. Өөрчлөхгүй илгээх бол «Асуух» товчийг дахин дарна уу.";
  $("piiWarn").hidden = false; return true;
}
$("piiStrip").addEventListener("click", () => {
  hidePersonalWarning(); const cleaned = stripPersonal($("query").value);
  $("query").value = cleaned; sizeBox(); refresh(); if (cleaned) $("form").requestSubmit(); else $("query").focus();
});
$("piiEdit").addEventListener("click", () => { hidePersonalWarning(); $("query").focus(); });
async function dropClarifications(ids) { if (!ids.length) return; for (const id of ids) ownedClarifications.delete(id); try { await api("/api/conversation/reset", { clarification_ids: ids }); } catch {} }
function clearClarification() { const previous = pendingClarification; pendingClarification = null; showFollowupBar(); if (previous) dropClarifications([previous.id]); }

function addTurn(query) {
  const turn = { query, result: null, clarification: pendingClarification, transcriptionId: transcription?.id || null };
  pendingClarification = null; showFollowupBar(); turns.push(turn); showStart(false);
  turn.user = el("div", query, "user");
  const row = el("article", undefined, "assistant"), mark = el("div", "✦", "assistant-mark"); mark.setAttribute("aria-hidden", "true");
  turn.body = el("div", undefined, "body"); row.append(mark, turn.body); turn.row = row;
  $("messages").append(turn.user, row); return turn;
}
async function ask(turn) {
  if (asking) return;
  asking = true; const generation = ++askGeneration; stopSpeech();
  turn.body.replaceChildren(el("p", "Хариулт хайж байна", "waiting")); $("status").textContent = ""; refresh(); scrollDown();
  try {
    // A short follow-up («Имэйл нь?») may borrow what the previous question named, within three minutes.
    const prior = turns[turns.indexOf(turn) - 1];
    // 11/28 (3): what the previous answer was about (the server's context_query: the office it named, the last part asked),
    // within ten minutes — a visitor reads a long answer before asking on.
    const context = !turn.clarification && prior?.result && Date.now() - (prior.answeredAt || 0) < 600000 ? (prior.result.context_query || prior.result.question_plan?.followup?.rewritten || prior.result.query || prior.query) : null;
    // 12/24: whom, which class, office or day the talk is about (dialogue_focus.py), so «имэйл нь?» stays about that person.
    const focus = prior?.result && Date.now() - (prior.answeredAt || 0) < 600000 ? prior.result.focus : null;
    // 12/26: the numbers of the replies shown here, so «бүтнээр нь», «2 дахь нь», «тийм үү» are about what was just said
    // (talk_memory.py). The server keeps its own replies for an hour, in memory only; no text goes back from here.
    const talk = turns.slice(0, turns.indexOf(turn)).filter(one => one.result?.turn_id && Date.now() - (one.answeredAt || 0) < 3600000).slice(-12).map(one => one.result.turn_id);
    const result = await api("/api/route", { query: turn.query, ...(talk.length ? { talk } : {}), ...(turn.clarification ? { clarification_id: turn.clarification.id } : {}), ...(turn.transcriptionId ? { transcription_id: turn.transcriptionId } : {}), ...(typeof context === "string" && context.trim() ? { context_query: context.slice(0, 300) } : {}), ...(focus && Object.keys(focus).length ? { focus } : {}), ...(questionLog.enabled && noLogChosen() ? { no_log: true } : {}) }, 120000);
    turn.answeredAt = Date.now();
    if (turn.clarification) ownedClarifications.delete(turn.clarification.id);
    const id = result.conversation?.clarification_id;
    if (generation !== askGeneration) { if (id) dropClarifications([id]); return; }
    pendingClarification = id ? { id } : null; if (id) ownedClarifications.add(id); showFollowupBar();
    renderTurn(turn, result);
  } catch (error) {
    if (generation !== askGeneration) return;
    if (turn.clarification) { dropClarifications([turn.clarification.id]); turn.clarification = null; }
    const retry = el("button", "Дахин оролдох", "ghost"); retry.type = "button"; retry.addEventListener("click", () => { turn.transcriptionId = null; ask(turn); });     // a recording the server has let go refused every retry (12/25)
    turn.body.replaceChildren(el("p", "Хариулт авч чадсангүй: " + error.message, "failed"), retry); scrollDown();
  } finally { if (generation === askGeneration) { asking = false; refresh(); } }
}
function submit(text, { keepClarification = false } = {}) {
  if (asking || voiceBusy || mic.starting || mic.recorder?.state === "recording") return;
  if (!keepClarification) clearClarification();
  transcription = null; $("query").value = ""; sizeBox(); ask(addTurn(text));
}
$("form").addEventListener("submit", event => {
  event.preventDefault();
  if (asking || voiceBusy || mic.starting || mic.recorder?.state === "recording") return;
  const query = $("query").value.trim(); if (!query) return;
  if (warnPersonal(query)) return;
  hidePersonalWarning();
  const turn = addTurn(query); transcription = null; $("query").value = ""; sizeBox(); clearCapture(); ask(turn);
});
$("query").addEventListener("keydown", event => { if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); if (!$("send").disabled) $("form").requestSubmit(); } });
// Typed over the recognised words: once none of them is left it is a typed question, not a corrected recording (12/25).
const wordsOf = text => (text.toLowerCase().match(/[\p{L}\p{N}]{3,}/gu) || []);
$("query").addEventListener("input", () => {
  if (transcription) { const left = new Set(wordsOf($("query").value)); if (!wordsOf(transcription.text).some(word => left.has(word))) transcription = null; }
  sizeBox(); refresh();
});
$("clearFollowup").addEventListener("click", () => { clearClarification(); $("query").focus(); });
document.querySelectorAll("[data-example]").forEach(button => button.addEventListener("click", () => submit(button.dataset.example)));

// ---- speech: listening to a reply ------------------------------------------------------------
const dock = el("div", undefined, "dock"), player = document.createElement("audio"), dockStatus = el("p", undefined, "hint");
player.controls = true; player.hidden = true; dock.append(dockStatus, player);
function stopSpeech() { ++speakGeneration; player.pause(); player.removeAttribute("src"); player.load(); player.hidden = true; dockStatus.textContent = ""; dock.remove(); }
async function speak(turn) {
  if (!hasReply(turn.result) || voiceBusy || asking || mic.starting || mic.recorder?.state === "recording") return;
  stopSpeech(); const generation = speakGeneration, result = turn.result; voiceBusy = true; turn.body.append(dock); dockStatus.textContent = "Дуут хариултыг бэлтгэж байна…"; refresh(); scrollDown();
  try {
    const reply = await api("/api/voice/speak", { query: result.query || turn.query, voice: $("voice").value, package_id: result.package_id, release_token: result.content_release?.activation_token ?? null, ...(result.response_id ? { response_id: result.response_id } : {}) });
    ownedAudio.add(reply.id);
    if (generation !== speakGeneration) { dropAudio([reply.id]); return; }
    player.src = reply.audio_url; player.hidden = false; dockStatus.textContent = ""; player.playbackRate = Number($("speed").value);
    try { await player.play(); } catch { dockStatus.textContent = "Дуу бэлэн. ▶ дарж сонсоно уу."; }
  } catch (error) { if (error.code === "daily_limit_reached") dayLimit.tts = true; if (generation === speakGeneration) dockStatus.textContent = error.message; }
  finally { voiceBusy = false; refresh(); }
}
$("speed").addEventListener("change", () => { player.playbackRate = Number($("speed").value); });
$("voice").addEventListener("change", stopSpeech);
async function dropAudio(ids) {
  const pending = [...new Set(ids)];
  for (let start = 0; start < pending.length; start += 100) { const batch = pending.slice(start, start + 100); try { await api("/api/voice/reset", { ids: batch }); for (const id of batch) ownedAudio.delete(id); } catch { return; } }
}

// ---- speech: asking by voice -----------------------------------------------------------------
function sttReady() { return voice.gemini?.ready === true; }
function showSttState() {
  const cloud = voice.gemini || {};
  // The public page has no key box (website report 3.4-2): it only says whether speech works now.
  if (profile) { $("sttState").textContent = cloud.ready ? "бэлэн" : cloud.retry_after_seconds > 0 ? "түр ачаалалтай; " + cloud.retry_after_seconds + " секундийн дараа дахин оролдоно уу" : "түр ажиллахгүй байна; асуултаа бичнэ үү"; return; }
  $("sttState").textContent = cloud.ready ? "бэлэн" : cloud.configured ? (cloud.retry_after_seconds > 0 ? "үйлчилгээний хязгаарт хүрсэн; " + cloud.retry_after_seconds + " секундийн дараа дахин оролдоно" : "холболтыг шалгана уу") : $("keyBox").hidden ? "одоогоор ажиллахгүй байна; асуултаа бичнэ үү" : "түлхүүр оруулаагүй";
  if (!cloud.configured && !$("keyBox").hidden) $("keyBox").open = true;
}
async function loadStt({ signal } = {}) {
  const value = await readReply(await fetch("/api/voice/gemini/session", { signal }));
  sttToken = value.csrf_token; voice.gemini = value; showSttState(); refresh();
}
function clearCapture() { $("capture").hidden = true; recorded = null; if (recordedURL) { URL.revokeObjectURL(recordedURL); recordedURL = null; } const p = $("capturePlayer"); p.pause(); p.removeAttribute("src"); p.load(); }
function cancelStt() { const request = sttRequest; if (!request) return; sttRequest = null; clearTimeout(request.timer); request.controller.abort(); voiceBusy = false; }
function stopMic(abandon = false) {
  if (abandon) ++mic.epoch;
  if (mic.timer) clearTimeout(mic.timer); mic.timer = null;
  if (mic.recorder?.state === "recording") mic.recorder.stop();
  if (mic.stream) mic.stream.getTracks().forEach(track => track.stop());
  mic.stream = null; mic.starting = false; refresh();
}
async function recognise() {
  if (!recorded || voiceBusy) return;
  const audio = recorded; transcription = null; $("query").value = ""; sizeBox(); voiceBusy = true; refresh();
  $("status").className = "status"; $("status").textContent = "Яриаг таньж байна…";
  const request = { controller: new AbortController(), timer: null }; sttRequest = request;
  request.timer = setTimeout(() => { if (sttRequest !== request) return; cancelStt(); $("status").textContent = "Яриаг таних хугацаа дууслаа. Дахин бичих эсвэл асуултаа бичиж илгээнэ үү."; refresh(); }, 120000);
  try {
    await loadStt({ signal: request.controller.signal });      // the server may have restarted: a fresh token, no call to Google
    if (sttRequest !== request) return;
    if (!sttReady()) throw Error("Дуу таних үйлчилгээ бэлэн биш байна. Тохиргоог шалгана уу, эсвэл асуултаа бичнэ үү.");
    const response = await fetch("/api/voice/transcribe", { method: "POST", headers: { "Content-Type": audio.type || "audio/webm", "X-Gemini-Token": sttToken, "X-Gemini-Audio-Consent": "send-this-audio" }, body: audio, signal: request.controller.signal });
    const value = await readReply(response);
    ownedAudio.add(value.id);
    if (sttRequest !== request) { dropAudio([value.id]); return; }
    const usable = value.speech_text_available !== false && typeof value.text === "string" && value.text.trim();
    transcription = usable ? { id: value.id, text: value.text || "" } : null; $("query").value = value.text || ""; sizeBox();
    $("status").textContent = (!usable || value.recognition_review?.needs_extra_review) ? (value.message || "Яриа тод сонсогдсонгүй. Дахин хэлнэ үү.") : "Таньсан үгээ шалгаад «Асуух» дарна уу.";
    if (usable) $("query").focus();
  } catch (error) { if (error.code === "daily_limit_reached") dayLimit.stt = true; if (sttRequest === request) $("status").textContent = error.message; }
  finally { clearTimeout(request.timer); if (sttRequest === request) { sttRequest = null; voiceBusy = false; refresh(); } loadStt().catch(() => {}); }
}
$("micStart").addEventListener("click", async () => {
  cancelStt(); stopSpeech(); clearCapture(); transcription = null; $("query").value = ""; sizeBox();
  const epoch = ++mic.epoch; mic.starting = true; refresh(); $("status").className = "status"; $("status").textContent = "Хөтчид микрофон ашиглах зөвшөөрөл өгнө үү…";
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: { ideal: true }, noiseSuppression: { ideal: true }, autoGainControl: { ideal: true } }, video: false });
    if (epoch !== mic.epoch) { stream.getTracks().forEach(track => track.stop()); return; }
    mic.stream = stream;
    const mime = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"].find(type => MediaRecorder.isTypeSupported(type));
    const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : {}); mic.recorder = recorder; const chunks = [];
    recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
    recorder.onerror = () => { stopMic(true); $("status").className = "status"; $("status").textContent = "Микрофоны бичлэг амжилтгүй боллоо. Асуултаа бичиж илгээнэ үү."; };
    recorder.onstop = () => {
      stream.getTracks().forEach(track => track.stop()); if (mic.recorder === recorder) mic.recorder = null; $("status").className = "status";
      if (epoch !== mic.epoch) { refresh(); return; }
      recorded = new Blob(chunks, { type: recorder.mimeType || mime || "audio/webm" }); recordedURL = URL.createObjectURL(recorded); $("capturePlayer").src = recordedURL; $("capture").hidden = false; recognise();
    };
    recorder.start(); mic.starting = false; mic.timer = setTimeout(() => stopMic(), 20000);
    $("status").className = "status recording"; $("status").textContent = "● Бичиж байна… Асуултаа хэлээд «Дуусгах» дарна уу (20 секундэд өөрөө зогсоно)."; refresh();
  } catch (error) { if (epoch === mic.epoch) { stopMic(true); $("status").className = "status"; $("status").textContent = "Микрофон нээгдсэнгүй: " + error.message; } }
});
$("micStop").addEventListener("click", () => stopMic());
$("removeCapture").addEventListener("click", () => { cancelStt(); clearCapture(); transcription = null; $("status").textContent = ""; refresh(); });

// ---- settings --------------------------------------------------------------------------------
$("openSettings").addEventListener("click", () => { showSttState(); $("settings").showModal(); });
$("closeSettings").addEventListener("click", () => $("settings").close());
$("saveKey").addEventListener("click", async () => {
  const key = $("apiKey").value; $("apiKey").value = "";
  try {
    if (!sttToken) await loadStt();
    const response = await fetch("/api/voice/gemini/configure", { method: "POST", headers: { "Content-Type": "application/json", "X-Gemini-Token": sttToken }, body: JSON.stringify({ api_key: key, free_tier_confirmed: $("freeTier").checked, data_terms_confirmed: $("terms").checked, max_attempts: 0, remember: true, continuous_use: true }) });
    const value = await readReply(response);
    voice.gemini = value; showSttState(); refresh();
  } catch (error) { $("sttState").textContent = error.message; }
});
$("clearKey").addEventListener("click", async () => {
  try {
    if (!sttToken) await loadStt();
    const response = await fetch("/api/voice/gemini/clear", { method: "POST", headers: { "Content-Type": "application/json", "X-Gemini-Token": sttToken }, body: "{}" });
    const value = await readReply(response);
    voice.gemini = value; showSttState(); refresh();
  } catch (error) { $("sttState").textContent = error.message; }
});

// ---- controls --------------------------------------------------------------------------------
function refresh() {
  const recording = mic.recorder?.state === "recording", active = mic.starting || recording, busy = voiceBusy || active || asking;
  $("micStart").hidden = recording || !offered("voice"); $("micStop").hidden = !recording;
  $("micStart").disabled = !sttReady() || dayLimit.stt || busy || !navigator.mediaDevices?.getUserMedia || !window.MediaRecorder;
  $("micStart").title = sttReady() ? "Микрофоноор асуух" : "Дуу таних үйлчилгээ бэлэн биш (Тохиргоо)";
  $("micNotice").hidden = !sttReady() || !offered("voice");
  $("query").disabled = voiceBusy || active;
  $("send").disabled = busy || !$("query").value.trim();
  document.querySelectorAll("[data-example],[data-pick]").forEach(button => { button.disabled = busy; });
  document.querySelectorAll(".listen").forEach(button => { button.disabled = !voice.tts_ready || dayLimit.tts || busy; button.title = voice.tts_ready ? "Хариултыг дуугаар сонсох" : "Дуугаар унших үйлчилгээ бэлэн биш"; });
}
$("newChat").addEventListener("click", () => {
  ++askGeneration; asking = false; cancelStt(); stopMic(true); stopSpeech(); clearCapture();
  const ids = [...ownedClarifications]; pendingClarification = null; showFollowupBar(); dropClarifications(ids); dropAudio([...ownedAudio]);
  transcription = null; turns.length = 0; $("messages").replaceChildren(); $("query").value = ""; showStart(true); hidePersonalWarning(); warnedText = null; $("status").className = "status"; $("status").textContent = ""; refresh(); $("query").focus();
});
// 2026-12-09 (website report 3.4-2, 3.4-7): what the public profile does not offer is not shown at all.
function applyProfile() {
  if (!profile) return;
  $("keyBox").hidden = true; $("keyBox").open = false;
  if (!offered("knowledge_panel")) { $("knowledge").hidden = true; $("toggleTree").hidden = true; }
  if (!offered("dataset_tab")) { $("kTabData").hidden = true; $("kData").hidden = true; }
  if (!offered("voice")) { $("sttState").closest("p").hidden = true; $("micNotice").hidden = true; }
  if (!offered("listen")) { $("voice").closest("label").hidden = true; $("speed").closest("label").hidden = true; }
  if (!offered("voice") && !offered("listen")) $("openSettings").hidden = true;
}
// Website report 3.4-12: the date the school's website was copied, from /api/status.
function showUpdated(date) {
  if (typeof date !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return;
  $("updated").textContent = "Мэдээллийг шинэчилсэн: " + date; $("updated").hidden = false;
}
window.addEventListener("pagehide", () => {
  cancelStt(); stopMic(true);
  if (ownedClarifications.size) fetch("/api/conversation/reset", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ clarification_ids: [...ownedClarifications] }), keepalive: true }).catch(() => {});
  if (ownedAudio.size) fetch("/api/voice/reset", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids: [...ownedAudio].slice(0, 100) }), keepalive: true }).catch(() => {});
});
(async () => {
  try {
    const status = await api("/api/status"); voice = { ...(status.voice || {}), gemini: voice.gemini || status.voice?.gemini };
    profile = status.public?.enabled === true ? status.public : null; applyProfile();
    if (status.question_log?.enabled === true) questionLog = { ...status.question_log, feedback: status.feedback?.enabled === true };
    // Once the school has its own account the speech key is changed behind the sign-in only (12/26).
    if (status.key_box === false) { $("keyBox").hidden = true; $("keyBox").open = false; }
    $("readerNotice").hidden = status.reader?.enabled !== true;
    showUpdated(status.content_updated); showLogLine(); showFollowupBar();
    // A public page has no staff door, so it asks nothing.
    doors = status.staff_page === true;
    if (!doors) $("toEntry").removeAttribute("title"); else $("toEntry").classList.add("leads");
    if (doors && entered() && !history.state) history.replaceState({ talk: true }, "");
    if (doors && !entered()) showEntry(); else showChat();
  }
  catch (error) { showChat(); $("status").textContent = "Сервертэй холбогдож чадсангүй: " + error.message; }
  if (offered("knowledge_panel")) loadKnowledge();
  if (offered("voice")) { try { await loadStt(); } catch {} }
  refresh(); if ($("entry").hidden) $("query").focus();
  // A link may carry a first question: http://127.0.0.1:8780/?q=Номын сан хаана байдаг вэ?
  const first = new URLSearchParams(location.search).get("q");
  // 12/25: it waits in the box for the visitor to send; a link from elsewhere does not ask in their name.
  if (first && first.trim() && !$("query").value) { showChat(); $("query").value = first.trim().slice(0, 1000); sizeBox(); refresh(); $("query").focus(); }
})();
