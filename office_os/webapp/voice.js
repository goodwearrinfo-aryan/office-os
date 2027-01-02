"use strict";

(function () {
  let running = null;

  function getCtor() {
    return window.SpeechRecognition || window.webkitSpeechRecognition;
  }

  function able() {
    return !!getCtor();
  }

  function start(onWords, onEnd) {
    if (!able()) return false;
    if (running) {
      running.stop();
      running = null;
    }
    const Ctor = getCtor();
    const rec = new Ctor();
    rec.lang = "en-IN";
    rec.interimResults = true;
    rec.continuous = false;
    let ended = false;
    let why = "";
    rec.onresult = function (event) {
      const results = event.results;
      let text = "";
      let done = false;
      for (let i = 0; i < results.length; i++) {
        const item = results[i];
        if (item && item[0] && item[0].transcript) {
          text += item[0].transcript;
        }
        if (i === results.length - 1) {
          done = item.isFinal;
        }
      }
      text = text.replace(/\s+/g, " ").trim();
      onWords(text, done);
    };
    rec.onerror = function (event) {
      const err = event.error;
      if (err === "not-allowed" || err === "service-not-allowed") {
        why = "Your browser isn't letting Office listen. Allow the microphone, then try again.";
      } else if (err === "no-speech") {
        why = "I didn't hear anything.";
      } else if (err === "aborted") {
        why = "";
      } else {
        why = "Listening stopped. Type it instead.";
      }
    };
    rec.onend = function () {
      if (!ended && running === rec) {
        ended = true;
        onEnd(why);
        running = null;
      }
    };
    rec.start();
    running = rec;
    return true;
  }

  function stop() {
    if (running) {
      running.stop();
      running = null;
    }
  }

  window.OfficeVoice = { able: able, start: start, stop: stop };
})();
