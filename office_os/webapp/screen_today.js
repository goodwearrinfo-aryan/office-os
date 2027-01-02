"use strict";
window.OfficeScreens = window.OfficeScreens || {};

// The first page: what runs, what passed, what is next.
window.OfficeScreens.today = (data, ui) => {
  const el = (tag, props, ...kids) => [tag, props || {}, ...kids];
  const area = a => (a ? el("span", { class: "area" }, a) : null);
  const h1 = data.frozen ? "Office is frozen"
    : data.working === 0 ? "Nobody is working right now"
    : data.working === 1 ? "1 worker is building"
    : data.working + " workers are building";

  const nowRows = (data.now || []).map(row =>
    el("li", {}, el("button", { class: "grow", act: "job", ref: row.id },
      area(row.area), el("b", {}, row.title),
      el("small", row.bad ? { class: "bad" } : {}, row.worker + ". " + row.say + ", " + row.minutes + " min"))));

  const now = el("section", {},
    el("h2", {}, "Working now", el("a", { href: "#control" }, "Open the map")),
    nowRows.length ? el("ul", { class: "list" }, ...nowRows)
      : el("p", { class: "s" }, "Nothing is running. Ask Dost for something."));

  const done = data.done ? el("section", {},
    el("h2", {}, data.done.day, el("a", { href: "#results" }, "All results")),
    el("div", { class: "sum" },
      el("div", {}, el("b", {}, data.done.passed), el("small", {}, "builds passed")),
      el("div", {}, el("b", {}, data.done.failed), el("small", {}, "tries failed"))),
    el("ul", { class: "list" }, ...data.done.rows.map(row =>
      el("li", {}, el("button", { class: "grow", act: "result", ref: row.ref },
        area(row.area), el("b", {}, row.title), el("small", {}, row.by + ", " + row.when))))),
    data.done.note ? el("p", { class: "s" }, data.done.note) : null) : null;

  const next = data.next ? el("section", {},
    el("h2", {}, "Up next"),
    el("ul", { class: "list" }, ...data.next.rows.map(row =>
      el("li", {}, el("div", { class: "grow" }, area(row.area), el("b", {}, row.title)),
        el("button", { class: "btn", act: "first", ref: row.id }, "Do this next")))),
    data.next.more > 0 ? el("p", { class: "s" }, data.next.more + " more wait behind these.") : null) : null;

  return el("div", { class: "today" },
    el("h1", {}, h1),
    el("p", { class: "lead" }, "Updated " + data.at),
    ui && ui.building ? ui.building : null,
    data.waiting > 0
      ? el("a", { class: "yes", href: "#approvals" },
          data.waiting === 1 ? "1 thing waits for your yes" : data.waiting + " things wait for your yes")
      : el("p", { class: "calm" }, "Nothing needs you."),
    now, done, next);
};
