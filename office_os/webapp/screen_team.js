"use strict";

window.OfficeScreens = window.OfficeScreens || {};

window.OfficeScreens.team = (data) => {
  const { team, worker } = data;
  const isTeamView = worker === null || worker === undefined;

  // Helper to format seconds ago
  const fmtAgo = (sec) => {
    if (sec < 60) return `${sec} s ago`;
    const m = Math.floor(sec / 60);
    return `${m} min ago`;
  };

  // Helper to format busy duration
  const fmtBusy = (sec) => {
    if (sec < 60) return "just now";
    const m = Math.floor(sec / 60);
    return `${m} min`;
  };

  // Desk button for a worker in team view
  const deskBtn = (w) => {
    const cls = "deskb" + (w.busy ? " on" : "");
    const children = [
      ["b", {}, w.name],
      w.busy
        ? ["span", {}, w.title]
        : ["small", {}, w.paused ? "Paused" : "Free, takes the next job that fits"]
    ];
    return ["button", { class: cls, act: "worker", ref: w.name }, ...children];
  };

  // Team view
  if (isTeamView) {
    const goal = team.goal || { number: "", now: 0, target: 0 };
    const children = [
      ["button", { class: "back", act: "back", ref: "Mission control" }, "Mission control"],
      ["h1", {}, team.team],
      ["p", {}, team.does],
      ["p", {}, `Led by ${team.head}`],
      ["p", {}, `${team.waiting} waiting`],
      team.paused ? ["p", {}, "Paused"] : null,
      ["div", { class: "desks" }, ...team.workers.map(deskBtn)],
      ["h2", {}, "Today's goal"],
      ["p", {}, `${goal.number} ${goal.now} of ${goal.target}`],
      ["button", { class: "btn", act: "goal", ref: team.team }, "Change"],
      ["button", { class: "btn", act: team.paused ? "resume" : "pause", ref: `team:${team.team}` },
        team.paused ? "Unfreeze team" : "Freeze team"]
    ];
    return ["div", { class: "team" }, ...children.filter(Boolean)];
  }

  // Worker view
  const w = worker;
  const teamName = team.team;
  const workerInTeam = team.workers.find(x => x.name === w.name) || {};
  const isPaused = workerInTeam.paused || false;

  const children = [
    ["button", { class: "back", act: "back", ref: teamName }, teamName],
    ["h1", {}, w.name]
  ];

  if (w.busy) {
    children.push(
      ["b", {}, w.title],
      ["p", {}, fmtBusy(w.seconds)],
      w.tests ? ["p", {}, `${w.tests.passed} passed, ${w.tests.failed} failed`] : null,
      w.pr ? ["a", { class: "pr", act: "open", ref: w.pr.url }, `Draft PR ${w.pr.number}`] : null
    );
  }

  children.push(
    ["h2", {}, "Live log"],
    ["ul", { class: "lines" },
      ...(w.log.length
        ? w.log.map(entry => ["li", {}, `${fmtAgo(entry.seconds_ago)} ${entry.text}`])
        : [["li", {}, "Nothing logged yet"]])
    ]
  );

  if (w.busy) {
    children.push(
      ["div", { class: "tell" },
        ["label", { for: "tell-text" }, "Note"],
        ["textarea", { id: "tell-text", maxlength: 1000 }, ""],
        ["button", { class: "btn go", act: "tell", ref: w.job }, "Send note"],
        ["button", { class: "btn", act: "lesson", ref: w.job }, "Save as a lesson"]
      ]
    );
  } else {
    children.push(
      ["p", {}, `${w.name} is free and takes the next job that fits.`]
    );
  }

  // Worker pause/resume button
  children.push(
    ["button", { class: "btn", act: isPaused ? "resume" : "pause", ref: `worker:${w.name}` },
      isPaused ? "Unfreeze" : "Freeze"]
  );

  return ["div", { class: "team" }, ...children.filter(Boolean)];
};
