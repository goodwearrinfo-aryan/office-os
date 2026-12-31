"use strict";
window.OfficeScreens = window.OfficeScreens || {};

window.OfficeScreens.map = (data, ui) => {
  const worldClass = ui.view === "orbit" ? "world orbit" : "world";
  const nodes = data.nodes || [];
  const gate = data.gate || [];
  const frozen = data.frozen === true;

  const children = nodes.map(node => {
    const kind = node.kind;
    const id = node.id;
    const name = node.name || "";
    const state = node.state || "";
    const title = node.title || "";
    const doing = node.doing || "";
    const lines = node.lines || [];
    const parent = node.parent;
    const needsYou = state === "needs_you";
    const isWorking = state === "working" && !frozen;
    const isGone = state === "gone";
    const isSelected = ui.picked === id;

    // Matching logic for dim
    let matchesFind = true;
    if (ui.find && ui.find.trim()) {
      const f = ui.find.toLowerCase();
      const teamName = parent ? (nodes.find(n => n.id === parent) || {}).name || "" : "";
      const searchIn = kind === "try" ? (name + " " + title) : (name + " " + title + " " + teamName);
      matchesFind = searchIn.toLowerCase().includes(f);
    }
    let matchesOnly = true;
    if (ui.only === "working") matchesOnly = isWorking;
    else if (ui.only === "need") matchesOnly = needsYou;
    const isDim = !(matchesFind && matchesOnly);

    // Owner, chief, mac
    if (kind === "owner" || kind === "chief" || kind === "mac") {
      return [
        "button", {class: "fnode act agent", act: "agent", ref: id},
        ["span", name],
        state === "not_connected" ? ["small", "Not connected"] : null
      ];
    }

    // Team
    if (kind === "team") {
      const teamWorkers = nodes.filter(n => n.parent === id && (n.kind === "worker" || n.kind === "lead"));
      const workerCount = teamWorkers.length;
      const workingCount = teamWorkers.filter(n => n.state === "working").length;
      const workerWord = workerCount === 1 ? "1 worker" : `${workerCount} workers`;
      const workingWord = workingCount === 1 ? "1 working" : `${workingCount} working`;
      return [
        "div", {class: "fbox"},
        [
          "button", {class: "fteam act team", act: "team", ref: name},
          ["b", name],
          ["small", `${workerWord}, ${workingWord}`]
        ]
      ];
    }

    // Lead, worker, try, helper, mac_agent
    if (["lead", "worker", "try", "helper", "mac_agent"].includes(kind)) {
      const cls = ["fc"];
      if (kind === "lead") cls.push("lead");
      if (isWorking) cls.push("on");
      if (needsYou) cls.push("need");
      if (isGone) cls.push("gone");
      if (isSelected) cls.push("sel");
      if (isDim) cls.push("dim");

      const tmText = isWorking ? "now" : "";
      let stText = doing;
      if (!stText) {
        if (state === "idle" || needsYou) stText = "Waiting for your yes";
        else if (state === "free") stText = "Free";
        else stText = "Not seen lately";
      }

      const lnChildren = [];
      if (title) lnChildren.push(["span", title]);
      lines.forEach(line => lnChildren.push(["span", line]));

      return [
        "button", {class: cls.join(" "), act: "agent", ref: id},
        [
          "span", {class: "bar"},
          ["i"],
          ["span", {class: "nm"}, name],
          tmText ? ["span", {class: "tm"}, tmText] : null
        ],
        ["span", {class: "ln"}, ...lnChildren],
        ["span", {class: "st"}, stText]
      ];
    }

    return null;
  }).filter(Boolean);

  if (gate.length > 0) {
    children.push([
      "button", {class: "fgate act gate", act: "gate", ref: gate[0].id},
      ["b", "Review gate"],
      ["small", `${gate.length} waiting`]
    ]);
  }

  return ["div", {class: worldClass}, ...children];
};
