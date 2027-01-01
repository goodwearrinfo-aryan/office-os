/* Basic Office: turn a board into real elements and keep the picture fresh.
   Only watches. Builds elements, never HTML strings. */
(function () {
  "use strict";

  var SVG_NS = "http://www.w3.org/2000/svg";
  var REFRESH_MS = 1000;
  var answeredIds = new Set();
  var lastFocus = { act: null, ref: null };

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
        var childEl = buildElement(kid, inSvg);
        parent.append(childEl);
        maybeAttachListener(childEl);
        return;
      }
      parent.append(document.createTextNode(String(kid)));
    });
  }

  /* Attach click listener to buttons with act and ref attributes. */
  function maybeAttachListener(el) {
    var tag = (el.tagName || el.tag || "").toLowerCase();
    if (tag !== "button") return;
    var act = el.getAttribute ? el.getAttribute("act") : (el.attrs && el.attrs.act);
    var ref = el.getAttribute ? el.getAttribute("ref") : (el.attrs && el.attrs.ref);
    if (act && ref && el.addEventListener) {
      el.addEventListener("click", function (event) {
        onButtonClick(event, el, act, ref);
      });
    }
  }

  /* Find all buttons with given ref by traversing from document root. */
  function findButtonsByRef(ref) {
    var root = document.getElementById("office");
    var result = [];
    function walk(node) {
      if (!node) return;
      var tag = (node.tagName || node.tag || "").toLowerCase();
      var nodeRef = node.getAttribute ? node.getAttribute("ref") : (node.attrs && node.attrs.ref);
      if (tag === "button" && nodeRef === ref) {
        result.push(node);
      }
      var children = node.kids || (node.children ? Array.from(node.children) : (node.childNodes ? Array.from(node.childNodes) : []));
      children.forEach(walk);
    }
    walk(root);
    return result;
  }

  /* Handle button click: send answer, disable buttons, manage focus. */
  function onButtonClick(event, btn, act, ref) {
    var yes = act === "yes";

    // Remember focus for restoration after redraw
    lastFocus = { act: act, ref: ref };

    // If OFFICE_FRAMES is set, just rest buttons (disable then re-enable)
    if (Array.isArray(window.OFFICE_FRAMES)) {
      restButtons(ref);
      return;
    }

    // Prevent duplicate submissions for same id
    if (answeredIds.has(ref)) {
      return;
    }
    answeredIds.add(ref);

    // Disable both buttons for this question
    disableButtons(ref, true);

    // Send answer
    fetch("api/answer", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Office": "1"
      },
      body: JSON.stringify({ id: ref, yes: yes })
    })
      .then(function (reply) {
        if (!reply.ok && reply.status !== 409) {
          // Allow re-press on error (except 409)
          answeredIds.delete(ref);
          disableButtons(ref, false);
        }
        // On ok or 409, keep disabled
      })
      .catch(function () {
        // Network error: allow re-press
        answeredIds.delete(ref);
        disableButtons(ref, false);
      });
  }

  /* Disable or enable both yes/no buttons for a given ref. */
  function disableButtons(ref, disabled) {
    var buttons = findButtonsByRef(ref);
    buttons.forEach(function (btn) {
      btn.disabled = disabled;
    });
  }

  /* Rest buttons: disable then re-enable (for OFFICE_FRAMES mode). */
  function restButtons(ref) {
    disableButtons(ref, true);
    // Re-enable after a short delay to simulate "rest"
    setTimeout(function () {
      disableButtons(ref, false);
    }, 0);
  }

  /* Draw one board, replacing whatever was there. */
  function show(board) {
    var root = document.getElementById("office");
    var spec = window.OfficeView(board);
    var newRoot = buildElement(spec, false);
    
    // Restore focus if we had a focused button
    var activeAct = lastFocus.act;
    var activeRef = lastFocus.ref;
    
    if (root.replaceChildren) {
      root.replaceChildren(newRoot);
    } else {
      // Mock fallback
      root.kids = [newRoot];
    }
    
    // After redraw, restore focus to the same button (by act and ref)
    if (activeAct && activeRef) {
      var targetBtn = findButtonsByRef(activeRef).find(function (b) {
        var bAct = b.getAttribute ? b.getAttribute("act") : (b.attrs && b.attrs.act);
        return bAct === activeAct;
      });
      if (targetBtn && targetBtn.focus) {
        targetBtn.focus();
      }
    }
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

  if (Array.isArray(window.OFFICE_FRAMES)) {
    playLoop();
  } else {
    tick();
  }
})();
