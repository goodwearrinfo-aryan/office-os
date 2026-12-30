"use strict";
window.OfficeScreens = window.OfficeScreens || {};

window.OfficeScreens.terminals = (data, ui) => {
  const terminals = data.terminals || [];
  const why_not = data.why_not || "";
  const openId = ui.open;

  const stateWord = (state) => {
    switch (state) {
      case "running": return "Running";
      case "finished": return "Finished";
      case "failed": return "Failed";
      case "ended": return "Ended";
      default: return state;
    }
  };

  const makeTerm = (t, showAllLines) => {
    const isRunning = t.state === "running";
    const isRestarted = t.state === "restarted";
    const isMine = t.mine;
    const linesToShow = showAllLines ? t.lines : t.lines.slice(-8);
    const children = [];

    // Header
    children.push(["div", {class: "term-head"},
      ["span", {class: "term-name"}, t.name],
      ["span", {class: "term-title"}, t.title],
      ["span", {class: "term-state"}, stateWord(t.state)]
    ]);

    // Missed lines
    if (t.missed > 0) {
      children.push(["p", {class: "missed"}, `${t.missed} new lines`]);
    }

    // Restarted message
    if (isRestarted) {
      children.push(["p", {class: "restarted"}, "The cloud machine restarted, so this one ended. Its log is kept."]);
    }

    // Output
    children.push(["pre", {class: "out"}, ...linesToShow.map(l => [l.text, "\n"])]);

    // Cursor for running
    if (isRunning && !showAllLines) {
      children.push(["span", {class: "cursor"}, "_"]);
    }

    // Buttons for list view (ui.open === null)
    if (!showAllLines) {
      children.push(["button", {class: "btn go", act: "open", ref: String(t.id)}, "Open"]);
      if (isRunning) {
        children.push(["button", {act: "pause", ref: String(t.id)}, "Pause"]);
        children.push(["button", {class: "bad", act: "stop", ref: String(t.id)}, "Stop"]);
      }
    } else {
      // Full screen view
      children.unshift(["button", {class: "btn back", act: "close", ref: String(t.id)}, "All terminals"]);
      if (t.cut) {
        children.push(["p", {class: "cut"}, "Older lines are in the job's log."]);
      }

      if (isRunning) {
        if (isMine) {
          // Owner's terminal
          children.push(["label", {for: "type-text"}, "Type"]);
          children.push(["input", {id: "type-text", type: "text"}]);
          children.push(["button", {act: "type", ref: String(t.id)}, "Run"]);
          children.push(["button", {act: "stop", ref: String(t.id)}, "Stop"]);
          children.push(["button", {act: "back", ref: String(t.id)}, "Hand back"]);
          children.push(["div", {class: "keys"},
            ["button", {act: "key", ref: "tab"}, "Tab"],
            ["button", {act: "key", ref: "ctrl"}, "Ctrl"],
            ["button", {act: "key", ref: "esc"}, "Esc"],
            ["button", {act: "key", ref: "up"}, "Up"],
            ["button", {act: "key", ref: "down"}, "Down"],
            ["button", {act: "key", ref: "left"}, "Left"],
            ["button", {act: "key", ref: "right"}, "Right"],
            ["button", {act: "key", ref: "paste"}, "Paste"]
          ]);
        } else {
          // Worker's terminal
          children.push(["label", {for: "tell-text"}, "Correction"]);
          children.push(["input", {id: "tell-text", type: "text"}]);
          children.push(["button", {act: "tell", ref: String(t.id)}, "Send correction"]);
          children.push(["button", {act: "pause", ref: String(t.id)}, "Pause"]);
          children.push(["button", {class: "bad", act: "stop", ref: String(t.id)}, "Stop"]);
          if (why_not === "") {
            children.push(["button", {act: "take", ref: String(t.id)}, "Take over"]);
          }
        }
      }
    }

    return ["div", {class: "term"}, ...children];
  };

  const children = [
    ["h1", {}, "Terminals"]
  ];

  if (openId !== null) {
    // Full screen view - show only the open terminal
    const term = terminals.find(t => String(t.id) === String(openId));
    if (term) {
      children.push(makeTerm(term, true));
    }
  } else {
    // List view
    if (why_not === "") {
      children.push(["button", {class: "btn go", act: "new"}, "New terminal"]);
    } else {
      children.push(["p", {}, why_not]);
    }

    if (terminals.length === 0) {
      children.push(["p", {}, "No terminal is running."]);
    } else {
      const termChildren = terminals.map(t => makeTerm(t, false));
      children.push(["div", {class: "tgrid"}, ...termChildren]);
    }
  }

  return ["div", {class: "terms dk"}, ...children];
};
