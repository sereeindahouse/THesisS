"use strict";
// The staff page (admin_site.py), written again on 2026-12-26 for people who do not work with computers: it asks «Юу
// өөрчлөгдсөн бэ?», finds the person, room, office or class by name, and changes one thing at a time. Rooms, people, days
// and lesson hours are picked, not typed. A save says what changed, how the assistant answers now, and offers to take it back.
// Every text is put in as text, never as HTML.
const $ = id => document.getElementById(id);
const TABS = [["", "Мэдээлэл засах"], ["questions", "Хариулаагүй асуулт"], ["answers", "Бичсэн хариулт"], ["versions", "Өмнөх засвар"], ["settings", "Тохиргоо"]];
const KINDS = [["staff", "Хүн"], ["offices", "Алба, үйлчилгээ"], ["rooms", "Өрөө"], ["classes", "Анги"]];
const DAYS = ["даваа", "мягмар", "лхагва", "пүрэв", "баасан"];
const NEW = "\u0000new";
let token = null, data = null, saved = null, draft = null, looked = "";      // ``looked``: the last search, kept for «Буцах»

function el(tag, text, cls) { const node = document.createElement(tag); if (text !== undefined && text !== null) node.textContent = text; if (cls) node.className = cls; return node; }
function button(text, cls, act) { const node = el("button", text, cls); node.type = "button"; node.addEventListener("click", act); return node; }
function put(node, ...items) { node.append(...items.filter(one => one !== null && one !== undefined && one !== false)); return node; }
const big = text => text.charAt(0).toUpperCase() + text.slice(1);
const known = values => [...new Set(values.filter(Boolean))].sort((a, b) => a.localeCompare(b, "mn", { numeric: true }));
const rows = table => data.tables[table].rows;

async function call(path, body) {
  const options = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", ...(token ? { "X-Admin-Token": token } : {}) }, body: JSON.stringify(body) };
  let reply;
  try { reply = await fetch("/api/admin/" + path, options); }
  catch { throw new Error("Сервертэй холбогдож чадсангүй. Туслах асаалттай эсэхийг шалгаад дахин оролдоно уу."); }
  const value = await reply.json().catch(() => ({}));
  if (!reply.ok) { const error = new Error(value.error || "Хүсэлт биелсэнгүй. Дахин оролдоно уу."); error.status = reply.status; throw error; }
  return value;
}
// One change at a time. The reason for a refusal appears where the person is working, and what they typed stays.
let working = false;
async function tried(place, work) {
  if (working) return null;
  working = true;
  const buttons = [...document.querySelectorAll("main button, nav button")].filter(node => !node.disabled);
  for (const node of buttons) node.disabled = true;
  for (const old of place?.querySelectorAll(".wrong") || []) old.remove();
  const wait = el("p", "Түр хүлээнэ үү…", "quiet"), slow = setTimeout(() => place?.append(wait), 300);
  try { return await work(); }
  catch (error) {
    // Signed out meanwhile (half an hour away): the password is asked above the page and what was typed stays. At the
    // sign-in itself 401 is a wrong password, said below.
    if (error.status === 401 && data && !place?.classList.contains("again")) { signInAgain(); return null; }
    const said = el("p", error.message, "wrong"); said.setAttribute("role", "alert");
    // Beside the button that was pressed; an address that was refused gets the cursor.
    const bar = place?.querySelector("form > .row:last-child"); if (bar) bar.before(said); else place?.prepend(said);
    said.scrollIntoView({ block: "nearest" }); if (bar && /имэйл/i.test(error.message)) place.querySelector("input[name=email]")?.focus({ preventScroll: true });
    return null;
  } finally { clearTimeout(slow); wait.remove(); working = false; for (const node of buttons) node.disabled = false; }
}

function signInAgain() {
  const page = $("page"); if (page.querySelector(":scope > .again")) return;
  const box = el("section", undefined, "panel again"), typed = Boolean(page.querySelector("form"));
  put(box, el("h2", "Дахин нэвтэрнэ үү"), el("p", "Удаан ашиглаагүй тул гарсан байна." + (typed ? " Доор бичсэн зүйл тань хэвээр байгаа." : "")));
  const sheet = form([field("email", "Сургуулийн имэйл", $("who").textContent, { type: "email" }), field("password", "Нууц үг", "", { type: "password" })], "Нэвтрэх", async sent => {
    const state = await tried(box, async () => { await call("login", sent); return call("state"); }); if (!state) return;
    token = state.token; box.remove();
    if (typed) { const note = el("p", "Нэвтэрлээ. Одоо «Хадгалах» товчоо дахин дарна уу."); note.setAttribute("role", "status"); page.prepend(note); } else if (await tried(page, refresh)) route();
  });
  sheet.elements.password.autocomplete = "current-password"; box.append(sheet); page.prepend(box); window.scrollTo(0, 0); sheet.elements.password.focus({ preventScroll: true });
}
// Typing counts as being here: the server is told at most every five minutes.
let told = Date.now();
$("page").addEventListener("input", () => { if (data && Date.now() - told > 300000) { told = Date.now(); call("state").catch(() => {}); } });

