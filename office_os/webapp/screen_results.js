"use strict";
window.OfficeScreens = window.OfficeScreens || {};

function isNumberCell(text) {
  return /^[₹\-]?[\d,]+(\.\d+)?$/.test(text.trim());
}

function parseMarkdown(text) {
  const lines = text.split("\n");
  const blocks = [];
  let listItems = [];

  function flushList() {
    if (listItems.length > 0) {
      blocks.push(["ul", {}, ...listItems]);
      listItems = [];
    }
  }

  for (const line of lines) {
    const trimmed = line.trim();
    if (trimmed === "") continue;

    if (trimmed.startsWith("# ")) {
      flushList();
      blocks.push(["h3", {}, trimmed.substring(2)]);
    } else if (trimmed.startsWith("## ")) {
      flushList();
      blocks.push(["h3", {}, trimmed.substring(3)]);
    } else if (trimmed.startsWith("### ")) {
      flushList();
      blocks.push(["h3", {}, trimmed.substring(4)]);
    } else if (trimmed.startsWith("- ")) {
      listItems.push(["li", {}, trimmed.substring(2)]);
    } else {
      flushList();
      blocks.push(["p", {}, trimmed]);
    }
  }
  flushList();
  return blocks;
}

window.OfficeScreens.results = (data, ui) => {
  const rows = data.rows || [];
  const listItems = rows.map(r => [
    "li", {},
    ["button", {class: "grow", act: "open", ref: r.ref}, ["b", {}, r.title], ["small", {}, `${r.type} by ${r.by}, ${r.when}`]]
  ]);

  const emptyMessage = "Nothing is finished yet. Results show up here as Office works.";
  const listContent = rows.length === 0 ? [["li", {}, emptyMessage]] : listItems;

  const tree = [
    "div", {class: "col"},
    ["h1", {}, "Results"],
    ["ul", {class: "list"}, ...listContent]
  ];

  if (data.open !== null && data.open !== undefined) {
    const open = data.open;
    const head = open.head || [];
    const trows = open.rows || [];
    const text = open.text || "";
    const link = open.link || "";

    const sheetChildren = [
      ["h2", {}, open.title],
      ["button", {class: "btn", act: "close"}, "Close"]
    ];

    if (head.length > 0) {
      const thead = ["thead", {}, ["tr", {}, ...head.map(h => ["th", {}, h])]];
      const tbodyRows = trows.map(row => [
        "tr", {},
        ...row.map(cell => {
          const cellText = String(cell);
          const cls = isNumberCell(cellText) ? "n" : "";
          return ["td", {class: cls}, cellText];
        })
      ]);
      const tbody = ["tbody", {}, ...tbodyRows];
      const table = ["table", {}, thead, tbody];
      sheetChildren.push(["div", {class: "scroll"}, table]);
    }

    const mdBlocks = parseMarkdown(text);
    sheetChildren.push(...mdBlocks);

    if (link !== "") {
      sheetChildren.push(["a", {href: link}, "Open on GitHub"]);
    }

    sheetChildren.push(
      ["button", {class: "btn", act: "copy", ref: open.ref}, "Copy"],
      ["button", {class: "btn", act: "change", ref: open.ref}, "Ask for a change"]
    );

    const veil = [
      "div", {class: "veil"},
      ["div", {class: "sheet", role: "dialog", label: open.title}, ...sheetChildren]
    ];

    return [...tree, veil];
  }

  return tree;
};
