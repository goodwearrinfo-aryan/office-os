"use strict";
window.OfficeScreens = window.OfficeScreens || {};

/* The day's goal score: one line per team, hit or missed. Pure tree, no drawing. */
window.OfficeScreens.score = (data, ui) => {
  const teams = (data && data.teams) || [];
  const heading = ["h2", {}, data && data.scored ? "Today's score" : "Today so far"];
  if (!teams.length) {
    return ["div", {class: "score"}, heading, ["p", {}, "No goals for today yet."]];
  }
  const lines = teams.map((t) => {
    const hit = t.hit === true ? ["span", {class: "state"}, "Hit"]
      : t.hit === false ? ["span", {class: "state bad"}, "Missed"]
      : ["span", {class: "state"}, "Still open"];
    const now = t.now == null ? "no number yet" : t.now;
    const goal = t.target == null ? ", no goal set" : ", goal " + t.target;
    const kids = [["b", {}, t.team], hit, ["small", {}, t.number + ": " + now + goal]];
    if (t.hit === false && t.why) kids.push(["p", {}, t.why]);
    return ["li", {}].concat(kids);
  });
  return ["div", {class: "score"}, heading, ["ul", {class: "list"}].concat(lines)];
};
