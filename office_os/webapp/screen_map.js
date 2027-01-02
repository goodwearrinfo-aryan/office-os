"use strict";
window.OfficeScreens = window.OfficeScreens || {};

// The cards on Mission control's map. fleet.js puts them in place.
window.OfficeScreens.map = (data, ui) => {
  const nodes = data.nodes || [], gate = data.gate || [], frozen = data.frozen === true;
  const find = (ui.find || "").trim().toLowerCase(), only = ui.only || "all";
  const byId = id => nodes.find(n => n.id === id) || {};
  const works = n => n.state === "working" && !frozen;

  const fits = n => {
    const words = [n.name, n.title, n.kind === "try" ? "" : byId(n.parent).name].join(" ").toLowerCase();
    return words.includes(find) && (only === "all" || (only === "working" ? works(n) : n.state === "needs_you"));
  };
  const state = n => {
    if (frozen && n.state === "working") return "Stopped";
    if (n.doing) return n.doing;
    return {working: "Working", needs_you: "Waiting for your yes", idle: "Free"}[n.state] || "Not seen lately";
  };

  const card = n => {
    const mins = Math.floor((n.seconds || 0) / 60);
    const cls = ["fc", n.kind === "lead" && "lead", works(n) && "on", n.state === "needs_you" && "need",
      n.state === "gone" && "gone", ui.picked === n.id && "sel", !fits(n) && "dim"].filter(Boolean).join(" ");
    return ["button", {class: cls, act: "agent", ref: n.id},
      ["span", {class: "bar"}, ["i", {}], ["span", {class: "nm"}, n.name],
        works(n) ? ["span", {class: "tm"}, mins ? mins + " min" : "now"] : null],
      ["span", {class: "ln"}, n.title ? ["span", {}, n.title] : null, ...(n.lines || []).map(l => ["span", {}, l])],
      ["span", {class: "st"}, state(n)]];
  };

  const team = n => {
    const mine = nodes.filter(x => x.parent === n.id && ["lead", "worker", "helper"].includes(x.kind));
    return [["div", {class: mine.some(works) ? "fbox lit" : "fbox"}],
      ["button", {class: "fteam", act: "team", ref: n.name}, ["b", {}, n.name],
        ["small", {}, `${mine.length} ${mine.length === 1 ? "worker" : "workers"}, ${mine.filter(works).length} working`]]];
  };

  return ["div", {class: ui.view === "orbit" ? "world orbit" : "world"},
    ...nodes.flatMap(n => {
      if (n.kind === "team") return team(n);
      if (!["owner", "chief", "mac"].includes(n.kind)) return [card(n)];
      return [["button", {class: "fnode " + n.kind, act: "agent", ref: n.id}, ["i", {}],
        ["span", {}, n.name, n.state === "not_connected" ? ["small", {}, "Not connected"] : null]]];
    }),
    gate.length ? ["button", {class: "fgate", act: "gate"}, ["b", {}, "Review gate"], ["small", {}, gate.length + " waiting"]] : null];
};
