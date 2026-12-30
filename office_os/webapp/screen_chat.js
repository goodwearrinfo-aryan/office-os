"use strict";
window.OfficeScreens = window.OfficeScreens || {};
window.OfficeScreens.chat = (data, ui) => {
  const { messages, waiting, can } = data;
  const { draft, busy } = ui;

  // Build log children
  const logChildren = [];
  if (messages.length > 0) {
    messages.forEach(m => {
      if (m.role === "owner") {
        logChildren.push(["div", { class: "me" }, m.text]);
      } else {
        logChildren.push(["div", { class: "dost" }, ["b", {}, "Dost"], m.text]);
      }
    });
  } else {
    // No messages: show appropriate sentence
    if (can) {
      logChildren.push("Ask Dost for anything. Office's workers do it, and you say yes before it goes out.");
    } else {
      logChildren.push("You can look at this office. Only its owner can ask for work.");
    }
  }

  // Busy indicator inside log
  if (busy) {
    logChildren.push(["p", { class: "s" }, "Dost is thinking"]);
  }

  const logDiv = ["div", { class: "log", role: "log", label: "Chat with Dost" }, ...logChildren];

  // Root children start with log
  const rootChildren = [logDiv];

  // Waiting link
  if (waiting > 0) {
    const waitingText = waiting === 1 ? "1 thing waits for your yes" : `${waiting} things wait for your yes`;
    rootChildren.push(["a", { href: "#approvals" }, waitingText]);
  }

  // Form when can is true
  if (can) {
    // Three chips
    const chipTexts = [
      "What needs me?",
      "What did Office finish today?",
      "Draft a payment reminder"
    ];
    const chipButtons = chipTexts.map(text => [
      "button",
      { type: "button", act: "ask", ref: text },
      text
    ]);
    const divChips = ["div", { class: "chips" }, ...chipButtons];

    // Textarea in a div.box
    const textarea = [
      "textarea",
      {
        id: "text",
        rows: 1,
        maxlength: 2000,
        label: "Message Dost",
        placeholder: "Message Dost",
        value: draft
      },
      draft
    ];
    const divBox = ["div", { class: "box" }, textarea];

    // Send button with up-arrow SVG
    const svg = [
      "svg",
      { viewBox: "0 0 24 24" },
      [
        ["path", { d: "M7.41 8.59L12 13.17l4.59-4.58L18 10l-6 6-6-6 1.41-1.41z" }],
        ["path", { d: "M0 0h24v24H0z", fill: "none" }]
      ]
    ];
    const sendBtn = [
      "button",
      { class: "ico.send", type: "submit", disabled: busy, label: "Send" },
      svg
    ];

    const form = ["form", { id: "ask", act: "say" }, divChips, divBox, sendBtn];
    rootChildren.push(form);
  }

  return ["div", { class: "chat" }, ...rootChildren];
};
