"use strict";
window.OfficeScreens = window.OfficeScreens || {};

window.OfficeScreens.control = (data, ui) => {
  const nodes = data.nodes || [];
  const frozen = data.frozen || false;
  const at = data.at || "";
  const handovers = data.handovers || [];
  const view = ui.view || "tree";
  const picked = ui.picked || null;
  const find = ui.find || "";
  const only = ui.only || "all";

  const kinds = ["lead", "worker", "try", "helper", "mac_agent"];
  const relevant = nodes.filter(n => kinds.includes(n.kind));

  const countAll = relevant.length;
  const countWorking = relevant.filter(n => n.state === "working").length;
  const countNeed = relevant.filter(n => n.state === "needs_you").length;

  const stateWord = state => ({
    working: "Working",
    needs_you: "Needs your yes",
    idle: "Free",
    gone: "Not seen lately",
    not_connected: "Not connected"
  }[state] || state);

  const formatTime = seconds => {
    if (!seconds || seconds < 60) return "now";
    const mins = Math.floor(seconds / 60);
    return `${mins} min`;
  };

  const findNode = id => nodes.find(n => n.id === id);
  const getChildren = parentId => nodes.filter(n => n.parent === parentId);

  const viewButtons = ["tree", "orbit", "list"].map(v => [
    "button",
    { class: "btn", act: "view", ref: v, pressed: view === v },
    v.charAt(0).toUpperCase() + v.slice(1)
  ]);

  const findInput = [
    "input",
    { id: "ffind", act: "find", value: find, placeholder: "Find a worker", label: "Find a worker" }
  ];

  const freezeButton = frozen
    ? ["button", { class: "btn", act: "unfreeze" }, "Unfreeze all"]
    : ["button", { class: "btn", act: "freeze" }, "Freeze all"];

  const chip = (ref, label, count, pressed) => [
    "button",
    { class: "btn", act: "only", ref, pressed },
    label, ["b", {}, String(count)]
  ];

  const chips = [
    "div",
    { class: "fchips" },
    chip("all", "All", countAll, only === "all"),
    chip("working", "Working", countWorking, only === "working"),
    chip("need", "Need you", countNeed, only === "need")
  ];

  let zoom = null;
  if (view !== "list") {
    zoom = [
      "div",
      { class: "fzoom" },
      ["button", { class: "btn", act: "zoom", ref: "out", label: "Zoom out" }, "-"],
      ["button", { class: "btn", act: "zoom", ref: "in", label: "Zoom in" }, "+"],
      ["button", { class: "btn", act: "fit" }, "Fit"]
    ];
  }

  let panel = null;
  if (picked) {
    const node = findNode(picked);
    if (node) {
      panel = [
        "div",
        { class: "fpanel" },
        ["h2", {}, node.name],
        ["p", {}, node.doing || ""],
        ["p", {}, node.title || ""],
        ["p", {}, formatTime(node.seconds)],
        ["button", { class: "btn", act: "open", ref: node.id }, "Open terminal"],
        ["button", { class: "btn", act: "close" }, "Close"]
      ];
    }
  }

  let listViewChildren = [];
  if (view === "list") {
    const teams = nodes.filter(n => n.kind === "team");
    const dost = nodes.find(n => n.id === "dost");
    const helpers = dost ? getChildren(dost.id).filter(n => n.kind !== "team") : [];
    const mac = nodes.find(n => n.kind === "mac");

    const teamSections = teams.map(team => {
      const agents = getChildren(team.id);
      return [
        "h2", {}, team.name,
        ["ul", { class: "list" }, ...agents.map(agent => [
          "li", {},
          ["button", { class: "grow", act: "agent", ref: agent.id },
            ["b", {}, agent.name],
            ["small", {}, agent.title || stateWord(agent.state)]
          ]
        ])]
      ];
    });

    const helperSection = helpers.length > 0
      ? ["h2", {}, "Helpers", ["ul", { class: "list" }, ...helpers.map(h => [
          "li", {},
          ["button", { class: "grow", act: "agent", ref: h.id },
            ["b", {}, h.name],
            ["small", {}, h.title || stateWord(h.state)]
          ]
        ])]]
      : null;

    const macSection = mac
      ? ["h2", {}, mac.name + (mac.state === "not_connected" ? " Not connected" : "")]
      : null;

    listViewChildren = [...teamSections, helperSection, macSection].filter(Boolean);
  }

  let footText = "";
  if (frozen) {
    footText = "Everyone has stopped. Nothing was lost.";
  } else {
    const workingNode = nodes.find(n => n.state === "working");
    if (!workingNode) {
      footText = "Nothing is running right now.";
    } else if (handovers.length > 0) {
      const h = handovers[0];
      footText = `${h.title}: ${h.from} to ${h.to}`;
    }
  }

  const foot = [
    "div",
    { class: "ffoot" },
    ["p", {}, footText],
    ["p", {}, "Updated " + at]
  ];

  return [
    "div",
    { class: "fui" },
    ...viewButtons,
    findInput,
    freezeButton,
    chips,
    zoom,
    panel,
    ...listViewChildren,
    foot
  ].filter(Boolean);
};