// ---- fields ----------------------------------------------------------------------------------
function field(name, title, value, { hint = "", type = "text", area = false, list = null, required = false } = {}) {
  const box = el("label", undefined, "field"), input = el(area ? "textarea" : "input");
  if (!area) input.type = type;
  input.name = name; input.value = value || ""; input.required = required;
  put(box, el("span", title), hint && el("small", hint), input);
  if (list) { const known = el("datalist"); known.id = "list-" + name; for (const one of list) { const option = el("option"); option.value = one; known.append(option); } input.setAttribute("list", known.id); box.append(known); }
  return box;
}
// ``options``: [value, words]. ``other`` lets a value that is not on the list be written in a box under it.
function choice(name, title, value, options, { hint = "", empty = null, other = null } = {}) {
  const box = el("label", undefined, "field"), select = el("select"); select.name = name;
  const add = (key, words) => { const option = el("option", words); option.value = key; select.append(option); };
  // Nothing is chosen for the person: an unset field says so, and is asked for before saving.
  if (empty !== null || !value) add("", empty ?? "Сонгоно уу");
  if (value && !options.some(one => one[0] === value)) add(value, value);
  for (const [key, words] of options) add(key, words);
  if (other) add(NEW, other);
  select.value = value || "";
  put(box, el("span", title), hint && el("small", hint), select);
  if (other) {
    const typed = el("input"); typed.type = "text"; typed.name = name + NEW; typed.hidden = true; typed.setAttribute("aria-label", title + ": шинээр бичих"); box.append(typed);
    select.addEventListener("change", () => { typed.hidden = select.value !== NEW; if (!typed.hidden) typed.focus(); });
  }
  return box;
}
function values(form) {
  const found = {};
  for (const one of form.elements) {
    if (!one.name || one.name.endsWith(NEW)) continue;
    found[one.name] = one.type === "checkbox" ? one.checked : one.value === NEW ? form.elements[one.name + NEW].value.trim() : one.value.trim();
  }
  return found;
}
function roomOptions() { return known(rows("rooms").map(one => one.name)).map(name => { const room = rows("rooms").find(one => one.name === name); return [name, name + " · " + floorText(room.floor) + (room.purpose ? " · " + room.purpose : "")]; }); }
function floorText(floor) { return floor === "-1" ? "хонгил" : floor + "-р давхар"; }
// «8», «8:30», «8.30», «0830» are all understood; the server gets 08:30.
function clock(text) {
  const found = /^(\d{1,2})(?:[:.\s]?(\d{2}))?$/.exec(text.trim());
  return found && +found[1] < 24 && +(found[2] || 0) < 60 ? found[1].padStart(2, "0") + ":" + (found[2] || "00") : text.trim();
}
function between(name, title, value) {
  const box = el("div", undefined, "row"), [from = "", to = ""] = (value || "").split(/[–-]/);
  const first = field(name + "_from", title + ": эхлэх", from, { hint: "Жишээ нь 08:00" }), last = field(name + "_to", "Дуусах", to, { hint: "Жишээ нь 17:00" });
  first.style.width = last.style.width = "200px"; return put(box, first, last);
}
const joined = (sent, name) => sent[name + "_from"] || sent[name + "_to"] ? clock(sent[name + "_from"]) + "–" + clock(sent[name + "_to"]) : "";

// The right control for one column of one table.
function control(table, name, title, value) {
  if (name === "room") return choice(name, title, value, roomOptions(), { empty: table === "staff" ? "Өрөөгүй" : null, hint: table === "timetable" ? "" : "Жагсаалтад байхгүй бол эхлээд өрөөг нэмнэ үү." });
  if (name === "teacher") return choice(name, title, value, known(rows("staff").map(one => one.name)).map(one => [one, one]), { empty: table === "classes" ? "Тодорхойгүй" : null });
  if (name === "department") return choice(name, title, value, known([...rows("staff"), ...rows("rooms"), ...rows("classes")].map(one => one.department)).map(one => [one, one]), { empty: table === "staff" ? null : "Хамаарахгүй", other: "Жагсаалтад алга, шинээр бичих" });
  if (name === "floor") return choice(name, title, value, known(rows("rooms").map(one => one.floor)).sort((a, b) => a - b).map(one => [one, floorText(one)]), { other: "Өөр давхар (тоогоор)" });
  if (name === "course") return choice(name, title, value, ["1", "2", "3", "4", "5"].map(one => [one, one + "-р курс"]));
  if (name === "day") return choice(name, title, value, DAYS.map(one => [one, big(one)]));
  if (name === "time") return choice(name, title, value, known(rows("timetable").map(one => one.time)).map(one => [one, one.replace("-", "–")]), { other: "Өөр цаг (жишээ нь 08:00-09:30)" });
  if (table === "offices" && name === "office_hours") return between(name, title, value);
  if (name === "email") return field(name, title, value, { hint: "Зөвхөн сургуулийн имэйл: …@nmct.edu.mn" });
  if (name === "role" || name === "subject" || name === "purpose") return field(name, title, value, { list: known(rows(table).map(one => one[name])) });
  if (table === "staff" && name === "name") return field(name, title, value, { hint: "Жишээ нь А.Сарнай" });
  if (table === "staff" && name === "office_hours") return field(name, title, value, { hint: "Оюутан, эцэг эхтэй уулзах цаг" });
  return field(name, title, value);
}
function columnsOf(table) { return data.tables[table].columns; }
function sentRow(table, sent) { return Object.fromEntries(columnsOf(table).map(([name]) => [name, name + "_from" in sent ? joined(sent, name) : sent[name] ?? ""])); }
// What was left out is said beside its own box, and the first one gets the cursor.
function complete(box, sent, must) {
  for (const old of box.querySelectorAll(".field > .short")) old.remove();
  const left = must.filter(name => !sent[name]);
  for (const name of left) { const input = box.elements[name]; if (input) input.closest(".field").append(el("small", "Үүнийг бөглөнө үү.", "short")); }
  const first = left.length && box.elements[left[0]]; if (first) { first.focus(); first.scrollIntoView({ block: "center" }); }
  return !left.length;
}
function form(fields, submitText, act, cancel) {
  const box = el("form"), go = el("button", submitText, "go"), bar = el("div", undefined, "row"); go.type = "submit"; box.noValidate = true;
  put(bar, go, cancel && button("Болих", "plain", cancel)); put(box, ...fields, bar);
  box.addEventListener("submit", event => { event.preventDefault(); act(values(box), box); });
  return box;
}
function confirmed(place, question, yes, act) {
  // Only a removal asks first, naming what goes; every other change can simply be taken back.
  const box = el("div", undefined, "ask"), from = document.activeElement; box.setAttribute("role", "group");
  put(box, el("p", question), put(el("div", undefined, "row"), button(yes, "go remove", () => act(box)), button("Үгүй, үлдээх", "plain", () => { box.remove(); from?.focus(); })));
  place.querySelector(":scope > .ask")?.remove(); place.append(box); box.querySelector(".plain").focus(); box.scrollIntoView({ block: "nearest" });
}

