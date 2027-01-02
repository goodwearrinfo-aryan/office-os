"use strict";
window.OfficeScreens = window.OfficeScreens || {};

window.OfficeScreens.approvals = function (data, ui) {
  const { cards, can, decided } = data;
  const editingRef = ui.editing;
  const marked = ui.marked || [];
  const simple = cards.filter(c => c.kind !== "question");   // a question has its own answers, so it is never part of "all"
  const ticked = simple.filter(c => marked.includes(c.ref));

  function countLine(n) {
    if (n === 0) return "Nothing waits for you.";
    if (n === 1) return "1 thing waits for your yes. Nothing goes out before that.";
    return n + " things wait for your yes. Nothing goes out before that.";
  }

  function buildMeta(card) {
    const pairs = [];
    if (card.from) pairs.push(["From", card.from]);
    if (card.to) pairs.push(["Goes to", card.to]);
    if (card.warning) pairs.push(["Know this", card.warning]);
    if (pairs.length === 0) return null;
    const children = [];
    for (const [label, value] of pairs) {
      children.push(["dt", {}, label]);
      children.push(["dd", {}, value]);
    }
    return ["dl", { class: "meta" }, ...children];
  }

  function buildButtons(card) {
    if (card.kind === "question") {
      const buttons = card.options.map(opt =>
        ["button", { class: "btn", act: "answer", ref: card.ref, value: opt }, opt]
      );
      return ["div", { class: "row" }, ...buttons];
    }
    const buttons = [
      ["button", { class: "btn go", act: "allow", ref: card.ref }, "Allow"],
      ["button", { class: "btn", act: "decline", ref: card.ref }, "Decline"]
    ];
    if (card.can_edit) {
      buttons.push(["button", { class: "btn", act: "edit", ref: card.ref }, "Change words"]);
    }
    return ["div", { class: "row" }, ...buttons];
  }

  function buildEditingUI(card) {
    return [
      ["label", { for: "edit-text" }, "Your words"],
      ["textarea", { id: "edit-text", value: card.text }],
      ["div", { class: "row" },
        ["button", { class: "btn", act: "save", ref: card.ref }, "Save the words"],
        ["button", { class: "btn", act: "unedit" }, "Cancel"]
      ]
    ];
  }

  function buildCard(card) {
    const isEditing = editingRef === card.ref;
    const children = [
      can && simple.length > 1 && card.kind !== "question" && !isEditing
        ? ["button", { class: "tick", role: "checkbox", act: "mark", ref: card.ref, checked: marked.includes(card.ref) }, ["i", {}], ["h3", {}, card.title]]
        : ["h3", {}, card.title],
      buildMeta(card),
      ["div", { class: "paper" }, card.text]
    ];

    if (can) {
      if (isEditing) {
        children.push(...buildEditingUI(card));
      } else {
        children.push(buildButtons(card));
      }
    } else {
      children.push(["div", {}, "Only an approver of this office can allow or decline this. You can read it."]);
    }
    return ["article", { class: "card" }, ...children.filter(Boolean)];
  }

  function buildDecided(item) {
    const children = [
      ["div", {}, item.title]
    ];
    if (item.undo) {
      const stampClass = item.choice === "allow" ? "stamp" : "stamp no";
      const stampText = item.choice === "allow" ? "Allowed" : "Declined";
      children.push(["div", { class: stampClass }, stampText]);
      children.push(["button", { class: "btn", act: "undo", ref: item.ref }, "Undo"]);
    }
    const choiceWord = item.choice === "allow" ? "Allowed" : "Declined";
    children.push(["small", {}, choiceWord + " by you on your " + item.device + ", " + item.when]);
    return ["div", { class: "done" }, ...children];
  }

  const mainChildren = [
    ["h1", {}, "Approvals"],
    ["p", {}, countLine(cards.length)]
  ];

  if (can && simple.length > 1) {
    const warned = ticked.filter(c => c.warning).length, n = ticked.length;
    mainChildren.push(["div", { class: "many" }, ...(ui.sure && n
      ? [["p", {}, `Allow ${n === 1 ? "this one" : "these " + n}?` + (warned ? ` ${warned} of them ${warned === 1 ? "has" : "have"} a warning.` : "") + " You have ten seconds to undo each."],
        ["div", { class: "row" }, ["button", { class: "btn go", act: "many-yes" }, `Yes, allow ${n}`], ["button", { class: "btn", act: "many-no" }, "Not now"]]]
      : [["div", { class: "row" },
        ["button", { class: "btn", act: "mark-all" }, n === simple.length ? "Clear all" : "Select all"],
        n ? ["button", { class: "btn go", act: "many" }, `Allow ${n}`] : null,
        n ? ["button", { class: "btn", act: "many-decline" }, `Decline ${n}`] : null]])]);
  }

  for (const card of cards) {
    mainChildren.push(buildCard(card));
  }

  for (const item of decided) {
    mainChildren.push(buildDecided(item));
  }

  return ["div", { class: "col" }, ...mainChildren];
};
