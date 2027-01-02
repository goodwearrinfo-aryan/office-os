"use strict";
// Joins the Office app: asks for data, hands it to the screen on show, and turns every press into one call.
// The screens only return trees; dom.js draws them; client.js talks to this office and no other.
(function () {
  const Office = window.Office, Screens = window.OfficeScreens, draw = window.OfficeDraw;
  const Fleet = window.OfficeFleet;
  const NAMES = ["chat", "control", "team", "work", "terminals", "code", "approvals", "results", "schedules", "tools", "settings", "more"];
  const IN_MORE = {code: "Code", schedules: "Schedules", tools: "Tools", settings: "Settings"};   // on a phone these sit behind More
  const OFF = ["new", "take", "tell", "pause", "stop", "invite", "sign-out"];   // a terminal is only to watch (a worker's page has these), and his private office has no guests or sign-out of its own
  const OFF_CODE = ["lesson", "merge"];   // a lesson has no reader yet, and merging is his own press on GitHub
  const ICONS = {code: "M8 7l-5 5 5 5M16 7l5 5-5 5M13.5 5l-3 14", chat: "M4 5h16v11H10l-5 4v-4H4z", more: "M5 11a1 1 0 1 0 .01 0M12 11a1 1 0 1 0 .01 0M19 11a1 1 0 1 0 .01 0", tools: "M4 8h16v11H4zM9 8V5h6v3M4 13h16", control: "M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4M6 16v-4h12v4",
    work: "M5 21V4h14v17M3 21h18M9 8h2M13 8h2M9 12h2M13 12h2M10 21v-4h4v4",
    approvals: "M9 14c0-3-2-4-2-7a5 5 0 0 1 10 0c0 3-2 4-2 7M5 14h14v4H5zM5 21h14", results: "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6",
    schedules: "M12 3.5a8.5 8.5 0 1 0 .01 0M12 7v5l3.5 2", settings: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5a2 2 0 1 0 .01 0M9 15a2 2 0 1 0 .01 0"};
  const UNDO_MS = 10000;
  const EMPTY = {
    chat: {messages: [], waiting: 0, can: false},
    work: {frozen: false, at_work: 0, workers: [], jobs: {working: [], waiting: [], failed: [], finished: []}},
    approvals: {cards: [], decided: [], can: false}, results: {rows: [], open: null},
    schedules: {can: false, scheduled: [], watches: [], reminders: []}, settings: null, terminals: null, control: null, team: null, tools: null, code: null, more: {}};
  const before = Number(localStorage.getItem("office-seen")) || 0;   // when this device last had Office open, for "new lines"
  const data = Object.assign({}, EMPTY), held = {}, edited = {}, decided = [];
  const ui = {draft: "", busy: false, picked: null, editing: null, error: "", name: "", open: null, job: null, marked: [], sure: false, can: true};
  const into = {team: "", worker: "", goal: false};   // the team or worker that is open up close
  const map = {view: "tree", picked: null, find: "", only: "all"};   // what Mission control is showing
  const code = {tab: "chat", find: "", path: "", typed: {}};   // the Code page: which tab and file, and words not saved yet
  const $ = id => document.getElementById(id);
  const boxes = {};

  function current() { const h = location.hash.slice(1); return NAMES.includes(h) ? h : "chat"; }
  function clock() { return new Date().toLocaleTimeString([], {hour: "numeric", minute: "2-digit"}); }
  function device() { return /iPhone|Android.*Mobile/.test(navigator.userAgent) ? "phone" : "laptop"; }
  let quiet = 0;
  function say(words) {
    const live = document.querySelector("[aria-live]");
    if (!live) return;
    live.textContent = words; clearTimeout(quiet);
    quiet = setTimeout(() => { live.textContent = ""; }, 7000);
  }

  async function ask(name, body) {
    const opt = {credentials: "same-origin", headers: {Accept: "application/json"}};
    if (body) Object.assign(opt, {method: "POST", body: JSON.stringify(body)}), opt.headers["Content-Type"] = "application/json";
    let answer;
    try { answer = await fetch("api/app/" + name, opt); } catch (e) { throw Object.assign(new Error("offline"), {code: "offline"}); }
    const got = await answer.json().catch(() => ({}));
    if (!answer.ok) throw Object.assign(new Error("failed"), {code: answer.status === 401 ? "signed-out" : "failed", words: got.error});
    return got;
  }

  const WORDS = {offline: "You're offline. Office keeps working, and this page catches up when you're back.",
    failed: "That didn't work. Nothing was changed. Try again."};
  function trouble(e) {
    if (e.code === "signed-out") { say("You're signed out. Open Office again to sign in."); return; }
    say(e.words || WORDS[e.code] || WORDS.failed);
  }

  // Takes the buttons Office can't act on yet out of a screen, with the box that belongs to them.
  function prune(t, off = OFF) {
    if (!Array.isArray(t)) return t;
    if (typeof t[0] === "string" && t[1] && !Array.isArray(t[1]) && (off.includes(t[1].act) || ["tell-text", "fix-text"].includes(t[1].id || t[1].for))) return null;
    return t.map(x => prune(x, off));
  }

  function waiting() { return data.approvals.cards.filter(c => !held[c.ref]).length; }
  function view(name) {
    if (name === "chat") return Object.assign({}, data.chat, {waiting: waiting()});
    if (name === "terminals" && data.terminals) return Object.assign({}, data.terminals, {terminals: data.terminals.terminals.map(t =>
      Object.assign({}, t, {missed: before ? t.lines.filter(l => l.at > before).length : 0}))});
    if (name !== "approvals") return data[name];
    const cards = data.approvals.cards.filter(c => !held[c.ref]).map(c => c.ref in edited ? Object.assign({}, c, {text: edited[c.ref]}) : c);
    return {cards, can: data.approvals.can, decided: decided.concat(data.approvals.decided || [])};
  }

  function show() {
    const name = current(), n = waiting(), badge = $("waiting");
    for (const s of NAMES) boxes[s].hidden = s !== name;
    for (const a of document.querySelectorAll("#nav a")) {
      const to = a.getAttribute("href").slice(1);
      if (to === ({terminals: "work", team: "control"}[name] || name) || (to === "more" && IN_MORE[name])) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    }
    if (badge) { badge.textContent = n; badge.hidden = !n; }
    document.querySelector("main").classList.toggle("wide", name === "control");
    if (name === "control") { control(); return; }
    if (name === "code") { drawCode(); return; }
    if (name === "team") { if (data.team) draw(boxes.team, Screens.team(data.team, into)); return; }
    if (name === "more") { draw(boxes.more, ["div", {class: "col"}, ["h1", {}, "More"], ["ul", {class: "list"}, ...Object.entries(IN_MORE).map(([to, words]) => ["li", {}, ["a", {class: "row", href: "#" + to}, words]])]]); return; }
    const d = view(name), log = boxes.chat.querySelector(".log");
    const low = log && log.scrollHeight - log.scrollTop - log.clientHeight < 80;
    if (d) draw(boxes[name], ["terminals", "settings"].includes(name) ? prune(Screens[name](d, ui))
      : name === "work" ? ["div", {}, ["div", {class: "row col"}, ["a", {class: "btn link", href: "#terminals"}, "Watch their terminals"]], Screens.work(d, ui)] : Screens[name](d, ui));
    if (name === "chat" && low !== false) { const l = boxes.chat.querySelector(".log"); if (l) l.scrollTop = l.scrollHeight; }
  }

  function control() {
    const d = data.control;
    if (!d) return;
    Fleet.mount(boxes.control);
    $("fsky").hidden = map.view === "list";
    draw($("fcards"), Screens.map(d, map)); draw($("fbars"), Screens.control(d, map));
    if (map.view !== "list") { Fleet.seat(d.nodes, map.view); Fleet.news(d.handovers); }
  }

  function drawCode() {
    const d = data.code;
    if (!d) { draw(boxes.code, ["div", {class: "code"}, ["div", {class: "chead"}, ["h1", {}, "Code"], ["p", {}, "Getting a copy of Office's files. The first time takes a few seconds."]]]); return; }
    const words = d.open && d.open.path in code.typed ? code.typed[d.open.path] : null;
    const shown = words === null ? d : Object.assign({}, d, {open: {path: d.open.path, text: words}});
    draw(boxes.code, prune(Screens.code(shown, {tab: code.tab, find: code.find, unsaved: words !== null}), OFF_CODE));
  }

  // The Code page's own buttons. Each one goes to the server, and the page is drawn again from what it answers.
  async function codePress(act, ref, value) {
    try { await ask("code", {act, ref, value}); } catch (e) { trouble(e); load("code"); return false; }
    await load("code"); return true;
  }
  async function saveCode(path) {
    if (!(path in code.typed)) return true;
    const words = code.typed[path];
    if (!await codePress("save", path, words)) return false;
    if (code.typed[path] === words) delete code.typed[path];
    show(); return true;
  }
  const CODE = {
    tab: ref => { code.tab = ref; show(); },
    file: async ref => { code.path = ref; await load("code"); },
    save: async ref => { if (!(ref in code.typed)) { say("Nothing new to save."); return; } if (await saveCode(ref)) say("Saved in your copy."); },
    send: async ref => { const box = $("code-say"), words = box.value.trim(); if (!words) { say("Say what should change."); return; }
      if (!await saveCode(ref)) return; if (await codePress("send", ref, words)) { const b = $("code-say"); if (b) b.value = ""; } },
    back: async ref => { if (await codePress("back", ref)) { delete code.typed[ref]; say("That file is as it was."); show(); } },
    test: async () => { for (const path of Object.keys(code.typed)) if (!await saveCode(path)) return; if (await codePress("test")) say("Sent. GitHub is running the tests."); },
    fresh: async () => { if (Object.keys(code.typed).length) { say("You have words that aren't saved yet. Save them first."); return; } code.path = ""; if (await codePress("fresh")) say("A new copy of the newest code."); }};

  const teamPath = () => "team/" + encodeURIComponent(into.team) + (into.worker ? "/" + encodeURIComponent(into.worker) : "");
  function enter(team, worker) { Object.assign(into, {team, worker, goal: false}); data.team = null; boxes.team.replaceChildren(); if (current() === "team") load("team"); else location.hash = "team"; }

  async function load(name) {
    if (name === "more") return;
    if (name === "team" && !into.team) { location.hash = "control"; return; }
    try {
      const got = name === "work" ? await Office.getWork() : name === "approvals" ? await Office.getApprovals() : await ask(name === "code" && code.path ? "code/" + encodeURI(code.path) : name === "team" ? teamPath() : name);
      data[name] = got && got.data ? got.data : got;
      show();
    } catch (e) { trouble(e); }
  }

  // Yes and no wait ten seconds here before they leave the page, so Undo really means nothing happened.
  function decide(ref, choice) {
    const card = data.approvals.cards.find(c => c.ref === ref);
    if (!card || held[ref]) return;
    const line = {ref, title: card.title, choice: choice === "decline" ? "decline" : "allow", when: clock(), device: device(), undo: true};
    decided.unshift(line);
    held[ref] = setTimeout(async () => {
      line.undo = false;
      try {
        let revision = card.revision;
        if (choice !== "decline" && ref in edited) revision = (await ask("do", {act: "edit", ref, value: edited[ref], revision})).revision;
        await Office.decide(ref, choice, revision);
        data.approvals.cards = data.approvals.cards.filter(c => c.ref !== ref);
      } catch (e) { decided.splice(decided.indexOf(line), 1); trouble(e); }
      delete held[ref]; delete edited[ref]; load("approvals");
    }, UNDO_MS);
    say((choice === "decline" ? "Declined. " : "Allowed. ") + "You have ten seconds to undo.");
    show();
  }
  function undo(ref) {
    clearTimeout(held[ref]); delete held[ref];
    const i = decided.findIndex(x => x.ref === ref && x.undo);
    if (i >= 0) decided.splice(i, 1);
    say("Undone. Nothing went out."); show();
  }

  async function send(text) {
    text = text.trim();
    if (!text || ui.busy) return;
    data.chat = Object.assign({}, data.chat, {messages: data.chat.messages.concat({role: "owner", text})});
    ui.draft = ""; ui.busy = true; show();
    const box = $("text"); if (box) box.value = "";
    try { await Office.say(text); } catch (e) { ui.draft = text; trouble(e); }
    ui.busy = false; load("chat"); load("work"); load("approvals");
  }

  // Everything else is one call that says what was pressed; the server decides whether this person may.
  async function press(act, ref, value) {
    let done = true;
    try { await ask("do", {act, ref, value}); } catch (e) { trouble(e); done = false; }
    await load(current()); return done;
  }
  async function word(act, ref, thanks) {
    const box = $("tell-text"), text = box ? box.value.trim() : "";
    if (!text) { say("Write something first."); return; }
    if (await press(act, ref, text)) { const b = $("tell-text"); if (b) b.value = ""; say(thanks); }
  }
  // Every ticked card goes through the same single yes or no, one by one, each with its own undo.
  function many(choice) {
    const refs = view("approvals").cards.filter(c => c.kind !== "question" && ui.marked.includes(c.ref)).map(c => c.ref);
    ui.marked = []; ui.sure = false;
    refs.forEach(ref => decide(ref, choice));
    if (refs.length) say(`${refs.length} ${choice === "allow" ? "allowed" : "declined"}. You have ten seconds to undo.`);
  }

  const ACTS = {
    ask: ref => send(ref), desk: ref => { ui.picked = ui.picked === ref ? null : ref; show(); },
    job: ref => { ui.job = ui.job === ref ? null : ref; const j = data.work.jobs.working.find(x => String(x.id) === ref); if (j && ui.job) ui.picked = j.worker; show(); },
    watch: ref => { location.hash = "terminals"; next = ref; }, result: ref => { location.hash = "results"; openNext = "job:" + ref; },
    first: async ref => { if (await press("first", ref)) say("It goes next, when a worker is free."); }, again: async ref => { if (await press("again", ref)) say("Back on the list, in front."); },
    "stop-job": async ref => { if (await press("stop-job", ref)) say("It stops at its next step. Its work is kept."); },
    mark: ref => { ui.sure = false; ui.marked = ui.marked.includes(ref) ? ui.marked.filter(x => x !== ref) : ui.marked.concat(ref); show(); },
    "mark-all": () => { const all = view("approvals").cards.filter(c => c.kind !== "question").map(c => c.ref); ui.sure = false; ui.marked = all.every(r => ui.marked.includes(r)) ? [] : all; show(); },
    many: () => { ui.sure = true; show(); }, "many-no": () => { ui.sure = false; show(); }, "many-yes": () => many("allow"), "many-decline": () => many("decline"),
    into: ref => { const n = data.control.nodes.find(x => x.id === ref); if (!n) return; if (n.kind === "team") enter(n.name, ""); else enter((data.control.nodes.find(x => x.id === n.parent) || {}).name || "", n.name); },
    worker: ref => enter(into.team, ref), back: () => { if (into.worker) enter(into.team, ""); else location.hash = "control"; },
    goal: () => { into.goal = true; show(); const g = $("goal-n"); if (g) g.focus(); }, "goal-no": () => { into.goal = false; show(); },
    "goal-save": async ref => { const n = $("goal-n").value; if (n === "") { say("Write a number first."); return; } if (await press("goal", ref, n)) { into.goal = false; say("That's today's goal now."); show(); } },
    tell: ref => word("tell", ref, "Kept for the worker."), lesson: ref => word("lesson", ref, "Saved. Every later build reads it."),
    allow: ref => decide(ref, "allow"), decline: ref => decide(ref, "decline"), answer: (ref, value) => decide(ref, value), undo,
    edit: ref => { ui.editing = ref; show(); const t = $("edit-text"); if (t) t.focus(); }, unedit: () => { ui.editing = null; show(); },
    save: ref => { edited[ref] = $("edit-text").value; ui.editing = null; say("Your words are saved. Allow sends them."); show(); },
    view: ref => { map.view = ref; show(); }, only: ref => { map.only = ref; show(); }, zoom: ref => Fleet.zoom(ref), fit: () => Fleet.fit(),
    gate: () => { location.hash = "approvals"; }, tool: ref => { ui.open = ref; show(); document.querySelector("main").scrollTop = 0; },
    team: ref => { map.picked = map.picked === "team:" + ref ? null : "team:" + ref; show(); },
    agent: ref => { if (ref === "owner") { location.hash = "approvals"; return; } if (ref === "dost") { location.hash = "chat"; return; }
      map.picked = map.picked === ref ? null : ref; show(); if (map.picked && map.view !== "list") Fleet.show(ref); },
    open: async ref => { if (current() === "terminals") { ui.open = ref; show(); return; }
      if (current() === "control") { const n = data.control.nodes.find(x => x.id === ref); if (n) { location.hash = "terminals"; next = String(n.job); } return; } try { data.results = Object.assign({}, data.results, {open: await ask("results/" + encodeURIComponent(ref))}); show(); } catch (e) { trouble(e); } },
    close: () => { if (current() === "control") { map.picked = null; show(); return; } if (["terminals", "tools"].includes(current())) { ui.open = null; show(); return; } data.results = Object.assign({}, data.results, {open: null}); show(); },
    copy: async () => { const r = data.results.open; try { await navigator.clipboard.writeText(r.text || [r.head].concat(r.rows).map(x => x.join(",")).join("\n")); say("Copied."); } catch (e) { say("This browser won't copy. Select the words instead."); } },
    change: () => { const r = data.results.open; ui.draft = "Change “" + r.title + "”: "; ACTS.close(); location.hash = "chat"; },
    "add-schedule": () => { ui.name = $("sc-name").value.trim(); ui.error = ui.name ? "" : "Say what Office should do."; if (ui.error) return show();
      press("add-schedule", ui.name, $("sc-rule").value + " " + $("sc-time").value); ui.name = ""; $("sc-name").value = ""; },
    invite: (ref, value, form) => { const [who, role] = [form.querySelector("input"), form.querySelector("select")]; if (who.value.trim()) press("invite", who.value.trim(), role.value); who.value = ""; },
    say: () => send($("text").value)};

  function run(el, value, form) {
    const act = el.getAttribute("data-act"), ref = el.getAttribute("data-ref");
    if (current() === "code") { if (CODE[act]) CODE[act](ref); else codePress(act, ref); return; }
    if (ACTS[act]) ACTS[act](ref, value, form); else press(act, ref, value);
  }

  document.addEventListener("click", e => { const b = e.target.closest("button[data-act]"); if (b) run(b, b.value || null); });
  document.addEventListener("submit", e => { const f = e.target.closest("form[data-act]"); if (f) { e.preventDefault(); run(f, null, f); } });
  document.addEventListener("change", e => { const s = e.target.closest("select[data-act]"); if (s) run(s, s.value); });
  document.addEventListener("input", e => { if (e.target.id === "text") ui.draft = e.target.value; if (e.target.id === "ffind") { map.find = e.target.value; show(); }
    if (e.target.id === "code-find") { code.find = e.target.value; show(); }
    if (e.target.id === "code-text") { const first = !(code.path in code.typed); code.typed[code.path] = e.target.value; if (first) show(); } });
  document.addEventListener("keydown", e => {
    if (e.target.id === "text" && e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(e.target.value); }
    if (e.key === "Escape" && ((current() === "results" && data.results.open) || (current() === "control" && map.picked))) ACTS.close();
  });
  let next = null, openNext = null;   // the terminal, or the result, to open on the next page
  window.addEventListener("hashchange", () => { ui.editing = null; ui.error = ""; ui.open = next; next = null; show(); document.querySelector("main").scrollTop = 0; load(current()); if (openNext && current() === "results") { ACTS.open(openNext); openNext = null; } const h = boxes[current()].querySelector("h1"); if (h) { h.tabIndex = -1; h.focus(); } });

  if (!$("waiting")) {
    const badge = document.createElement("span"), link = document.querySelector('#nav a[href="#approvals"]');
    badge.id = "waiting"; badge.hidden = true; link.append(" ", badge);
  }
  for (const [id, after] of [["terminals", "work"], ["code", "work"], ["control", "chat"], ["team", "control"], ["tools", "schedules"], ["more", "settings"]]) {
    if (!$(id)) { const s = document.createElement("section"); s.id = id; s.hidden = true; $(after).after(s); }
    if (id === "terminals" || id === "team" || document.querySelector(`#nav a[href="#${id}"]`)) continue;
    const a = document.createElement("a"); a.href = "#" + id; a.textContent = {control: "Mission", code: "Code", tools: "Tools", more: "More"}[id];
    if (id === "control") { const all = document.createElement("span"), w = document.createElement("span"); w.className = "lap"; w.textContent = " control"; all.append("Mission", w); a.replaceChildren(all); }
    if (id === "more") a.className = "pho";
    document.querySelector(`#nav a[href="#${after}"]`).after(a);
  }
  for (const id of Object.keys(IN_MORE)) document.querySelector(`#nav a[href="#${id}"]`).className = "lap";
  for (const a of document.querySelectorAll("#nav a")) {
    const d = ICONS[a.getAttribute("href").slice(1)], svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    if (!d) continue;
    svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true"); p.setAttribute("d", d); svg.append(p); a.prepend(svg);
  }
  window.addEventListener("pagehide", () => localStorage.setItem("office-seen", String(Date.now() / 1000)));
  for (const name of NAMES) { boxes[name] = $(name); boxes[name].replaceChildren(); boxes[name].removeAttribute("aria-labelledby"); boxes[name].setAttribute("aria-label", name); }
  show(); ["chat", "work", "approvals"].forEach(load); if (!["chat", "work", "approvals"].includes(current())) load(current());
  if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("sw.js").catch(() => {});
  Office.poll(work => { data.work = work; if (current() === "work") show(); if (["terminals", "control", "team"].includes(current()) || (current() === "code" && data.code && (data.code.running || data.code.tests.state === "running"))) load(current()); if (!Object.keys(held).length) load("approvals"); }, trouble);
})();
