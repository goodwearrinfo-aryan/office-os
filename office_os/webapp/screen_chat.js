"use strict";
window.OfficeScreens = window.OfficeScreens || {};

window.OfficeScreens.chat = (data, ui) => {
  const { messages, waiting, can } = data;
  const { draft, busy } = ui;

  const logChildren = [];

  if (messages.length === 0) {
    logChildren.push(["p", { class: "s" }, "Ask Dost for anything. Office's workers do it, and you say yes before it goes out."]);
  } else {
    for (const msg of messages) {
      if (msg.role === "owner") {
        logChildren.push(["div", { class: "me" }, msg.text]);
      } else if (msg.role === "dost") {
        logChildren.push(["div", { class: "dost" }, ["b", {}, "Dost"], msg.text]);
      }
    }
  }

  if (busy) {
    logChildren.push(["p", { class: "s" }, "Dost is thinking"]);
  }

  const children = [
    ["div", { class: "log", role: "log", label: "Chat with Dost" }, ...logChildren]
  ];

  if (waiting > 0) {
    const text = waiting === 1 ? "1 thing waits for your yes" : `${waiting} things wait for your yes`;
    children.push(["a", { href: "#approvals" }, text]);
  }

  if (can) {
    const chipTexts = [
      "What needs me?",
      "What did Office finish today?",
      "Draft a payment reminder"
    ];
    const chips = chipTexts.map(t => ["button", { type: "button", act: "ask", ref: t }, t]);

    const formChildren = [
      ["div", { class: "chips" }, ...chips],
      ["div", { class: "box" }, [
        "textarea", {
          id: "text",
          rows: 1,
          maxlength: 2000,
          label: "Message Dost",
          placeholder: "Message Dost",
          value: draft
        }
      ], ["button", {
        class: "ico send",
        type: "submit",
        label: "Send",
        disabled: busy
      }, [
        "svg", { viewBox: "0 0 24 24" },
        ["path", { d: "M12 19V5M6 11l6-6 6 6" }]
      ]]]
    ];

    children.push(["form", { id: "ask", act: "say" }, ...formChildren]);
  } else {
    children.push(["p", { class: "s" }, "You can look at this office. Only its owner can ask for work."]);
  }

  return ["div", { class: "chat" }, ...children];
};
