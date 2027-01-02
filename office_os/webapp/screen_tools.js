"use strict";
window.OfficeScreens = window.OfficeScreens || {};

window.OfficeScreens.tools = (data, ui) => {
  const tools = (data && data.tools) || [];
  const openId = (ui && ui.open) || null;
  const openTool = tools.find(t => t.id === openId);

  if (!openTool) {
    const kids = [
      ["h1", {}, "Tools"],
      ["p", {class: "s"}, "Everything else Office does, in one place."]
    ];
    if (tools.length === 0) {
      kids.push(["p", {}, "No tools yet."]);
    } else {
      kids.push(["ul", {class: "list"}, ...tools.map(t => [
        "li", {},
        ["button", {class: "row", act: "tool", ref: t.id},
          ["b", {}, t.name],
          t.line || !(t.rows || []).length ? ["small", {}, t.line || "Nothing yet"] : null
        ]
      ])]);
    }
    return ["div", {class: "col"}, ...kids];
  }

  const kids = [
    ["button", {class: "btn", act: "close"}, "All tools"],
    ["h1", {}, openTool.name]
  ];
  if (openTool.line) kids.push(["p", {class: "s"}, openTool.line]);

  const rows = openTool.rows || [];
  if (rows.length === 0) {
    kids.push(["p", {}, openTool.empty || "Nothing here yet."]);
  } else {
    kids.push(["div", {class: "tablebox"}, [
      "table", {},
      ["thead", {}, ["tr", {}, ...openTool.columns.map(c => ["th", {}, c])]],
      ["tbody", {}, ...rows.map(r => ["tr", {}, ...r.map(c => ["td", {}, c == null ? "" : c])])]
    ]]);
  }
  return ["div", {class: "col"}, ...kids];
};
