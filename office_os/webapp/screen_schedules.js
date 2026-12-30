"use strict";
window.OfficeScreens = window.OfficeScreens || {};

/**
 * Format a schedule string into plain words.
 * @param {string} schedule - e.g. "daily 09:00", "weekdays 18:30", "mon 10:00", "every 2h", "every 30m"
 * @returns {string} Human-readable schedule
 */
function formatSchedule(schedule) {
  const parts = schedule.split(" ");
  const type = parts[0];
  const value = parts[1];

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
      return "Every " + value.replace("h", " hours");
    }
    if (value.endsWith("m")) {
      return "Every " + value.replace("m", " minutes");
    }
  }
  return schedule;
}

/**
 * Format HH:MM time to H:MM AM/PM.
 * @param {string} time - "09:00" or "18:30"
 * @returns {string} "9:00 AM" or "6:30 PM"
 */
function formatTime(time) {
  const [h, m] = time.split(":").map(Number);
  const ampm = h >= 12 ? "PM" : "AM";
  const hour12 = h % 12 || 12;
  return hour12 + ":" + m.toString().padStart(2, "0") + " " + ampm;
}

/**
 * Create a line for a scheduled item or watch.
 * @param {Object} item - {schedule, state, next}
 * @returns {string}
 */
function makeLine(item) {
  const sched = formatSchedule(item.schedule);
  const suffix = item.state === "active" && item.next
    ? ". Next: " + item.next
    : ". Off";
  return sched + suffix;
}

/**
 * Create a list item for a scheduled task or watch.
 * @param {Object} item - {id, name, schedule, state, next}
 * @param {boolean} can - whether user can act
 * @returns {Array} Tree node
 */
function makeTaskItem(item, can) {
  const children = [
    ["div", {class: "grow"},
      ["b", {}, item.name],
      ["small", {}, makeLine(item)]
    ]
  ];

  if (can) {
    const isActive = item.state === "active";
    children.push([
      "button",
      {
        class: "switch",
        role: "switch",
        checked: isActive,
        label: item.name,
        ref: item.id,
        act: isActive ? "pause" : "resume"
      }
    ]);
  }

  return ["li", {}, ...children];
}

/**
 * Create a list item for a reminder.
 * @param {Object} rem - {id, text, when}
 * @param {boolean} can - whether user can act
 * @returns {Array} Tree node
 */
function makeReminderItem(rem, can) {
  const children = [
    ["div", {class: "grow"},
      rem.text,
      ["small", {}, rem.when]
    ]
  ];

  if (can) {
    children.push([
      "button",
      {
        class: "btn",
        act: "end-reminder",
        ref: rem.id
      },
      "Remove"
    ]);
  }

  return ["li", {}, ...children];
}

/**
 * Create the add-schedule form.
 * @param {Object} ui - {name, error}
 * @returns {Array} Tree node
 */
function makeForm(ui) {
  const children = [
    ["h2", {}, "Add a schedule"]
  ];

  if (ui.error) {
    children.push(["p", {role: "alert"}, ui.error]);
  }

  children.push(
    ["label", {for: "sc-name"}, "Name"],
    ["input", {id: "sc-name", value: ui.name || "", type: "text"}],
    ["label", {for: "sc-rule"}, "How often"],
    ["select", {id: "sc-rule"},
      ["option", {value: "daily"}, "Every day"],
      ["option", {value: "weekdays"}, "Weekdays"],
      ["option", {value: "mon"}, "Mondays"]
    ],
    ["label", {for: "sc-time"}, "Time"],
    ["input", {id: "sc-time", type: "time", value: "09:00"}],
    ["button", {class: "btn go", act: "add-schedule"}, "Add schedule"]
  );

  return ["form", {id: "newsched", act: "add-schedule", class: "card"}, ...children];
}

/**
 * Main screen function.
 * @param {Object} data - {can, scheduled, watches, reminders}
 * @param {Object} ui - {name, error}
 * @returns {Array} Tree
 */
window.OfficeScreens.schedules = function(data, ui) {
  const can = data.can;
  const scheduled = data.scheduled || [];
  const watches = data.watches || [];
  const reminders = data.reminders || [];

  const children = [
    ["h1", {}, "Schedules"]
  ];

  // Scheduled list (no heading)
  if (scheduled.length) {
    children.push([
      "ul", {class: "list"},
      ...scheduled.map(item => makeTaskItem(item, can))
    ]);
  }

  // Watches
  if (watches.length) {
    children.push(["h2", {}, "Watches"]);
    children.push([
      "ul", {class: "list"},
      ...watches.map(item => makeTaskItem(item, can))
    ]);
  }

  // Reminders
  if (reminders.length) {
    children.push(["h2", {}, "Reminders"]);
    children.push([
      "ul", {class: "list"},
      ...reminders.map(rem => makeReminderItem(rem, can))
    ]);
  }

  // Empty state
  if (!scheduled.length && !watches.length && !reminders.length) {
    children.push("Nothing is scheduled yet.");
  }

  // Add schedule form
  if (can) {
    children.push(makeForm(ui));
  }

  return ["div", {class: "col"}, ...children];
};
