/* Basic Office: turn a board into real elements and keep the picture fresh.
   Only watches. Builds elements, never HTML strings. */
(function () {
  "use strict";

  var SVG_NS = "http://www.w3.org/2000/svg";
  var REFRESH_MS = 1000;

  /* Build one element spec: [tag, attrs, ...children]. */
  function buildElement(spec, inSvg) {
    var tag = spec[0];
    var attrs = spec[1] || {};
    var isSvg = inSvg || tag === "svg";
    var el = isSvg
      ? document.createElementNS(SVG_NS, tag)
      : document.createElement(tag);
    var key;
    for (key in attrs) {
      if (Object.prototype.hasOwnProperty.call(attrs, key)) {
        el.setAttribute(key === "label" ? "aria-label" : key, attrs[key]);
      }
    }
    addChildren(el, spec.slice(2), isSvg);
    return el;
  }

  /* Add child specs; a list of specs is an array whose first item is an array. */
  function addChildren(parent, kids, inSvg) {
    kids.forEach(function (kid) {
      if (kid === null || kid === undefined) {
        return;
      }
      if (Array.isArray(kid) && Array.isArray(kid[0])) {
        addChildren(parent, kid, inSvg);
        return;
      }
      if (Array.isArray(kid)) {
        parent.append(buildElement(kid, inSvg));
        return;
      }
      parent.append(document.createTextNode(String(kid)));
    });
  }

  /* Draw one board, replacing whatever was there. */
  function show(board) {
    var root = document.getElementById("office");
    var spec = window.OfficeView(board);
    root.replaceChildren(buildElement(spec, false));
  }

  /* Ask api/state, draw the answer, ask again a second later. */
  function tick() {
    fetch("api/state")
      .then(function (reply) { return reply.json(); })
      .then(function (board) {
        document.title = "Office";
        show(board);
        setTimeout(tick, REFRESH_MS);
      })
      .catch(function () {
        /* Keep the last picture; only the title says Office stopped. */
        document.title = "Office is not running";
        setTimeout(tick, REFRESH_MS);
      });
  }

  /* Play saved boards one a second, in a loop, asking nobody. */
  function playLoop() {
    var frames = window.OFFICE_FRAMES;
    var i = 0;
    var step = function () {
      show(frames[i]);
      i = (i + 1) % frames.length;
      setTimeout(step, REFRESH_MS);
    };
    step();
  }

  /* Add a click listener to a button element. */
  function addButtonListener(buttonSpec) {
    var btn = buildElement(buttonSpec, false);
    btn.addEventListener('click', function () {
      var act = btn.props.act;
      var ref = btn.props.ref;
      if (window.OFFICE_FRAMES) {
        // No asks to answer, just rest the buttons
        var buttons = document.querySelectorAll('button');
        buttons.forEach(function (b) { b.disabled = true; });
      } else {
        // Send answer and disable buttons
        fetch('api/answer', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-Office': '1'
          },
          body: JSON.stringify({ id: btn.props.ref, yes: act === 'yes' })
        }).then(function (resp) {
          if (resp.ok && resp.status !== 409) {
            // Answer accepted, disable buttons
            btn.disabled = true;
            // Wait a second, then re-enable after redraw
            setTimeout(function () {
              btn.disabled = false;
            }, 1000);
          } else if (resp.status === 409) {
            // Already answered, keep buttons disabled
            btn.disabled = true;
          } else {
            // Answer not ok, allow retry
            btn.disabled = false;
          }
        }).catch(function () {
          // Network error, allow retry
          btn.disabled = false;
        });
      }
    });
    return btn;
  }

  /* Draw one board, replacing whatever was there. */
  function show(board) {
    var root = document.getElementById("office");
    var spec = window.OfficeView(board);
    root.replaceChildren(buildElement(spec, false));
  }

  /* Play saved boards one a second, in a loop, asking nobody. */
  function playLoop() {
    var frames = window.OFFICE_FRAMES;
    var i = 0;
    var step = function () {
      show(frames[i]);
      i = (i + 1) % frames.length;
      setTimeout(step, REFRESH_MS);
    };
    step();
  }

  if (Array.isArray(window.OFFICE_FRAMES)) {
    playLoop();
  } else {
    tick();
  }

  /* Expose addButtonListener for tests */
  window.addButtonListener = addButtonListener;

})();