// ---- saving ----------------------------------------------------------------------------------
async function refresh() { data = await call("all"); return data; }
// ``send`` posts the change; ``question`` is what a visitor would ask about it, answered by the assistant itself.
// ``words``: a sentence, or the changed facts as [title, old, new]. ``more``: whose they are, the heading, and what a
// visitor would have asked before the change (for «Буцааж»).
async function save(place, send, words, question, then, more = {}) {
  const before = data.version, undoable = data.usable, was = location.hash;
  const done = await tried(place, async () => { await send(); await refresh(); return true; });
  if (!done) return;
  saved = { ...more, words, question, was, ...(undoable ? { undo: before } : {}), version: data.version };
  // The page shown next takes the place of the form: «Буцах» never leads to an old name or an empty form again.
  history.replaceState(null, "", then ? "#" + then : location.pathname); route();
}
function savedBox() {
  if (!saved) return null;
  const mine = saved, box = el("section", undefined, "saved"); saved = null; box.setAttribute("role", "status");
  put(box, el("h2", mine.title || "Хадгаллаа"), mine.whose && el("p", mine.whose, "whose"), ...(Array.isArray(mine.words) ? mine.words.map(([title, old, now]) => put(el("p", undefined, "changed"), el("span", title), el("s", old || "хоосон"), document.createTextNode(" "), el("b", now || "хоосон"))) : [el("p", mine.words)]));
  const foot = put(el("div", undefined, "row"), button("Болсон", "go", () => go("")));
  if (mine.undo !== undefined) foot.append(button("Буцааж, хуучнаар нь болгох", "plain", async () => {
    const back = await tried(box, async () => { await call("versions/back", { version: mine.undo, instead_of: mine.version }); await refresh(); return true; });
    if (!back) return;
    if (mine.was !== undefined) history.replaceState(null, "", mine.was.startsWith("#add/") ? "#" + mine.was.slice(5) : mine.was || location.pathname);
    saved = { title: "Буцаалаа", words: "Өмнөх байдалд нь оруулсан.", question: mine.asked }; route();
  }));
  box.append(foot);
  if (mine.question) assistantSays(mine.question).then(text => { if (text) foot.before(put(el("div", undefined, "says"), el("b", "Зочин «" + mine.question + "» гэж асуувал туслах одоо ингэж хариулна:"), document.createTextNode(text))); });
  return box;
}
async function assistantSays(query) {
  try {
    const reply = await fetch("/api/route", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ query, no_log: true }) });
    if (!reply.ok) return "";
    const made = await reply.json();
    return (made.parts || [made]).map(one => one.answer || one.message || one.clarification?.question || "").filter(Boolean).join("\n\n");
  } catch { return ""; }
}
function visitorAsks(table, row) {
  if (table === "timetable") return row.group + " анги " + row.day + " гарагт ямар хичээлтэй вэ?";
  if (table === "rooms") return row.name + " тоот өрөө хаана байдаг вэ?";
  if (table === "classes") return row.group + " анги хаана байдаг вэ?";
  return row.name + " хаана байдаг вэ?";
}
const change = (table, action, more) => () => call("table", { table, action, version: data.version, ...more });

// ---- where we are: the address after #, so the browser's own «Back» works ----------------------
const keyOf = (table, row) => table === "offices" ? row.name + "@" + row.room : row[columnsOf(table)[0][0]];
function go(where) { if (location.hash === "#" + where || (!location.hash && !where)) route(); else { steps += 1; location.hash = where; } }
function route() {
  if (!token) return;
  const [name, ...rest] = decodeURIComponent(location.hash.slice(1)).split("/"), key = rest.join("/");
  const top = TABS.some(one => one[0] === name) ? name : "";
  $("tabs").replaceChildren(...TABS.map(([where, title]) => { const node = button(title, "", () => { looked = ""; go(where); }); if (where === top) node.setAttribute("aria-current", "page"); return node; }));
  const page = $("page"); page.replaceChildren(); document.body.classList.remove("wide"); put(page, savedBox());
  const views = { questions, answers, versions, settings, hours, timetable: () => key ? week(page, key) : classes(page), add: () => adding(page, key), remove: () => list(page, "staff", "Хэн ажлаас гарсан бэ?") };
  const made = views[name] ? views[name](page) : data.tables[name] ? (key ? record(page, name, key) : list(page, name)) : home(page);
  window.scrollTo(0, 0); return made;
}
const begun = {};       // what was typed into a «нэмэх» form, by table: going away to add the room first loses nothing
let steps = 0;          // pages opened from inside this one: «Буцах» then returns to where the person was, a search included
function heading(page, title, note, back) {
  put(page, back !== undefined && put(el("div"), button("Буцах", "link back", () => { if (steps > 0) { steps -= 2; history.back(); } else go(back); })), el("h1", title), note && el("p", note, "quiet"));
}

