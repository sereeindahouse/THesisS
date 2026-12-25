"use strict";
// The staff page (admin_site.py). Four sections: questions, tables, own answers, earlier versions. Every text is put in
// as text, never as HTML. A change is published at once; «Өмнөх хувилбар» takes it back.
const $ = id => document.getElementById(id);
const TABS = [["questions", "Асуултууд"], ["tables", "Мэдээлэл засах"], ["answers", "Өөрсдийн хариулт"], ["versions", "Өмнөх хувилбар"]];
const TABLES = [["staff", "Ажилтан"], ["offices", "Алба, үйлчилгээ"], ["rooms", "Өрөө"], ["classes", "Анги"], ["timetable", "Хичээлийн хуваарь"]];
const SHOWN = 200;
let token = null, tab = "questions", table = "staff", draft = null;

function el(tag, text, cls) { const node = document.createElement(tag); if (text !== undefined && text !== null) node.textContent = text; if (cls) node.className = cls; return node; }
function button(text, cls, act) { const node = el("button", text, cls); node.type = "button"; node.addEventListener("click", act); return node; }
function say(text, bad) { const box = $("say"); box.hidden = !text; box.textContent = text || ""; box.className = bad ? "say bad" : "say"; if (text) box.scrollIntoView({ block: "nearest" }); }
async function call(path, body) {
  const options = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", ...(token ? { "X-Admin-Token": token } : {}) }, body: JSON.stringify(body) };
  const reply = await fetch("/api/admin/" + path, options);
  const value = await reply.json().catch(() => ({}));
  if (!reply.ok) { const error = new Error(value.error || "Хүсэлт биелсэнгүй."); error.status = reply.status; throw error; }
  return value;
}
async function tried(work, good) {
  // One change at a time; the reason for a refusal is shown in the server's own plain words.
  for (const node of document.querySelectorAll("button")) node.disabled = true;
  try { const value = await work(); say(good || ""); return value; }
  catch (error) { say(error.message, true); if (error.status === 401) { token = null; start(); } return null; }
  finally { for (const node of document.querySelectorAll("button")) node.disabled = false; }
}
function field(name, title, value, { type = "text", required = false, area = false, hint = "" } = {}) {
  const label = el("label", title + (required ? " *" : "")), input = el(area ? "textarea" : "input");
  if (!area) input.type = type;
  input.name = name; input.value = value || ""; input.required = required; if (hint) input.placeholder = hint;
  label.append(input); return label;
}
function values(form) { return Object.fromEntries([...form.elements].filter(one => one.name).map(one => [one.name, one.value.trim()])); }
function form(cls, fields, submitText, act, extra = []) {
  const box = el("form", undefined, cls), grid = el("div", undefined, "fields"), row = el("div", undefined, "row"), go = el("button", submitText, "main");
  go.type = "submit"; grid.append(...fields); row.append(go, ...extra); box.append(grid, row);
  box.addEventListener("submit", event => { event.preventDefault(); act(values(box)); });
  return box;
}
function twice(text, act) {
  // A delete asks once more on the same button; no browser dialog.
  let armed = false;
  const node = button(text, "ghost danger", () => { if (armed) return act(); armed = true; node.textContent = "Үнэхээр " + text.toLowerCase() + " уу?"; setTimeout(() => { armed = false; node.textContent = text; }, 4000); });
  return node;
}
function sheet(titles, rows) {
  const wrap = el("div", undefined, "wide"), body = el("table"), head = el("tr");
  for (const title of titles) head.append(el("th", title, ["Удаа", "Тоо"].includes(title) || (title === "Асуулт" && titles[0] === "Өдөр") ? "n" : ""));
  const top = el("thead"), rest = el("tbody"); top.append(head); rest.append(...rows); body.append(top, rest); wrap.append(body); return wrap;
}
function line(cells) { const row = el("tr"); for (const cell of cells) { const td = el("td"); if (cell instanceof Node) { td.append(cell); td.className = "do"; } else { td.textContent = cell ?? ""; if (typeof cell === "number") td.className = "n"; } row.append(td); } return row; }
function week(name) {
  // "2026-W52" is shown as the Monday that week starts on.
  const [, year, number] = /^(\d{4})-W(\d{2})$/.exec(name || "") || []; if (!year) return name || "";
  const day = new Date(Date.UTC(+year, 0, 4)); day.setUTCDate(day.getUTCDate() - (day.getUTCDay() || 7) + 1 + 7 * (number - 1));
  return (day.getUTCMonth() + 1) + "/" + day.getUTCDate() + "-ний долоо хоног";
}
function group(...nodes) { const box = el("span", undefined, "row"); box.append(...nodes); return box; }

