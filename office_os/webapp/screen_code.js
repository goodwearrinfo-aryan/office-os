"use strict";
window.OfficeScreens = window.OfficeScreens || {};

window.OfficeScreens.code = (data, ui) => {
  const tab = ui.tab || "chat";
  const worker = data.worker || "";
  const branch = data.branch || "";
  const running = data.running || false;
  const tests = data.tests || { state: "none", passed: 0, failed: 0, why: "" };
  const pr = data.pr;
  const changes = data.changes || [];
  const files = data.files || [];
  const open = data.open;
  const chat = data.chat || [];
  const confirm = ui.confirm || false;

  const chead = ["div", { class: "chead" },
    ["h1", {}, "Code"],
    ["p", {}, `${worker} on ${branch}`]
  ];

  const changedCount = changes.length;
  const tabs = ["chat", "files", "changes", "tests"].map(t => [
    "button", {
      role: "tab",
      class: "tab",
      act: "tab",
      ref: t,
      selected: t === tab
    }, t === "changes" && changedCount > 0
      ? ["span", { class: "n" }, changedCount]
      : t.charAt(0).toUpperCase() + t.slice(1)
  ]);

  const ctabs = ["div", { class: "ctabs", role: "tablist" }, ...tabs];

  let content;
  if (tab === "chat") {
    const messages = chat.map(m => [
      "div", { class: m.who === "you" ? "me" : "dost" }, m.text
    ]);
    const fixit = running ? [
      "div", { class: "fixit" },
      ["button", { class: "btn bad", act: "stop", ref: worker }, "Stop"],
      ["label", { for: "fix-text" }, "What should it do differently?"],
      ["textarea", { id: "fix-text" }],
      ["button", { class: "btn", act: "lesson" }, "Save as a lesson"]
    ] : null;
    content = ["div", { class: "cchat" }, ...messages, fixit,
      ["label", { for: "code-say" }, "Say"],
      ["textarea", { id: "code-say" }],
      ["button", { class: "btn go", act: "send" }, "Send"]
    ];
  } else if (tab === "files") {
    const fileButtons = files.map(f => [
      "button", {
        class: "file",
        act: "file",
        ref: f,
        pressed: open && open.path === f
      }, f
    ]);
    let edit;
    if (open) {
      const lines = (open.text || "").split("\n").length;
      edit = ["div", { class: "edit" },
        ["label", { for: "code-text" }, open.path],
        ["textarea", { id: "code-text", rows: lines, value: open.text || "" }],
        ["button", { class: "btn", act: "save", ref: open.path }, "Save"]
      ];
    } else {
      edit = ["div", { class: "edit" }, "Pick a file to open it."];
    }
    content = ["div", { class: "cfiles" },
      ["div", { class: "files" }, ...fileButtons],
      edit
    ];
  } else if (tab === "changes") {
    if (changes.length === 0) {
      content = ["div", { class: "cchanges" }, "No changes yet."];
    } else {
      const diffs = changes.map(c => {
        const lines = (c.lines || []).map(l => {
          const cls = l.kind || "gap";
          const num = l.old !== null ? l.old : (l.new !== null ? l.new : "");
          return ["div", { class: cls },
            ["span", { class: "num" }, num],
            ["span", { class: "txt" }, l.text || (cls === "gap" ? "Unchanged lines" : "")]
          ];
        });
        return ["div", { class: "cfile" },
          ["b", {}, c.path],
          ["small", {}, `${c.added || 0} added, ${c.removed || 0} removed`],
          ["div", { class: "diff" }, ...lines]
        ];
      });
      content = ["div", { class: "cchanges" }, ...diffs];
    }
  } else if (tab === "tests") {
    let outText;
    if (tests.state === "running") outText = "Running on GitHub";
    else if (tests.state === "passed") outText = `${tests.passed} passed, ${tests.failed} failed`;
    else if (tests.state === "failed") outText = `${tests.passed} passed, ${tests.failed} failed${tests.why ? "; " + tests.why : ""}`;
    else outText = "Not run yet";
    const runBtn = tests.state !== "running" ? [
      "button", { class: "btn", act: "test" }, "Run tests"
    ] : null;
    content = ["div", { class: "ctests" },
      ["pre", { class: "out" }, outText],
      runBtn
    ];
  }

  let cbar = null;
  const testsPassed = tests.state === "passed";
  const hasChanges = changes.length > 0;
  if (testsPassed && !running && hasChanges) {
    if (!pr) {
      cbar = ["div", { class: "cbar" },
        ["button", { class: "btn go", act: "review" }, "Send for review"]
      ];
    } else if (!confirm) {
      cbar = ["div", { class: "cbar" },
        ["a", { href: pr.url, class: "pr" }, `Draft PR ${pr.number}`],
        ["button", { class: "btn", act: "merge" }, "Merge into main"]
      ];
    } else {
      cbar = ["div", { class: "cbar" },
        "Merge into main?",
        ["button", { class: "btn", act: "merge-yes" }, "Yes, merge"],
        ["button", { class: "btn", act: "merge-no" }, "Not now"]
      ];
    }
  }

  return ["div", { class: "code" }, chead, ctabs, content, cbar].filter(Boolean);
};