// ---- the first question --------------------------------------------------------------------------
function describe(table, row) {
  if (table === "staff") return [row.role, row.department, row.room && row.room + " тоот"].filter(Boolean).join(" · ");
  if (table === "offices") return [row.room + " тоот", row.office_hours].filter(Boolean).join(" · ");
  if (table === "rooms") return [floorText(row.floor), row.purpose, row.department].filter(Boolean).join(" · ");
  return [row.room + " тоот", row.teacher && "ангийн багш " + row.teacher].filter(Boolean).join(" · ");
}
function line(title, note, act) { const item = el("li"), node = button(undefined, "pick", act); put(node, el("b", title), note && el("small", note)); return put(item, node); }
function jobs(groups) { return put(el("div", undefined, "jobs"), ...groups.map(([title, work]) => put(el("section"), el("h2", title), put(el("ul", undefined, "lines"), ...work.map(one => line(...one)))))); }
function matches(table, words) {
  const wanted = words.toLowerCase().split(/\s+/).filter(Boolean);
  const first = columnsOf(table)[0][0], named = row => wanted.every(word => row[first].toLowerCase().includes(word));
  // Those whose own name fits come before those who only share a room or a department.
  return rows(table).filter(row => { const text = Object.values(row).join(" ").toLowerCase(); return wanted.every(word => text.includes(word)); }).sort((a, b) => named(b) - named(a));
}
function home(page) {
  heading(page, "Юу өөрчлөгдсөн бэ?", "Нэр, өрөөний дугаар, алба эсвэл ангиа бичээд сонгоно уу.");
  if (data.damaged || data.newer_import) page.append(button(data.damaged ? "Сүүлийн засвар ачаалагдсангүй. Энд дарж өмнөх засвараа сэргээнэ үү." : "Сургуулийн шинэ файл орсон. Өмнөх засвараа энд дарж шалгана уу.", "plain remove", () => go(data.damaged ? "versions" : "questions")));
  const box = el("label", undefined, "search"), find = el("input"); find.type = "search"; find.placeholder = "Жишээ нь: Сарнай, 406"; find.setAttribute("aria-label", "Нэр, өрөө, анги хайх"); find.autocomplete = "off"; box.append(find);
  const found = el("ul", undefined, "lines found"), tasks = el("div"); found.hidden = true; put(page, box, found, tasks);
  put(tasks, jobs([
    ["Хүн", [["Хүний өрөө, албан тушаал, имэйл солигдсон", "", () => go("staff")], ["Шинэ хүн ажилд орсон", "", () => go("add/staff")], ["Хүн ажлаас гарсан", "", () => go("remove")]]],
    ["Хичээл, анги", [["Хичээлийн хуваарь өөрчлөгдсөн", "", () => go("timetable")], ["Анги өөр өрөөнд шилжсэн, ангийн багш солигдсон", "", () => go("classes")]]],
    ["Байр, цаг", [["Албаны байршил, ажиллах цаг солигдсон", "", () => go("offices")], ["Өрөө нэмэгдсэн, зориулалт нь солигдсон", "", () => go("rooms")],
      ["Сургуулийн ажлын цаг, цайны цаг солигдсон", data.general.school_hours + ", цайны цаг " + data.general.lunch_break, () => go("hours")]]],
    ["Туслах", [["Туслахын мэдэхгүй зүйлд хариулт бичих", "", () => { draft = {}; go("answers"); }]]]]));
  const show = () => {
    const words = looked = find.value.trim(); tasks.hidden = Boolean(words); found.hidden = !words; found.replaceChildren(); if (!words) return;
    let any = false;
    for (const [table, title] of KINDS) {
      const hits = matches(table, words); if (!hits.length) continue; any = true;
      found.append(el("li", title, "kind"), ...hits.slice(0, 12).map(row => line(row[columnsOf(table)[0][0]], describe(table, row), () => go(table + "/" + encodeURIComponent(keyOf(table, row))))));
      if (hits.length > 12) found.append(el("li", "…мөн " + (hits.length - 12) + ". Дэлгэрүүлж бичвэл цөөрнө.", "kind"));
      if (table === "classes") found.append(...hits.slice(0, 3).map(row => line(row.group + " ангийн хичээлийн хуваарь", "", () => go("timetable/" + encodeURIComponent(row.group)))));
    }
    if (!any) found.append(el("li", "«" + words + "» олдсонгүй. Үсгийг нь шалгаад дахин бичнэ үү.", "kind"));
  };
  find.addEventListener("input", show); find.value = looked; show();
  find.focus({ preventScroll: true });
}
const TITLES = { staff: "Хэний мэдээлэл өөрчлөгдсөн бэ?", offices: "Аль алба вэ?", rooms: "Аль өрөө вэ?", classes: "Аль анги вэ?" };
const ADDS = { staff: "Шинэ хүн нэмэх", offices: "Шинэ алба нэмэх", rooms: "Шинэ өрөө нэмэх", classes: "Шинэ анги нэмэх" };
function list(page, table, title) {
  heading(page, title || TITLES[table], "", "");
  const box = el("label", undefined, "search"), find = el("input"), found = el("ul", undefined, "lines found"); find.type = "search"; find.placeholder = "Хайх"; find.setAttribute("aria-label", "Жагсаалтаас хайх"); find.autocomplete = "off"; box.append(find);
  put(page, box, title ? null : put(el("p"), button(ADDS[table], "link", () => go("add/" + table))), found);
  const show = () => { const hits = matches(table, find.value); found.replaceChildren(...hits.map(row => line(row[columnsOf(table)[0][0]], describe(table, row), () => go(table + "/" + encodeURIComponent(keyOf(table, row)))))); if (!hits.length) found.append(el("li", "Олдсонгүй.", "kind")); };
  find.addEventListener("input", show); show(); find.focus({ preventScroll: true });
}

// ---- one person, office, room or class: a line for each fact, «Солих» beside it --------------------
function record(page, table, key) {
  const index = rows(table).findIndex(row => keyOf(table, row) === key), row = rows(table)[index];
  if (!row) { heading(page, "Олдсонгүй", "Нэр нь солигдсон эсвэл жагсаалтаас хасагдсан байна.", table); return; }
  const columns = columnsOf(table), name = row[columns[0][0]], facts = el("dl", undefined, "facts");
  heading(page, name, "", table);
  const draw = open => facts.replaceChildren(...columns.map(([column, title]) => {
    const box = el("div");
    if (open !== column) {
      const value = row[column] ? (column === "floor" ? floorText(row[column]) : column === "course" ? row[column] + "-р курс" : row[column]) : "";
      const act = button(value ? "Солих" : "Нэмэх", "link", () => draw(column)); act.setAttribute("aria-label", title + ": " + act.textContent.toLowerCase());
      return put(box, el("dt", title), el("dd", value || "бичээгүй", value ? "" : "none"), act);
    }
    box.className = "open";
    box.append(form([control(table, column, title, row[column])], "Хадгалах", sent => {
      const next = { ...row, [column]: column + "_from" in sent ? joined(sent, column) : sent[column] };
      save(box, change(table, "edit", { index, row: next }), [[title, row[column], next[column]]], visitorAsks(table, next), table + "/" + encodeURIComponent(keyOf(table, next)), { whose: name, asked: visitorAsks(table, row) });
    }, () => draw(null)));
    setTimeout(() => { box.querySelector("input,select")?.focus({ preventScroll: true }); box.scrollIntoView({ block: "nearest" }); }, 0);
    return box;
  }));
  draw(null); page.append(facts);
  const foot = el("div", undefined, "foot");
  put(foot, put(el("div", undefined, "row"), table === "classes" && button("Хичээлийн хуваарийг засах", "plain", () => go("timetable/" + encodeURIComponent(name))),
    button("Жагсаалтаас хасах", "plain remove", () => confirmed(foot, "«" + name + "»-г жагсаалтаас хасах уу? Туслах энэ тухай хариулахаа болино.", "Тийм, хасах", place =>
      save(place, change(table, "delete", { index }), "«" + name + "» жагсаалтаас хасагдсан.", null, table, { title: "Хаслаа" })))));
  page.append(foot);
}
function adding(page, table) {
  if (!data.tables[table] || table === "timetable") return home(page);
  heading(page, ADDS[table], "Од (*) тэмдэгтэйг заавал бөглөнө. Бусдыг нь мэдэхгүй бол хоосон үлдээж болно.", table);
  const must = data.tables[table].required, box = el("div");
  box.append(form(columnsOf(table).map(([name, title]) => control(table, name, title + (must.includes(name) ? " *" : ""), "")), "Нэмэх", (sent, sheet) => {
    const row = sentRow(table, sent); if (!complete(sheet, row, must)) return;
    save(box, async () => { await change(table, "add", { row })(); begun[table] = null; }, "«" + row[columnsOf(table)[0][0]] + "» нэмэгдсэн.", visitorAsks(table, row), table + "/" + encodeURIComponent(keyOf(table, row)));
  }, () => { begun[table] = null; go(table); }));
  page.append(box);
  const sheet = box.querySelector("form");
  for (const [name, value] of Object.entries(begun[table] || {})) { const input = sheet.elements[name]; if (input) { input.value = value; input.dispatchEvent(new Event("change")); } }
  sheet.addEventListener("input", () => { begun[table] = Object.fromEntries([...sheet.elements].filter(one => one.name).map(one => [one.name, one.value])); });
}

