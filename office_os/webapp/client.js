"use strict";

(function () {
  const etagCache = new Map();

  async function request(path, options = {}) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const headers = { ...options.headers };
      if (options.method !== "POST") {
        const cached = etagCache.get(path);
        if (cached) headers["If-None-Match"] = cached;
      }
      const response = await fetch(path, {
        ...options,
        credentials: "same-origin",
        signal: controller.signal,
        headers,
      });
      clearTimeout(timeout);
      if (response.status === 304) {
        return etagCache.get(path + ":data");
      }
      if (!response.ok) {
        const code = response.status === 401 ? "signed-out" : "failed";
        const err = new Error(response.statusText);
        err.code = code;
        throw err;
      }
      const etag = response.headers.get("ETag");
      const data = await response.json();
      if (etag) {
        etagCache.set(path, etag);
        etagCache.set(path + ":data", data);
      }
      return data;
    } catch (e) {
      clearTimeout(timeout);
      if (e.name === "AbortError") {
        const err = new Error("timeout");
        err.code = "offline";
        throw err;
      }
      if (!e.code) {
        const err = new Error("network error");
        err.code = "offline";
        throw err;
      }
      throw e;
    }
  }

  async function getWork() {
    return request("api/app/work");
  }

  async function getApprovals() {
    return request("api/app/approvals");
  }

  async function decide(ref, choice, revision) {
    return request("api/app/decide", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ref, choice, revision }),
    });
  }

  async function say(text) {
    return request("api/app/say", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
  }

  function poll(onWork, onError) {
    let stopped = false;
    let errorCount = 0;
    let timer = 0;   // one timer only, so coming back to the page never starts a second round of asking
    let lastVisible = document.visibilityState === "visible";

    async function tick() {
      clearTimeout(timer);
      if (stopped) return;
      try {
        const data = await getWork();
        const atWork = data.at_work ?? 0;
        onWork(data);
        errorCount = 0;
        let delay = atWork > 0 ? 4000 : 15000;
        if (document.visibilityState === "hidden") delay = 60000;
        clearTimeout(timer);
        timer = setTimeout(tick, delay);
      } catch (e) {
        onError(e);
        errorCount++;
        const backoff = Math.min(120000, 1000 * Math.pow(2, errorCount));
        clearTimeout(timer);
        timer = setTimeout(tick, backoff);
      }
    }

    function onVisibilityChange() {
      const nowVisible = document.visibilityState === "visible";
      if (nowVisible && !lastVisible && !stopped) {
        tick();
      }
      lastVisible = nowVisible;
    }

    document.addEventListener("visibilitychange", onVisibilityChange);
    tick();

    return function stop() {
      stopped = true;
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }

  window.Office = { getWork, getApprovals, decide, say, poll };
})();
