"use strict";
window.OfficeScreens = window.OfficeScreens || {};

window.OfficeScreens.work = (data, ui) => {
  const { frozen, at_work, workers, jobs } = data;
  const pickedName = ui.picked == null ? null : ui.picked;
  const workerByName = Object.fromEntries(workers.map(w => [w.name, w]));

  const fmtTime = sec => sec < 60 ? "just now" : Math.floor(sec / 60) + " min";

  const busyGlass = () => [
    "span", { class: "glass" },
    ["svg", { viewBox: "0 0 60 44" },
      ["path", { d: "M0 0h60v44H0z", fill: "#ffd23f" }],
      ["path", { d: "M0 0h60v44H0z", fill: "#ffe68c" }],
      ["circle", { cx: "30", cy: "18", r: "6", fill: "#12142a" }],
      ["path", { d: "M20 24h20v16H20z", fill: "#12142a" }],
      ["rect", { x: "22", y: "10", width: "16", height: "8", fill: "#2138d6" }]
    ]
  ];

  const freeGlass = () => [
    "span", { class: "glass" },
    ["svg", { viewBox: "0 0 60 44" },
      ["path", { d: "M0 0h60v44H0z", fill: "#16259a" }],
      ["rect", { x: "0", y: "0", width: "60", height: "22", fill: "#3a4fdc" }]
    ]
  ];

  const signText = frozen ? "Frozen" : `${at_work} of ${workers.length} at work`;
  const sign = ["div", { class: "sign" },
    ["b", {}, "Office"],
    ["span", {}, signText]
  ];

  const floors = ["div", { class: "floors" },
    ...workers.map(w => {
      const isPicked = pickedName === w.name;
      const label = w.busy
        ? `${w.name}, working on ${w.title}`
        : `${w.name}, free`;
      const glass = w.busy ? busyGlass() : freeGlass();
      return [
        "button", {
          class: "win",
          act: "desk",
          ref: w.name,
          label: label,
          pressed: isPicked
        },
        w.name,
        glass
      ];
    })
  ];

  let streetLine;
  if (frozen) {
    streetLine = "Everyone has stopped. Nothing was lost.";
  } else if (pickedName === null) {
    streetLine = "Tap a window to see what that worker is doing.";
  } else {
    const pw = workerByName[pickedName];
    if (pw && pw.busy) {
      streetLine = `${pw.name}, ${pw.title}, ${pw.step}, ${fmtTime(pw.seconds)}`;
    } else {
      streetLine = `${pickedName} is free and takes the next job that fits.`;
    }
  }
  const street = ["div", { class: "street" },
    ["p", {}, streetLine],
    ["div", { class: "door" }]
  ];

  const building = ["div", { class: "building" }, sign, floors, street];

  const can = ui.can !== false;
  const opened = (job, key) => {
    const go = (act, words, kind) => ["button", { class: "btn" + (kind ? " " + kind : ""), act: act, ref: job.id }, words];
    const row = {
      working: [go("watch", "Watch its terminal", "go"), can ? go("stop-job", "Stop", "bad") : null],
      waiting: [can ? go("first", "Start next", "go") : null],
      failed: [can ? go("again", "Try again", "go") : null],
      finished: [go("result", "Open the result", "go")]
    }[key];
    return ["div", { class: "jobrow" },
      ["p", { class: "s" }, { working: job.worker ? job.worker + " is on it." : "Running now.", waiting: "Waits for a free worker.",
        failed: job.why || "It didn't pass its tests.", finished: job.worker ? "Made by " + job.worker + "." : "Finished." }[key]],
      ["div", { class: "row" }, ...row]];
  };

  const jobGroups = [];
  const groupOrder = [
    { key: "working", title: "Working now" },
    { key: "waiting", title: "Waiting" },
    { key: "failed", title: "Failed" },
    { key: "finished", title: "Finished today" }
  ];
  let anyJobs = false;
  for (const g of groupOrder) {
    const list = jobs[g.key];
    if (list && list.length) {
      anyJobs = true;
      jobGroups.push(
        ["h2", {}, g.title],
        ["ul", { class: "list" },
          ...list.map(job => [
            "li", {},
            ["button", {
              class: "grow",
              act: "job",
              ref: job.id,
              pressed: String(ui.job) === String(job.id)
            },
              ["b", {}, job.title],
              ["small", {}, job.why || job.worker],
              ["span", { class: "state" + (g.key === "failed" ? " bad" : "") }]
            ],
            String(ui.job) === String(job.id) ? opened(job, g.key) : null
          ])
        ]
      );
    }
  }

  const content = [
    ["h1", {}, "Work"],
    building
  ];
  if (anyJobs) {
    content.push(...jobGroups);
  } else {
    content.push("Nothing is running. Ask Dost for something in Chat.");
  }

  return ["div", { class: "col" }, ...content];
};