// The school's own hours: the commonest lesson times that do not overlap. A lesson stands in the hour it begins in.
function periods(lessons) {
  const often = new Map(), found = []; for (const row of rows("timetable")) often.set(row.time, (often.get(row.time) || 0) + 1);
  const free = time => { const [from, to] = time.split("-"); return found.every(one => to <= one.from || from >= one.to); };
  const take = time => { const [from, to] = time.split("-"); if (free(time)) found.push({ from, to, time }); };
  const usual = [...often].sort((a, b) => b[1] - a[1]).map(one => one[0]);
  for (const time of usual) if (found.length < 4 || lessons.some(one => one.row.time === time)) take(time);
  for (const { row } of lessons) if (!found.some(one => row.time.slice(0, 5) >= one.from && row.time.slice(0, 5) < one.to)) found.push({ from: row.time.slice(0, 5), to: row.time.slice(6), time: row.time });
  return found.sort((a, b) => a.from.localeCompare(b.from));
}

// ---- the timetable, drawn as a week ----------------------------------------------------------------
function termNote() {
  const [from, to] = data.term || []; if (!to) return "";
  const short = day => +day.slice(5, 7) + "-р сарын " + +day.slice(8), over = to < data.today;
  return "Энэ бол " + from.slice(0, 4) + " оны " + short(from) + "-наас " + short(to) + " хүртэлх улирлын хуваарь." + (over ? " Улирал дууссан. Шинэ улирлын хуваарийг бүтнээр нь оруулах бол Excel файлаа систем хариуцсан хүнд өгнө үү." : "");
}
function classes(page) {
  heading(page, "Аль ангийн хуваарь вэ?", termNote(), "");
  const box = el("div", undefined, "classes");
  for (const course of known(rows("classes").map(one => one.course))) put(box, put(el("div"), el("span", course + "-р курс"), put(el("div", undefined, "row"), ...rows("classes").filter(one => one.course === course).map(one => button(one.group, "", () => go("timetable/" + encodeURIComponent(one.group)))))));
  page.append(box);
}
function week(page, group) {
  if (!rows("classes").some(one => one.group === group)) { heading(page, "Олдсонгүй", "Ийм анги жагсаалтад алга.", "timetable"); return; }
  heading(page, group + " ангийн хуваарь", "Өөрчлөх хичээлээ дарна уу. " + termNote(), "timetable");
  const place = el("div", undefined, "place"), grid = el("div", undefined, "week"), board = put(el("div", undefined, "board"), place, grid); document.body.classList.add("wide"); page.append(board);
  const lessons = rows("timetable").map((row, index) => ({ row, index })).filter(one => one.row.group === group);
  const same = (a, b) => ["day", "time", "subject", "teacher", "room"].every(name => a[name] === b[name]);
  const close = () => { place.replaceChildren(); board.classList.remove("editing"); grid.querySelector(".on")?.classList.remove("on"); };
  const here = "timetable/" + encodeURIComponent(group);
  function open(one, day, node, time = "08:00-09:30") {
    const from = node || document.activeElement; close(); node?.classList.add("on");
    const row = one?.row || { day, time, group, subject: "", teacher: "", room: rows("classes").find(item => item.group === group).room };
    const others = one ? known(rows("timetable").filter(item => item.group !== group && same(item, row)).map(item => item.group)) : [];
    const box = el("section", undefined, "panel"), title = one ? big(row.day) + " " + row.time.replace("-", "–") + ", " + (row.subject || "нэргүй хичээл") : big(day) + " гарагт хичээл нэмэх";
    const fields = put(el("div", undefined, "three"), ...["subject", "teacher", "room", "day", "time"].map(name => control("timetable", name, Object.fromEntries(columnsOf("timetable"))[name], row[name])));
    const both = el("label", undefined, "check"), tick = el("input"); tick.type = "checkbox"; tick.name = "together"; tick.checked = true; put(both, tick, el("span", others.join(", ") + " хамт ордог хичээл. Тэдний хуваарьт мөн өөрчлөх"));
    put(box, el("h2", title), form(others.length ? [both, fields] : [fields], one ? "Хадгалах" : "Нэмэх", (sent, sheet) => {
      if (!complete(sheet, sent, data.tables.timetable.required.filter(name => name !== "group"))) return;
      const next = { ...sentRow("timetable", sent), group }, names = Object.fromEntries(columnsOf("timetable"));
      const words = one ? Object.keys(names).filter(name => next[name] !== row[name]).map(name => [names[name], row[name], next[name]]) : "«" + (next.subject || "Хичээл") + "» " + next.day + " гарагт нэмэгдсэн.";
      save(box, change("timetable", one ? "edit" : "add", one ? { index: one.index, row: next, together: Boolean(sent.together) } : { row: next }), words, visitorAsks("timetable", next), here, { whose: [group, ...(one && sent.together ? others : [])].join(", ") + " анги. " + (one ? big(row.day) + " " + row.time.replace("-", "–") + ", " + (row.subject || "нэргүй хичээл") : big(next.day) + " " + next.time.replace("-", "–")), asked: visitorAsks("timetable", row) });
    }, () => { close(); from?.focus(); }));
    tick.addEventListener("change", () => box.querySelector(":scope > .ask")?.remove());
    if (one) box.append(put(el("p"), button("Энэ хичээлийг хуваариас хасах", "link", () => confirmed(box, "«" + (row.subject || "Энэ хичээл") + "»-ийг " + row.day + " гарагийн " + row.time.replace("-", "–") + " цагаас хасах уу?" + (!others.length ? "" : tick.checked ? " " + others.join(", ") + " ангийн хуваариас ч бас хасагдана." : " Зөвхөн " + group + " ангиас хасагдана."), "Тийм, хасах", spot =>
      save(spot, change("timetable", "delete", { index: one.index, together: others.length > 0 && tick.checked }), "«" + (row.subject || "Хичээл") + "» хуваариас хасагдсан.", visitorAsks("timetable", row), here, { title: "Хаслаа", whose: [group, ...(others.length && tick.checked ? others : [])].join(", ") + " анги. " + big(row.day) + " " + row.time.replace("-", "–"), asked: visitorAsks("timetable", row) })))));
    place.replaceChildren(box); board.classList.add("editing"); box.scrollIntoView({ block: "nearest" }); box.querySelector("input,select").focus({ preventScroll: true });
  }
  const slots = periods(lessons), days = [...DAYS, ...known(lessons.map(one => one.row.day)).filter(one => !DAYS.includes(one))];
  const at = (node, column, line) => { node.style.gridColumn = column; node.style.gridRow = line; return node; };
  put(grid, at(el("span", "", "corner"), 1, 1), ...slots.map((slot, n) => at(put(el("div", undefined, "hour"), el("div", slot.from), el("div", slot.to)), 1, n + 2)));
  days.forEach((day, column) => {
    const mine = lessons.filter(item => item.row.day === day).sort((a, b) => a.row.time.localeCompare(b.row.time));
    grid.append(at(el("h3", big(day)), column + 2, 1));
    slots.forEach((slot, n) => {
      const here = mine.filter(one => { const from = one.row.time.slice(0, 5); return from >= slot.from && from < (slots[n + 1]?.from || "24:00"); }), cell = at(el("div", undefined, "cell"), column + 2, n + 2);
      for (const one of here) {
        const node = button(undefined, "lesson" + (one.row.time === slot.time ? "" : " own"), () => open(one, day, node));
        put(cell, put(node, el("time", one.row.time.replace("-", "–")), el("b", one.row.subject || "нэргүй хичээл"), el("span", [one.row.teacher, one.row.room].filter(Boolean).join(", "))));
      }
      if (!here.length) {
        cell.classList.add("blank");
        if (mine.some(one => one.row.time.slice(0, 5) < slot.from && one.row.time.slice(6) > slot.from)) cell.append(el("span", "үргэлжилнэ", "going-on"));
        else { const node = button("+", "free", () => open(null, day, node, slot.time)); node.title = "Хичээл нэмэх"; node.setAttribute("aria-label", big(day) + " " + slot.from + ": хичээл нэмэх"); cell.append(node); }
      }
      grid.append(cell);
    });
    // The first hour the class has nothing in; a full day leaves the hour to be chosen.
    const spare = slots.find(slot => !mine.some(one => { const [from, to] = one.row.time.split("-"); return from < slot.to && slot.from < to; }));
    grid.append(at(button("Хичээл нэмэх", "link add", () => open(null, day, undefined, spare?.time || "")), column + 2, slots.length + 2));
  });
}
function hours(page) {
  heading(page, "Сургуулийн цаг", "", "");
  const box = el("div");
  box.append(form([between("school_hours", "Ажлын цаг", data.general.school_hours), between("lunch_break", "Цайны цаг", data.general.lunch_break)], "Хадгалах", sent => {
    const next = { school_hours: joined(sent, "school_hours"), lunch_break: joined(sent, "lunch_break") };
    save(box, () => call("hours", { ...next, version: data.version }), [["Ажлын цаг", data.general.school_hours, next.school_hours], ["Цайны цаг", data.general.lunch_break, next.lunch_break]].filter(one => one[1] !== one[2]),
      next.lunch_break !== data.general.lunch_break ? "Цайны цаг хэдэд вэ?" : "Ажлын цаг хэдээс хэдэн хүртэл вэ?", "hours", { asked: next.lunch_break !== data.general.lunch_break ? "Цайны цаг хэдэд вэ?" : "Ажлын цаг хэдээс хэдэн хүртэл вэ?" });
  }, () => go("")));
  page.append(box);
}

