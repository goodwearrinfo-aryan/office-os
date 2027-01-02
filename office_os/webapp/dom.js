"use strict";
// Turns a screen's tree ([tag, props, ...children]) into page elements. Words always go in as text, never as HTML.
(function () {
  const SVG = "http://www.w3.org/2000/svg", SVG_TAGS = ["svg", "path", "circle", "rect", "g"];
  const TAGS = ("a article b button dd div dl dt form h1 h2 h3 i input label li ol option p pre progress section select small span " +
    "table tbody td textarea th thead time tr ul").split(" ").concat(SVG_TAGS);
  const PLAIN = "class id type max rows maxlength placeholder for name role viewBox d fill cx cy r x y width height".split(" ");
  const RENAMED = {act: "data-act", ref: "data-ref", label: "aria-label", pressed: "aria-pressed", checked: "aria-checked"};
  const isTree = t => Array.isArray(t) && typeof t[0] === "string" && t[1] && typeof t[1] === "object" && !Array.isArray(t[1]);
  const flat = c => c == null || c === false ? [] : isTree(c) || !Array.isArray(c) ? [c] : c.flatMap(flat);

  function build(tree) {
    if (!isTree(tree)) return document.createTextNode(String(tree));
    const [tag, props, ...kids] = tree;
    if (!TAGS.includes(tag)) throw new Error("A screen may not use the tag " + tag);
    const el = SVG_TAGS.includes(tag) ? document.createElementNS(SVG, tag) : document.createElement(tag);
    for (const [key, value] of Object.entries(props)) set(el, key, value);
    for (const kid of flat(kids)) el.append(build(kid));
    if (props.value !== undefined && "value" in el && tag !== "button") start(el, props.value);
    return el;
  }

  function set(el, key, value) {
    if (value === undefined || value === null) return;
    if (PLAIN.includes(key)) el.setAttribute(key, value);
    else if (RENAMED[key]) el.setAttribute(RENAMED[key], value);
    else if (key === "selected" && el.tagName === "BUTTON") el.setAttribute("aria-selected", !!value);
    else if (key === "disabled" || key === "selected") el.toggleAttribute(key, !!value);
    else if (key === "current") { if (value) el.setAttribute("aria-current", "page"); }
    else if (key === "href" && /^(#[a-z]+$|https:\/\/github\.com\/)/.test(value)) el.setAttribute("href", value);
    else if (key === "value" && el.tagName === "BUTTON") el.setAttribute("value", value);
    else if (key !== "value") throw new Error("A screen may not use " + key);
  }

  // A box starts with the screen's value; data-start remembers it, so a redraw never wipes what a person typed.
  function start(el, value) { el.value = value; el.setAttribute("data-start", value); }

  function patch(old, now) {
    if (old.nodeType !== now.nodeType || old.nodeName !== now.nodeName || old.id !== now.id) return old.replaceWith(now);
    if (old.nodeType === 3) { if (old.data !== now.data) old.data = now.data; return; }
    if (now.hasAttribute("data-start") && old.getAttribute("data-start") !== now.getAttribute("data-start") && old.value !== now.value) old.value = now.value;   // the same words again would move the cursor
    for (const {name} of [...old.attributes]) if (!now.hasAttribute(name) && name !== "style") old.removeAttribute(name);
    for (const {name, value} of [...now.attributes]) if (old.getAttribute(name) !== value) old.setAttribute(name, value);
    const a = [...old.childNodes], b = [...now.childNodes];
    b.forEach((kid, i) => a[i] ? patch(a[i], kid) : old.append(kid));
    a.slice(b.length).forEach(kid => kid.remove());
  }

  // Draws a tree inside `box`, changing only what differs, so focus and scrolling stay where they were.
  window.OfficeDraw = function (box, tree) {
    const now = build(tree);
    if (box.childNodes.length === 1) patch(box.firstChild, now); else box.replaceChildren(now);
  };
})();
