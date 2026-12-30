"use strict";
// Joins the Office app: asks for data, hands it to the screen on show, and turns every press into one call.
// The screens only return trees; dom.js draws them; client.js talks to this office and no other.
(function () {
  const Office = window.Office, Screens = window.OfficeScreens, draw = window.OfficeDraw;
  const NAMES = ["chat", "work", "approvals", "results", "schedules", "settings"];
  const UNDO_MS = 10000;
  const EMPTY = {
    chat: {messages: [], waiting: 0, can: false},
    work: {frozen: false, at_work: 0, workers: [], jobs: {working: [], waiting: [], failed: [], finished: []}},
    approvals: {cards: [], decided: [], can: false}, results: {rows: [], open: null},
    schedules: {can: false, scheduled: [], watches: [], reminders: []}, settings: null};
  const data = Object.assign({}, EMPTY), held = {}, edited = {}, decided = [];
  const ui = {draft: "", busy: false, picked: null, editing: null, error: "", name: ""};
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

  function waiting() { return data.approvals.cards.filter(c => !held[c.ref]).length; }
  function view(name) {
    if (name === "chat") return Object.assign({}, data.chat, {waiting: waiting()});
    if (name !== "approvals") return data[name];
    const cards = data.approvals.cards.filter(c => !held[c.ref]).map(c => c.ref in edited ? Object.assign({}, c, {text: edited[c.ref]}) : c);
    return {cards, can: data.approvals.can, decided: decided.concat(data.approvals.decided || [])};
  }

  function show() {
    const name = current(), n = waiting(), badge = $("waiting");
    for (const s of NAMES) boxes[s].hidden = s !== name;
    for (const a of document.querySelectorAll("#nav a")) {
      if (a.getAttribute("href") === "#" + name) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    }
    if (badge) { badge.textContent = n; badge.hidden = !n; }
    const d = view(name), log = boxes.chat.querySelector(".log");
    const low = log && log.scrollHeight - log.scrollTop - log.clientHeight < 80;
    if (d) draw(boxes[name], Screens[name](d, ui));
    if (name === "chat" && low !== false) { const l = boxes.chat.querySelector(".log"); if (l) l.scrollTop = l.scrollHeight; }
  }

  async function load(name) {
    try {
      const got = name === "work" ? await Office.getWork() : name === "approvals" ? await Office.getApprovals() : await ask(name);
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
    try { await ask("do", {act, ref, value}); } catch (e) { trouble(e); }
    load(current());
  }

  const ACTS = {
    ask: ref => send(ref), desk: ref => { ui.picked = ui.picked === ref ? null : ref; show(); },
    job: ref => { const j = data.work.jobs.working.find(x => String(x.id) === ref); if (j) { ui.picked = j.worker; show(); window.scrollTo(0, 0); } },
    allow: ref => decide(ref, "allow"), decline: ref => decide(ref, "decline"), answer: (ref, value) => decide(ref, value), undo,
    edit: ref => { ui.editing = ref; show(); const t = $("edit-text"); if (t) t.focus(); }, unedit: () => { ui.editing = null; show(); },
    save: ref => { edited[ref] = $("edit-text").value; ui.editing = null; say("Your words are saved. Allow sends them."); show(); },
    open: async ref => { try { data.results = Object.assign({}, data.results, {open: await ask("results/" + encodeURIComponent(ref))}); show(); } catch (e) { trouble(e); } },
    close: () => { data.results = Object.assign({}, data.results, {open: null}); show(); },
    copy: async () => { const r = data.results.open; try { await navigator.clipboard.writeText(r.text || [r.head].concat(r.rows).map(x => x.join(",")).join("\n")); say("Copied."); } catch (e) { say("This browser won't copy. Select the words instead."); } },
    change: () => { const r = data.results.open; ui.draft = "Change “" + r.title + "”: "; ACTS.close(); location.hash = "chat"; },
    "add-schedule": () => { ui.name = $("sc-name").value.trim(); ui.error = ui.name ? "" : "Say what Office should do."; if (ui.error) return show();
      press("add-schedule", ui.name, $("sc-rule").value + " " + $("sc-time").value); ui.name = ""; $("sc-name").value = ""; },
    invite: (ref, value, form) => { const [who, role] = [form.querySelector("input"), form.querySelector("select")]; if (who.value.trim()) press("invite", who.value.trim(), role.value); who.value = ""; },
    say: () => send($("text").value)};

  function run(el, value, form) {
    const act = el.getAttribute("data-act"), ref = el.getAttribute("data-ref");
    if (ACTS[act]) ACTS[act](ref, value, form); else press(act, ref, value);
  }

  document.addEventListener("click", e => { const b = e.target.closest("button[data-act]"); if (b) run(b, b.value || null); });
  document.addEventListener("submit", e => { const f = e.target.closest("form[data-act]"); if (f) { e.preventDefault(); run(f, null, f); } });
  document.addEventListener("change", e => { const s = e.target.closest("select[data-act]"); if (s) run(s, s.value); });
  document.addEventListener("input", e => { if (e.target.id === "text") ui.draft = e.target.value; });
  document.addEventListener("keydown", e => {
    if (e.target.id === "text" && e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(e.target.value); }
    if (e.key === "Escape" && data.results.open) ACTS.close();
  });
  window.addEventListener("hashchange", () => { ui.editing = null; ui.error = ""; show(); load(current()); const h = boxes[current()].querySelector("h1"); if (h) { h.tabIndex = -1; h.focus(); } });

  if (!$("waiting")) {
    const badge = document.createElement("span"), link = document.querySelector('#nav a[href="#approvals"]');
    badge.id = "waiting"; badge.hidden = true; link.append(" ", badge);
  }
  for (const name of NAMES) { boxes[name] = $(name); boxes[name].replaceChildren(); boxes[name].removeAttribute("aria-labelledby"); boxes[name].setAttribute("aria-label", name); }
  show(); ["chat", "work", "approvals"].forEach(load); if (!["chat", "work", "approvals"].includes(current())) load(current());
  if ("serviceWorker" in navigator && location.protocol === "https:") navigator.serviceWorker.register("sw.js").catch(() => {});
  Office.poll(work => { data.work = work; if (current() === "work") show(); if (!Object.keys(held).length) load("approvals"); }, trouble);
})();