// ---- questions the assistant could not answer -------------------------------------------------------
function weekOf(name) {
  const [, year, number] = /^(\d{4})-W(\d{2})$/.exec(name || "") || []; if (!year) return name || "";
  const day = new Date(Date.UTC(+year, 0, 4)); day.setUTCDate(day.getUTCDate() - (day.getUTCDay() || 7) + 1 + 7 * (number - 1));
  return (day.getUTCMonth() + 1) + "/" + day.getUTCDate() + "-ний долоо хоногт";
}
async function questions(page) {
  heading(page, "Хариулаагүй асуулт", "Зочин асуугаад хариу аваагүй зүйлс. Хариултыг нь мэдэж байвал бичээд өгнө үү.");
  const place = el("div"); page.append(place);
  const value = await tried(place, () => call("overview")); if (!value) return;
  const again = async work => { if (await tried(place, work)) { await refresh().catch(() => {}); route(); } };
  if (value.newer_import && !value.damaged) {
    const box = el("section", undefined, "panel"); put(box, el("h2", "Сургуулийн шинэ файл орсон"), el("p", "Доорх засварууд хуучин файл дээр хийгдсэн тул одоо хэрэглэгдэхгүй байна. Шинэ файлд ороогүй бол дахин засна уу."), put(el("ul"), ...value.old_edits.map(one => el("li", one))));
    if (value.old_edits.length) box.append(button("Шалгасан", "go", () => again(() => call("import/checked", {})))); place.append(box);
  }
  if (!value.keeping) {
    put(place, el("p", "Туслах одоогоор асуултын үгийг хадгалдаггүй, зөвхөн тоолдог. Иймээс энд жагсаалт гарахгүй."), put(el("p"), button("Тохиргоог харах", "link", () => go("settings"))));
  } else if (!value.waiting.length) place.append(el("p", "Одоогоор хариулаагүй асуулт алга."));
  else {
    place.append(put(el("ul", undefined, "lines"), ...value.waiting.map(one => line(one.question, one.n + " удаа, " + weekOf(one.week) + (one.flagged ? ", зочин «буруу» гэж тэмдэглэсэн" : ""), () => { draft = { question: one.wordings.slice(0, 12).join("\n"), wordings: one.wordings }; go("answers"); }))));
    place.append(el("p", "Хариулт бичмэгц асуулт энэ жагсаалтаас хасагдана.", "quiet"));
  }
  if (value.counting && value.kinds.length) {
    const body = el("table"); for (const [title, n] of value.kinds) body.append(put(el("tr"), el("td", title), el("td", String(n))));
    put(place, el("h2", "Хэдэн асуулт ирсэн бэ?"), body, el("p"), el("p", "Зочдын үнэлгээ: тус болсон " + value.votes.helped + ", тус болоогүй " + value.votes.not_helped + ".", "quiet"));
  }
}