// ---- sign in ----
async function start() {
  let state;
  try { state = await call("state"); } catch (error) { say(error.message, true); return; }
  token = state.token; $("tabs").hidden = $("out").hidden = !state.signed_in; $("who").textContent = state.email || "Сургуулийн ажилтанд";
  if (state.signed_in) return open(tab);
  const fields = [field("email", "Сургуулийн имэйл", "", { type: "email", required: true, hint: "ner@nmct.edu.mn" }), field("password", "Нууц үг", "", { type: "password", required: true })];
  const box = el("div", undefined, "card sign");
  if (state.ready) box.append(el("h1", "Нэвтрэх"), form("", fields, "Нэвтрэх", sent => enter("login", sent)));
  else {
    fields.push(field("again", "Нууц үгээ давтана уу", "", { type: "password", required: true }));
    box.append(el("h1", "Анхны бүртгэл"), el("p", "Нууц үг " + state.min_password + "-аас дээш тэмдэгттэй байна. Нууц үгийг хэнд ч дамжуулахгүй; энэ компьютерт шифрлэж хадгална.", "quiet"), form("", fields, "Бүртгэх", sent => enter("setup", sent)));
  }
  $("page").replaceChildren(box);
}
async function enter(path, sent) { if (await tried(() => call(path, sent))) start(); }
$("out").addEventListener("click", async () => { await tried(() => call("logout", {})); token = null; start(); });

