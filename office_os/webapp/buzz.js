"use strict";
(function () {
  // Office news as browser notices, only while Office is in the background.
  function state() {
    if (!window.Notification || !window.navigator || !window.navigator.serviceWorker) return "off";
    if (window.Notification.permission === "granted") return "on";
    if (window.Notification.permission === "denied") return "blocked";
    return "ask";
  }

  async function ask() {
    if (state() === "ask") await window.Notification.requestPermission();
    return state();
  }

  function told() {
    try {
      const old = JSON.parse(localStorage.getItem("office-buzz"));
      if (Array.isArray(old)) return old;
    } catch (e) { /* a broken memory starts fresh */ }
    return [];
  }

  async function show(list) {
    if (state() !== "on" || document.visibilityState !== "hidden") return 0;
    const seen = told();
    let count = 0;
    for (const n of list) {
      if (seen.indexOf(n.key) !== -1) continue;
      const reg = await window.navigator.serviceWorker.ready;
      await reg.showNotification(n.title, {body: n.body, tag: n.key, data: {open: n.open}});
      seen.push(n.key);
      count++;
    }
    if (count) {
      localStorage.setItem("office-buzz", JSON.stringify(seen.slice(-200)));
    }
    return count;
  }

  window.OfficeBuzz = {state: state, ask: ask, show: show};
})();