// ---- answers the staff write themselves ---------------------------------------------------------------
let writing = null;       // an answer being written: {entry, number, wordings}
function answers(page) {
  const editing = draft; draft = null;
  heading(page, "Бичсэн хариулт", "Зочин яг ийм үгээр асуувал туслах таны бичсэнийг хэлнэ.");
  const place = el("div"), names = data.answers; page.append(place);
  function edit(entry, number, wordings) {
    const box = el("section", undefined, "panel"); put(box, el("h2", number === null ? "Шинэ хариулт" : "Хариултыг засах"));
    box.append(form([
      field("question", "Зочин юу гэж асуудаг вэ?", entry.question, { area: true, hint: "Өөр үгээр асуудаг бол доор нь шинэ мөрөнд бичнэ үү." }),
      field("answer", "Юу гэж хариулах вэ?", entry.answer, { area: true }),
      field("source", "Энэ мэдээллийг хаанаас авсан бэ?", entry.source, { hint: "Жишээ нь: Сургалтын алба, 2026.12.26" }),
      field("until", "Хэзээ хүртэл үнэн вэ?", entry.until, { type: "date", hint: "Байнга үнэн бол хоосон үлдээнэ." })], "Хадгалах", (sent, sheet) => {
      const until = sheet.elements.until; until.closest(".field").querySelector(".short")?.remove();
      if (until.validity.badInput) { until.closest(".field").append(el("small", "Огноог бүтнээр нь сонгоно уу.", "short")); until.focus(); return; }
      save(box, async () => {
      await call("answer", { action: "save", version: data.version, ...(number === null ? {} : { number }), ...sent });
      // Only the wordings this answer was saved for leave the waiting list; one taken out of the box still waits.
      const plain = text => text.trim().split(/\s+/).join(" "), kept = new Set(sent.question.split("\n").map(plain)), answered = (wordings || []).filter(one => kept.has(plain(one)));
      if (answered.length) await call("questions/remove", { wordings: answered }).catch(() => {});
          writing = null;
    }, "Хариулт бичигдлээ.", sent.question.split("\n")[0].trim(), "answers"); }, () => { writing = null; place.replaceChildren(start); start.focus(); }));
    box.addEventListener("input", () => { writing = { entry: values(box.querySelector("form")), number, wordings }; });
    place.replaceChildren(box); box.querySelector("textarea").focus({ preventScroll: true });
  }
  const start = button("Шинэ хариулт бичих", "go", () => edit({}, null)); place.append(start);
  if (editing?.question) edit(editing, null, editing.wordings); else if (writing) edit(writing.entry, writing.number, writing.wordings); else if (editing) edit(editing, null);
  if (!names.length) page.append(put(el("p", undefined, "quiet"), el("br"), document.createTextNode("Одоогоор бичсэн хариулт алга.")));
  names.forEach((one, number) => {
    const box = el("section", undefined, "said"), foot = el("div");
    put(foot, put(el("div", undefined, "row"), button("Засах", "link", () => { edit({ question: one.questions.join("\n"), answer: one.answer, source: one.source, until: one.until }, number); place.scrollIntoView({ block: "nearest" }); }),
      button("Хасах", "link", () => confirmed(foot, "«" + one.questions[0] + "» гэсэн асуултын хариултыг хасах уу?", "Тийм, хасах", spot => save(spot, async () => { await call("answer", { action: "delete", version: data.version, number }); writing = null; }, "«" + one.questions[0] + "» гэсэн асуултын хариулт хасагдсан.", null, "answers", { title: "Хаслаа" })))));
    const answer = el("p", one.answer); answer.style.whiteSpace = "pre-line";
    put(page, put(box, el("h2", one.questions[0]), one.questions.length > 1 && el("p", "Мөн: " + one.questions.slice(1).join(" / "), "quiet"), answer, el("p", "Эх сурвалж: " + one.source + (one.until ? ". " + one.until + " хүртэл" : ""), "quiet"), foot));
  });
}

// ---- earlier changes --------------------------------------------------------------------------------
async function versions(page) {
  heading(page, "Өмнөх засвар", "Хэн, хэзээ, юуг сольсон нь энд үлдэнэ.");
  const place = el("div"); page.append(place);
  const value = await tried(place, () => call("versions")); if (!value) return;
  const active = value.versions.find(one => one.active);
  const back = (spot, version, title, words) => tried(spot, async () => { await call("versions/back", { version, ...(active ? { instead_of: active.version } : {}) }); await refresh(); return true; }).then(done => {
    if (done) { saved = { title, words, ...(active ? { undo: active.version, version } : {}) }; route(); }
  });
  place.append(put(el("ul", undefined, "lines"), ...value.versions.map((one, at) => {
    const item = el("li"), box = el("div", undefined, "plainly");
    put(box, el("b", one.note), el("div", [one.at.replace("T", " ").slice(0, 16), one.by].filter(Boolean).join(", "), "quiet"));
    if (one.active) {
      put(box, el("div", "Одоо энэ байдлаар хариулж байна.", "quiet"), typeof one.parent === "string" && button("Энэ засварыг болиулах", "link", () =>
        confirmed(item, "«" + one.note + "». Үүнийг болиулах уу?", "Тийм, болиулах", spot => back(spot, one.parent, "Болиуллаа", "«" + one.note + "» гэсэн засвар болигдсон."))));
    } else if (!one.usable) box.append(el("div", "Сургуулийн өмнөх файл дээр хийсэн тул буцаах боломжгүй.", "quiet"));
    else {
      const lost = value.versions.slice(0, at).filter(other => !other.undone);
      put(box, one.undone && el("div", "Болиулсан засвар.", "quiet"), button(one.version ? "Энэ үеийн байдалд буцаах" : "Бүх засварыг болиулах", "link", () =>
        confirmed(item, (lost.length ? "Үүнээс хойш орсон " + lost.length + " засвар хүчингүй болно: " + lost.slice(0, 3).map(other => "«" + other.note + "»").join(", ") + (lost.length > 3 ? " г.м." : "") + "." : "") + " Буцаах уу?", "Тийм, буцаах", spot => back(spot, one.version, "Буцаалаа", one.version ? "«" + one.note + "» гэсэн үеийн байдалд орсон." : "Сургуулийн анхны файлаар хариулна."))));
    }
    return put(item, box);
  })));
}

