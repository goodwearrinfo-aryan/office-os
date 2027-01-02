"use strict";
/* Basic Office view: turn one board dict into a screen tree. Pure, no side effects. */
window.OfficeView = function (board) {
  var WORD = { working: "Working", waiting: "Needs you", idle: "Free", failed: "Failed" };
  var WIN = { working: "lit", waiting: "asks", failed: "stopped", idle: "dark" };

  function el(tag, props) {
    var out = [tag, props || {}];
    for (var i = 2; i < arguments.length; i++) {
      var k = arguments[i];
      if (k === null || k === undefined) continue;
      if (Array.isArray(k) && k.length > 0 && typeof k[0] === "string") out.push(k);
      else if (Array.isArray(k)) out.push.apply(out, k);
      else out.push(String(k));
    }
    return out;
  }

  function who(board) {
    var m = {};
    (board.groups || []).forEach(function (g) {
      (g.agents || []).forEach(function (a) { m[a.id] = a.name; });
    });
    return m;
  }

  function tally(agents) {
    var w = 0, n = 0;
    agents.forEach(function (a) {
      if (a.state === "working") w++;
      if (a.state === "waiting") n++;
    });
    return { working: w, waiting: n };
  }

  function howLong(at, since) {
    var d = Math.max(0, Math.round(at - since));
    return d < 60 ? d + " s" : Math.floor(d / 60) + " min";
  }

  function building(agents) {
    var lit = agents.filter(function (a) { return a.state === "working"; }).length;
    var kids = [el("rect", { class: "front", x: 20, y: 20, width: 160, height: 200 }),
                el("rect", { class: "door", x: 90, y: 180, width: 20, height: 40 })];
    agents.forEach(function (a, i) {
      kids.push(el("rect", {
        class: "win " + (WIN[a.state] || "dark"),
        x: 35 + (i % 4) * 35, y: 40 + Math.floor(i / 4) * 35, width: 20, height: 20
      }));
    });
    return el("svg", { class: "building", viewBox: "0 0 200 240", role: "img",
      label: lit + " of " + agents.length + " windows lit" }, kids);
  }

  function card(a, at) {
    return el("article", { class: "agent " + a.state },
      el("b", {}, a.name),
      el("span", { class: "state" }, WORD[a.state] || a.state),
      el("small", {}, howLong(at, a.since)),
      a.task ? el("p", { class: "task" }, a.task) : null,
      el("div", { class: "lines" }, (a.lines || []).map(function (l) { return el("span", {}, l); })),
      a.state === "waiting" && a.question ? el("p", { class: "ask" }, a.question) : null);
  }

  function group(g, at) {
    var t = tally(g.agents || []);
    return el("section", { class: "group" },
      el("h2", {}, g.name),
      el("small", {}, (g.agents || []).length + " agents, " + t.working + " working"),
      (g.agents || []).map(function (a) { return card(a, at); }));
  }

  function asks(board) {
    var list = board.asks || [];
    if (list.length === 0) return null;
    return el("div", { class: "asks" }, list.map(function (q) {
      var agentName = q.agent || "";
      return el("div", { class: "asking" },
        el("p", {},
          el("b", {}, agentName),
          " asks: ",
          q.question
        ),
        el("button", { class: "yes", act: "yes", ref: q.id, label: "Yes to " + agentName }, "Yes"),
        el("button", { class: "no", act: "no", ref: q.id, label: "No to " + agentName }, "No")
      );
    }));
  }

  var agents = [];
  (board.groups || []).forEach(function (g) { agents = agents.concat(g.agents || []); });
  var t = tally(agents);
  var names = who(board);
  var count = t.working + " working" + (t.waiting > 0 ? ", " + t.waiting + " needs you" : "");

  var head = el("header", {},
    el("h1", {}, board.title || "Your agents"),
    board.sample ? el("span", { class: "tag" }, "Sample data") : null,
    el("span", { class: "count" }, count),
    building(agents));

  var hands = el("div", { class: "hands" }, (board.handovers || []).map(function (h) {
    return el("p", { class: "hand" },
      el("span", { class: "from" }, names[h.from] || h.from),
      el("span", { class: "what" }, h.task),
      el("span", { class: "to" }, names[h.to] || h.to));
  }));

  var groups = (board.groups || []).length > 0
    ? el("div", { class: "groups" }, (board.groups || []).map(function (g) { return group(g, board.at); }))
    : el("div", { class: "groups" },
        el("div", { class: "card empty" }, "No agents yet. Start one: ",
          el("code", {}, 'python3 office.pyz watch "Scout" -- python3 my_agent.py')));

  var log = el("ol", { class: "log" }, (board.log || []).map(function (e) {
    return el("li", {}, e.text);
  }));

  var askSection = asks(board);
  var children = [head];
  if (askSection) children.push(askSection);
  children.push(hands, groups, log);

  return el("main", { class: "office" }, children);
};