// ---- sections ----
function open(name) {
  tab = name; say("");
  $("tabs").replaceChildren(...TABS.map(([key, title]) => { const node = button(title, "", () => open(key)); node.setAttribute("role", "tab"); node.setAttribute("aria-selected", String(key === tab)); return node; }));
  return { questions, tables, answers, versions }[name]();
}
async function questions(value) {
  value = value || await tried(() => call("overview")); if (!value) return;
  const page = $("page"); page.replaceChildren(el("h1", "Хариулж чадаагүй асуултууд"));
  if (value.damaged) {
    page.append(el("p", "Сүүлд хадгалсан хувилбарыг уншиж чадсангүй. Одоо сургуулийн эх файлаар хариулж байна. «Өмнөх хувилбар» хэсгээс сүүлийн хувилбарыг буцаана уу.", "card"));
  } else if (value.newer_import) {
    const card = el("div", undefined, "card");
    card.append(el("p", "Сургуулийн шинэ файл орсон тул өмнөх засвар хэрэгжихгүй байна. Шинэ файлд байхгүй бол «Мэдээлэл засах» хэсэгт дахин оруулна уу."));
    for (const note of value.old_edits) card.append(el("p", "• " + note));
    if (value.old_edits.length) card.append(button("Шалгасан", "ghost", () => tried(() => call("import/checked", {}), "Хадгаллаа.").then(next => next && questions(next))));
    page.append(card);
  }
  if (!value.keeping) {
    page.append(el("p", "Хариулаагүй асуултыг одоо хадгалахгүй байна. Асаавал зөвхөн асуултын үг, долоо хоног хадгалагдана: нэр, IP хаяг, утас хадгалахгүй, утасны дугаар, имэйлийг дарж бичнэ" + (value.days ? ", " + value.days + " хоногийн дараа устгана" : "") + ". Зочинд хуудсан дээр мэдэгдэнэ. Сургуулийн зөвшөөрөлтэй үед асаана уу."));
    const on = button("Асуулт хадгалахыг асаах", "main", () => tried(() => call("questions/keep", { on: true })).then(next => next && questions(next)));
    page.append(value.counting ? on : el("p", "Асуултын тоолол унтраалттай байна.", "quiet"));
  } else {
    page.append(el("p", "Олон давтагдсан нь эхэндээ. Хариултыг нь мэдэж байвал «Хариулт бичих», хүснэгтэд дутуу байвал «Хүснэгт засах» дарна уу.", "quiet"));
    if (!value.waiting.length) page.append(el("p", "Хүлээгдэж буй асуулт алга.", "card"));
    else page.append(sheet(["Асуулт", "Удаа", "Сүүлд", ""], value.waiting.map(one => line([one.question + (one.flagged ? " (зочин «буруу» гэж тэмдэглэсэн)" : ""), one.n, week(one.week), group(
      button("Хариулт бичих", "ghost", () => { draft = { question: one.wordings.slice(0, 12).join("\n"), wordings: one.wordings }; open("answers"); }),
      button("Хүснэгт засах", "ghost", () => open("tables")),
      twice("Хасах", () => tried(() => call("questions/remove", { wordings: one.wordings })).then(next => next && questions(next))))]))));
    page.append(el("p"), twice("Хадгалахыг унтрааж, бүгдийг устгах", () => tried(() => call("questions/keep", { on: false })).then(next => next && questions(next))));
  }
  if (value.counting) {
    page.append(el("h2", "Асуултын тоо"), sheet(["Хариултын төрөл", "Тоо"], value.kinds.map(([title, n]) => line([title, n]))));
    if (value.by_day.length) page.append(el("h2", "Сүүлийн өдрүүд"), sheet(["Өдөр", "Асуулт"], value.by_day.map(([day, n]) => line([day, n]))));
    page.append(el("p", "Зочны үнэлгээ: тус болсон " + value.votes.helped + ", тус болоогүй " + value.votes.not_helped + ".", "quiet"));
  }
}
async function tables(value, { index = null, words = "" } = {}) {
  value = value || await tried(() => call("table/" + table)); if (!value) return;
  const page = $("page"), columns = value.columns, again = (next, more) => next && tables(next, more);
  page.replaceChildren(el("h1", "Мэдээлэл засах"), el("p", "Хадгалмагц туслах шинэ мэдээллээр хариулна. Буруу зассан бол «Өмнөх хувилбар»-аас буцаана.", "quiet"));
  const pick = el("select", undefined, "pick"); pick.setAttribute("aria-label", "Хүснэгт");
  for (const [key, title] of [...TABLES, ["hours", "Сургуулийн цаг"]]) { const option = el("option", title); option.value = key; option.selected = key === table; pick.append(option); }
  pick.onchange = () => { if (pick.value === "hours") return hours(pick); table = pick.value; tables(); };
  const find = el("input", undefined, "find"); find.type = "search"; find.placeholder = "Хайх: нэр, өрөө, анги…"; find.value = words; find.setAttribute("aria-label", "Хайх");
  const bar = el("div", undefined, "row"), place = el("div"), list = el("div");
  bar.append(pick, find, button("Шинэ мөр", "main", () => edit(null))); page.append(bar, el("p"), place, list);
  function edit(at) {
    const row = at === null ? {} : value.rows[at];
    const box = el("div", undefined, "card"); box.append(el("h2", at === null ? "Шинэ мөр" : "Засах: " + row[columns[0][0]]));
    box.append(form("", columns.map(([name, title]) => field(name, title, row[name], { required: value.required.includes(name) })), "Хадгалах", sent =>
      tried(() => call("table", { table, action: at === null ? "add" : "edit", version: value.version, ...(at === null ? {} : { index: at }), row: sent }), "Хадгаллаа. Туслах одоо шинэ мэдээллээр хариулна.").then(next => again(next, { words: find.value })),
      [button("Болих", "ghost", () => place.replaceChildren())]));
    place.replaceChildren(box); box.querySelector("input").focus(); box.scrollIntoView({ block: "nearest" });
  }
  function show() {
    const wanted = find.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const rows = value.rows.map((row, at) => [row, at]).filter(([row]) => { const text = Object.values(row).join(" ").toLowerCase(); return wanted.every(word => text.includes(word)); });
    list.replaceChildren(sheet([...columns.map(one => one[1]), ""], rows.slice(0, SHOWN).map(([row, at]) => line([...columns.map(([name]) => String(row[name] ?? "")), group(
      button("Засах", "ghost", () => edit(at)),
      twice("Устгах", () => tried(() => call("table", { table, action: "delete", version: value.version, index: at }), "Устгалаа. Буцаах бол «Өмнөх хувилбар» хэсгийг нээнэ үү.").then(next => again(next, { words: find.value }))))]))),
      el("p", rows.length > SHOWN ? rows.length + " мөрөөс эхний " + SHOWN + "-г харуулав. Хайж нарийсгана уу." : rows.length + " мөр", "quiet"));
  }
  find.addEventListener("input", show); show(); if (index !== null) edit(index);
}
async function hours(pick) {
  const value = await tried(() => call("hours")); if (!value) return;
  const page = $("page"), bar = el("div", undefined, "row"); bar.append(pick); pick.value = "hours";
  pick.onchange = () => { if (pick.value !== "hours") { table = pick.value; tables(); } };      // one element, saved twice: one reader
  const box = el("div", undefined, "card");
  box.append(form("", [field("school_hours", "Сургуулийн ажлын цаг", value.school_hours, { required: true, hint: "08:00–17:00" }), field("lunch_break", "Цайны цаг", value.lunch_break, { required: true, hint: "12:40–13:20" })], "Хадгалах",
    sent => tried(() => call("hours", { ...sent, version: value.version }), "Хадгаллаа.").then(next => next && hours(pick))));
  page.replaceChildren(el("h1", "Мэдээлэл засах"), bar, el("p"), box);
}
async function answers(value) {
  value = value || await tried(() => call("answers")); if (!value) return;
  const page = $("page");
  page.replaceChildren(el("h1", "Өөрсдийн хариулт"), el("p", "Энд бичсэн асуултыг яг тэр үгээр асуухад туслах таны хариултыг эхэнд нь өгнө. Нэг асуултыг өөр үгээр асуудаг бол мөр тус бүрд нэгийг бичнэ үү.", "quiet"));
  const place = el("div"); page.append(place);
  function edit(entry, number) {
    const box = el("div", undefined, "card"), wordings = number === null ? draft?.wordings : undefined; box.append(el("h2", number !== null ? "Хариулт засах" : "Шинэ хариулт"));
    box.append(form("", [field("question", "Асуулт (мөр бүрд нэг)", entry.question, { required: true, area: true }), field("answer", "Хариулт", entry.answer, { required: true, area: true }), field("source", "Эх сурвалж", entry.source, { required: true, hint: "Жишээ нь: Сургалтын алба, 2026.12.24" }), field("until", "Хүчинтэй сүүлийн өдөр (заавал биш)", entry.until, { type: "date" })], "Хадгалах", async sent => {
      const next = await tried(() => call("answer", { action: "save", version: value.version, ...(number !== null ? { number } : {}), ...sent }), "Хадгаллаа.");
      if (!next) return;
      // Only the wordings this answer was saved for leave the waiting list; one the staff took out of the box still waits.
      const saved = new Set(sent.question.split("\n").map(line => line.trim().split(/\s+/).join(" ")));
      const answered = (wordings || []).filter(one => saved.has(one.trim().split(/\s+/).join(" ")));
      if (answered.length) await call("questions/remove", { wordings: answered }).catch(() => {});
      draft = null; answers(next);
    }, number !== null || wordings ? [button("Болих", "ghost", () => { draft = null; edit({}, null); })] : []));
    place.replaceChildren(box);
  }
  edit(draft || {}, null);
  if (value.answers.length) page.append(sheet(["Асуулт", "Хариулт", "Эх сурвалж", "Хүртэл", ""], value.answers.map((one, number) => line([one.questions.join(" / "), one.answer, one.source, one.until || "", group(
    button("Засах", "ghost", () => { edit({ question: one.questions.join("\n"), answer: one.answer, source: one.source, until: one.until }, number); place.scrollIntoView({ block: "nearest" }); }),
    twice("Устгах", () => tried(() => call("answer", { action: "delete", version: value.version, number }), "Устгалаа.").then(next => next && answers(next))))]))));
}
async function versions(value) {
  value = value || await tried(() => call("versions")); if (!value) return;
  $("page").replaceChildren(el("h1", "Өмнөх хувилбар"), el("p", "Засвар бүр энд үлдэнэ. Аль нэгийг сонгож буцаахад туслах тэр үеийн мэдээллээр хариулна; бусад хувилбар устахгүй.", "quiet"),
    sheet(["Хэзээ", "Өөрчлөлт", "Хэн", ""], value.versions.map(one => line([one.at.replace("T", " ").slice(0, 16), one.note, one.by, one.active ? "Одоо хэрэглэж буй" : !one.usable ? "Өмнөх файлынх" : button("Буцаах", "ghost", () => tried(() => call("versions/back", { version: one.version }), "Буцаалаа.").then(next => next && versions(next)))]))));
}
start();
