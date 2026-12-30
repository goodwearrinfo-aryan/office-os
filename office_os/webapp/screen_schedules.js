"use strict";
window.OfficeScreens = window.OfficeScreens || {};

window.OfficeScreens.schedules = (data, ui) => {
  const { can, scheduled = [], watches = [], reminders = [] } = data;
  const { error = "", name = "" } = ui || {};

  const children = [];

  children.push(["h1", {}, "Schedules"]);

  const hasScheduled = scheduled.length > 0;
  const hasWatches = watches.length > 0;
  const hasReminders = reminders.length > 0;

  if (hasScheduled) {
    children.push(["ul", { class: "list" }, ...scheduled.map(task => makeTaskItem(task, can))]);
  }

  if (hasWatches) {
    children.push(["h2", {}, "Watches"]);
    children.push(["ul", { class: "list" }, ...watches.map(watch => makeTaskItem(watch, can))]);
  }

  if (hasReminders) {
    children.push(["h2", {}, "Reminders"]);
    children.push(["ul", { class: "list" }, ...reminders.map(rem => makeReminderItem(rem, can))]);
  }

  if (!hasScheduled && !hasWatches && !hasReminders) {
    children.push("Nothing is scheduled yet.");
  }

  if (can) {
    children.push(makeAddScheduleForm(error, name));
  }

  return ["div", { class: "col" }, ...children];
};

function makeTaskItem(item, can) {
  const { id, name, schedule, state, next } = item;
  const isActive = state === "active";
  const line = formatSchedule(schedule) + (isActive ? ". Next: " + next : ". Off");

  const grow = ["div", { class: "grow" },
    ["b", {}, name],
    ["small", {}, line]
  ];

  const children = [grow];

  if (can) {
    children.push(["button", {
      class: "switch",
      role: "switch",
      checked: isActive,
      label: name,
      ref: id,
      act: isActive ? "pause" : "resume"
    }]);
  }

  return ["li", {}, ...children];
}

function makeReminderItem(rem, can) {
  const { id, text, when } = rem;
  const children = [["div", { class: "grow" }, ["b", {}, text], ["small", {}, when]]];

  if (can) {
    children.push(["button", {
      class: "btn",
      act: "end-reminder",
      ref: id
    }, "Remove"]);
  }

  return ["li", {}, ...children];
}

function makeAddScheduleForm(error, name) {
  const children = [
    ["h2", {}, "Add a schedule"]
  ];

  if (error) {
    children.push(["p", { role: "alert" }, error]);
  }

  children.push(
    ["label", { for: "sc-name" }, "Name"],
    ["input", { id: "sc-name", value: name }],
    ["label", { for: "sc-rule" }, "How often"],
    ["select", { id: "sc-rule" },
      ["option", { value: "daily" }, "Every day"],
      ["option", { value: "weekdays" }, "Weekdays"],
      ["option", { value: "mon" }, "Mondays"]
    ],
    ["label", { for: "sc-time" }, "Time"],
    ["input", { id: "sc-time", type: "time", value: "09:00" }],
    ["button", { class: "btn go", act: "add-schedule" }, "Add schedule"]
  );

  return ["form", { id: "newsched", act: "add-schedule", class: "card" }, ...children];
}

function formatSchedule(schedule) {
  const [type, value] = schedule.split(" ");

  if (type === "daily") {
    return "Every day at " + formatTime(value);
  }
  if (type === "weekdays") {
    return "Every weekday at " + formatTime(value);
  }
  if (type === "mon") {
    return "Every Monday at " + formatTime(value);
  }
  if (type === "every") {
    if (value.endsWith("h")) {
      const n = value.slice(0, -1);
      return "Every " + n + " hour" + (n === "1" ? "" : "s");
    }
    if (value.endsWith("m")) {
      const n = value.slice(0, -1);
      return "Every " + n + " minute" + (n === "1" ? "" : "s");
    }
  }
  return schedule;
}

function formatTime(time) {
  const [h, m] = time.split(":").map(Number);
  const hour12 = h % 12 || 12;
  const ampm = h < 12 ? "AM" : "PM";
  return hour12 + ":" + String(m).padStart(2, "0") + " " + ampm;
}