// ---- settings ---------------------------------------------------------------------------------------
async function settings(page) {
  heading(page, "Тохиргоо");
  const place = el("div"); page.append(place);
  const got = await tried(place, async () => ({ speech: await call("speech"), over: await call("overview") })); if (!got) return;
  const { speech, over } = got, again = async (spot, work) => { if (await tried(spot, work)) route(); };
  const keep = el("section"); put(keep, el("h2", "Хариулаагүй асуултыг хадгалах"),
    el("p", "Асаавал хариулж чадаагүй асуултын үг" + (over.days ? " " + over.days + " хоног" : "") + " хадгалагдана. Асуусан хүний нэр, утас, имэйлийг хадгалахгүй. Зочинд хуудсан дээр мэдэгдэнэ. Сургуулийн зөвшөөрөлтэй үед асаана уу."));
  if (over.keeping) keep.append(button("Унтраах", "plain remove", () => confirmed(keep, "Унтраавал хадгалсан асуултууд бүгд устана. Унтраах уу?", "Тийм, унтраах", spot => again(spot, () => call("questions/keep", { on: false })))));
  else if (over.counting) keep.append(button("Асаах", "plain", () => again(keep, () => call("questions/keep", { on: true }))));
  else keep.append(el("p", "Асуултын тоолол унтраалттай тул одоогоор асаах боломжгүй.", "quiet"));
  place.append(keep);
  if (speech.offered) {
    const box = el("section"); put(box, el("h2", "Дуугаар асуух"), el("p", speech.ready ? "Ажиллаж байна." : speech.configured ? "Түлхүүр орсон ч одоогоор холбогдохгүй байна." : "Түлхүүр оруулаагүй тул зочин дуугаар асууж чадахгүй."));
    const change = button(speech.configured ? "Түлхүүрийг солих" : "Түлхүүр оруулах", "plain", () => {
      const tick = (name, words) => { const label = el("label", undefined, "check"), input = el("input"); input.type = "checkbox"; input.name = name; return put(label, input, el("span", words)); };
      const sheet = form([field("api_key", "Google AI Studio-ийн түлхүүр", "", { type: "password", hint: "Энэ компьютерт шифрлэж хадгална." }), tick("free_tier_confirmed", "AI Studio төсөл үнэгүй түвшинд (Free tier) байгаа."), tick("data_terms_confirmed", "Үнэгүй түвшинд илгээсэн бичлэгийг Google үйлчилгээгээ сайжруулахад ашиглаж болохыг мэдэж байна.")], "Хадгалах", sent => again(box, () => call("speech", sent)), () => route());
      sheet.querySelector("input").autocomplete = "off"; change.replaceWith(sheet); sheet.querySelector("input").focus();
    });
    put(box, put(el("div", undefined, "row"), change, speech.configured && button("Түлхүүрийг арилгах", "plain remove", () => confirmed(box, "Түлхүүрийг арилгавал зочин дуугаар асууж чадахгүй болно. Арилгах уу?", "Тийм, арилгах", spot => again(spot, () => call("speech/clear", {}))))));
    place.append(box);
  }
}

// ---- signing in ---------------------------------------------------------------------------------------
async function start(left) {
  const page = $("page"); page.replaceChildren(); document.body.classList.remove("wide"); $("tabs").hidden = $("out").hidden = true; $("who").textContent = "";
  const state = await tried(page, () => call("state")); if (!state) return;
  token = state.token; $("who").textContent = state.email || "";
  if (state.signed_in) { if (await tried(page, refresh)) { $("tabs").hidden = $("out").hidden = false; route(); } return; }
  const box = el("div", undefined, "sign"), first = !state.ready;
  put(box, left === true && el("p", "Та системээс гарлаа.", "quiet"), el("h1", first ? "Анхны бүртгэл" : "Нэвтрэх"), first && el("p", "Нууц үгээ өөрөө зохионо: " + state.min_password + "-аас дээш тэмдэгт. Хэнд ч бүү хэлээрэй.", "quiet"));
  const fields = [field("email", "Сургуулийн имэйл", "", { type: "email", hint: "…@nmct.edu.mn" }), field("password", "Нууц үг", "", { type: "password" })];
  if (first) fields.push(field("again", "Нууц үгээ дахин бичнэ үү", "", { type: "password" }));
  const show = el("label", undefined, "check"), tick = el("input"); tick.type = "checkbox"; put(show, tick, el("span", "Нууц үгийг харуулах")); fields.push(show);
  const sheet = form(fields, first ? "Бүртгүүлэх" : "Нэвтрэх", async sent => { if (await tried(box, () => call(first ? "setup" : "login", sent))) start(); });
  const secret = [...sheet.querySelectorAll("input[type=password]")]; tick.addEventListener("change", () => { for (const one of secret) one.type = tick.checked ? "text" : "password"; });
  sheet.elements.email.autocomplete = "username"; for (const one of secret) one.autocomplete = first ? "new-password" : "current-password";
  put(box, sheet, !first && el("p", "Нууц үгээ мартсан бол систем хариуцсан хүнд хэлнэ үү.", "quiet")); page.append(box); sheet.elements.email.focus();
}
$("visit").addEventListener("click", () => { try { sessionStorage.setItem("nmct-entered", "visitor"); } catch {} });     // straight to the visitors' page
$("out").addEventListener("click", async () => { if (working) return; await tried($("page"), () => call("logout", {})); token = data = null; writing = null; for (const table of Object.keys(begun)) begun[table] = null; location.hash = ""; start(true); });
window.addEventListener("hashchange", () => { if (token && data) route(); });
start();
