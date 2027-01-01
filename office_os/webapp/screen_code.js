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
  const find = (ui.find || "").trim().toLowerCase();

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
    }, t.charAt(0).toUpperCase() + t.slice(1),
    t === "changes" && changedCount > 0 ? ["span", { class: "n" }, changedCount] : null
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
    content = ["div", { class: "cchat" },
      chat.length ? null : ["p", { class: "s" }, "Open a file, then say what should change. The worker changes only that file, and only in your copy."],
      ...messages,
      running ? ["p", { class: "s busy" }, "Working on it. This takes a minute or two."] : null, fixit,
      ["label", { for: "code-say" }, open ? `Say what to change in ${open.path}` : "Say what to change"],
      ["textarea", { id: "code-say", rows: 3, maxlength: 2000 }],
      ["div", { class: "row" },
        ["button", { class: "btn go", act: "send", ref: open ? open.path : "", disabled: running }, "Send"],
        open ? null : ["button", { class: "btn", act: "tab", ref: "files" }, "Open a file"]]
    ];
  } else if (tab === "files") {
    const changed = changes.map(c => c.path);
    const fits = files.filter(f => !find || f.toLowerCase().includes(find));
    fits.sort((a, b) => changed.includes(b) - changed.includes(a));
    const fileButtons = fits.slice(0, 40).map(f => [
      "button", {
        class: "file",
        act: "file",
        ref: f,
        pressed: !!open && open.path === f
      }, changed.includes(f) ? ["i", {}] : null, ["span", {}, f]
    ]);
    let edit;
    if (open) {
      const lines = (open.text || "").split("\n").length;
      edit = ["div", { class: "edit" },
        ["label", { for: "code-text" }, open.path],
        ["textarea", { id: "code-text", rows: Math.min(lines + 1, 4000), value: open.text || "", disabled: !!data.locked }],
        data.locked ? ["p", { class: "s" }, "This is one of Office's safety files. You can read it here, but not change it."] : ["div", { class: "row" },
          ["button", { class: "btn go", act: "save", ref: open.path, disabled: running }, "Save"],
          ["button", { class: "btn", act: "tab", ref: "chat" }, "Ask the worker"],
          ["small", {}, ui.unsaved ? "Not saved yet" : ""]]
      ];
    } else {
      edit = ["div", { class: "edit" }, "Pick a file to open it."];
    }
    content = ["div", { class: "cfiles" },
      ["div", { class: "cfind" },
        ["label", { for: "code-find" }, "Find a file"],
        ["input", { id: "code-find", type: "search", value: ui.find || "", placeholder: "part of its name" }],
        ["div", { class: "files", role: "group", label: "Files" }, ...fileButtons],
        ["small", {}, fits.length > 40 ? `${fits.length - 40} more. Type part of the name.` : fits.length ? "" : "No file has that in its name."]],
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
          ["div", { class: "diff" }, ...lines],
          ["button", { class: "btn", act: "back", ref: c.path, disabled: running }, "Put this file back"]
        ];
      });
      content = ["div", { class: "cchanges" }, ...diffs];
    }
  } else if (tab === "tests") {
    let outText;
    if (tests.state === "running") outText = "Running on GitHub";
    else if (tests.state === "passed") outText = `Checks on GitHub: ${tests.passed} passed, ${tests.failed} failed`;
    else if (tests.state === "failed") outText = `Checks on GitHub: ${tests.passed} passed, ${tests.failed} failed${tests.why ? "; " + tests.why : ""}`;
    else outText = "Not run yet";
    const runBtn = tests.state !== "running" ? [
      "button", { class: "btn", act: "test" }, "Run tests"
    ] : null;
    content = ["div", { class: "ctests" },
      ["pre", { class: "out" }, outText],
      runBtn,
      ["p", { class: "s" }, "Running the tests puts your changes in a draft on GitHub, which anyone can read. The tests run there, without Office's keys, and nothing merges until you merge it on GitHub."],
      pr ? ["div", { class: "row" }, ["a", { href: pr.url, class: "btn link" }, `Open draft PR ${pr.number}`],
        ["button", { class: "btn", act: "fresh" }, "Start a new change"]] : null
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
        ["span", {}, "The tests passed."],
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
