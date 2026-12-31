"use strict";
// Mission control's canvas: where each card sits, how you move and zoom, and the handovers that fly between teams.
// The cards themselves come from screen_map.js and the bars from screen_control.js.
(function () {
  const CW = 250, CH = 160, GAP = 26, PAD = 26, TOP = 118, KMIN = 0.04, KMAX = 1.2;
  const $ = id => document.getElementById(id);
  const calm = () => !window.requestAnimationFrame || (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
  const cam = {x: 0, y: 0, k: 0.4, w: 0, h: 0, auto: "open"};
  let L = null, teams = [], flying = 0, seen = null;

  // A tree of boxes, or the teams in a circle around the owner. w is each team's cards, its lead first.
  function layout(orbit, tall) {
    const p = {}, b = {}, wire = [], end = orbit ? [-300, -110, 300, 200] : [0, -10, 0, 0];
    if (orbit) {
      Object.assign(p, {owner: [-120, -60], dost: [120, -60], mac: [-120, 90], gate: [150, 60]});
      wire.push("M-84-60H84M-120-24V54");
      const round = t => 200 + 95 * Math.ceil(Math.max(0, t.w.length - 1) / 2);
      const spot = (i, f) => { const a = -Math.PI / 2 + (i + 0.5) * 2 * Math.PI / Math.max(teams.length, 3); return [Math.cos(a) * f * (tall ? 820 : 1240), Math.sin(a) * f * (tall ? 1180 : 800)]; };
      const meet = f => teams.some((t, i) => teams.some((u, j) => { const [a, b] = spot(i, f), [c, d] = spot(j, f), r = round(t) + round(u) + 20; return i < j && Math.abs(a - c) < r && Math.abs(b - d) < r + TOP; }));
      let far = 1;   // the ring grows until no two teams touch
      while (far < 6 && meet(far)) far += 0.1;
      teams.forEach((t, i) => {
        const k = t.w.length - 1, r = round(t), [cx, cy] = spot(i, far);
        b[t.id] = [cx - r, cy - r, 2 * r, 2 * r];
        t.w.forEach((w, n) => {
          const one = n === 0 || (k % 2 && n === k), x = one ? cx : cx + (n % 2 ? -1 : 1) * (CW / 2 + 14), y = cy - (CH + 24) * Math.ceil(k / 2) / 2 - CH / 2 + Math.ceil(n / 2) * (CH + 24);
          p[w] = [x - CW / 2, y];
        });
        p[t.id] = [cx, cy - r];
        const q = Math.hypot(cx, cy);
        wire.push(`M${cx / q * 330} ${cy / q * 210}L${cx - cx / q * r} ${cy - cy / q * r}`);
        [end[0], end[1], end[2], end[3]] = [Math.min(end[0], cx - r), Math.min(end[1], cy - r - TOP), Math.max(end[2], cx + r), Math.max(end[3], cy + r)];
      });
      return {p, b, wire: wire.join(""), end};
    }
    const cols = Math.max(1, Math.min(tall ? 2 : 3, teams.length)), bw = 2 * PAD + 2 * CW + GAP, hall = 52, full = cols * bw + (cols - 1) * hall, rows = [];
    teams.forEach((t, i) => (rows[Math.floor(i / cols)] = rows[Math.floor(i / cols)] || []).push(t));
    Object.assign(p, {owner: [-140, 44], dost: [140, 44], mac: [-420, 44]});
    wire.push("M-104 44H104M-176 44H-384M0 44V168");
    end[0] = Math.min(-full / 2, -480); end[2] = Math.max(full / 2, 480);
    let y = 190;
    rows.forEach((row, r) => {
      const high = t => { const k = Math.ceil((t.w.length - 1) / 2); return 2 * PAD + CH + (k > 0 ? 46 + k * CH + (k - 1) * GAP : 0); };
      const bus = y - 22, gut = cols === 2 ? 0 : -(bw + hall) / 2;
      wire.push(r ? `M${gut} 168V${bus}` : "M0 168V168");
      row.forEach((t, c) => {
        const x = -full / 2 + c * (bw + hall), top = y + TOP, cx = x + bw / 2, m = top + PAD + CH + 23;
        b[t.id] = [x, top, bw, high(t)]; p[t.id] = [x + 4, top - 4];
        wire.push(`M${r ? gut : 0} ${bus}H${cx}V${top + (t.w.length ? PAD : 0)}`);
        t.w.forEach((w, i, l) => {
          if (!i) { p[w] = [cx - CW / 2, top + PAD]; return; }
          const n = i - 1, one = l.length % 2 === 0 && i === l.length - 1, wx = one ? cx - CW / 2 : x + PAD + (n % 2) * (CW + GAP), wy = m + 23 + Math.floor(n / 2) * (CH + GAP);
          p[w] = [wx, wy]; wire.push(`M${cx} ${m - 23}V${m}H${wx + CW / 2}V${wy}`);
        });
      });
      y += TOP + Math.max(...row.map(high)) + 44;
    });
    p.gate = [0, y]; end[3] = y + 100;
    return {p, b, wire: wire.join(""), end};
  }

  const small = () => cam.w < 700, inset = () => small() ? [158, 96] : [112, 46];
  function look() {
    const c = $("fcam"), k = cam.k;
    c.style.transform = `translate(${cam.x}px,${cam.y}px) scale(${k})`;
    c.style.setProperty("--inv", Math.max(1, Math.min(3.6, 1 / k)).toFixed(3));
    c.style.setProperty("--big", Math.max(1, Math.min(5.4, 1 / k)).toFixed(3));
    c.classList.toggle("far", k < 0.62); c.classList.toggle("tiny", k < 0.26);
  }
  // All of it; on a phone it opens as wide as the screen, so names can be read, and Fit shows the whole.
  function fitted(whole) {
    const [t, b] = inset(), [x0, y0, x1, y1] = L.end, w = cam.w - 24, h = Math.max(120, cam.h - t - b), q = w / (x1 - x0);
    const k = Math.max(KMIN, Math.min(KMAX, q, h / (y1 - y0)));
    if (!whole && small() && q > k) return [cam.w / 2 - q * (x0 + x1) / 2, t + 6 - q * y0, q];
    return [cam.w / 2 - k * (x0 + x1) / 2, t + h / 2 - k * (y0 + y1) / 2, k];
  }
  function to([x, y, k], quick) {
    if (flying) window.cancelAnimationFrame(flying);
    flying = 0;
    if (quick || calm()) { Object.assign(cam, {x, y, k}); look(); return; }
    const a = {x: cam.x, y: cam.y, k: cam.k}, t0 = performance.now();
    const step = now => {
      const u = Math.min(1, (now - t0) / 380), s = 1 - (1 - u) ** 3;
      cam.k = a.k * (k / a.k) ** s; const f = k === a.k ? s : (cam.k - a.k) / (k - a.k);
      cam.x = a.x + (x - a.x) * f; cam.y = a.y + (y - a.y) * f; look();
      flying = u < 1 ? requestAnimationFrame(step) : 0;
    };
    flying = requestAnimationFrame(step);
  }
  function zoomAt(k, x, y, slow) {
    k = Math.max(KMIN, Math.min(KMAX, k));
    const r = k / cam.k; cam.auto = "";
    to([x - (x - cam.x) * r, y - (y - cam.y) * r, k], !slow);
  }

  function mount(box) {
    if ($("fsky")) return;
    const make = (tag, id, cls, into) => { const el = document.createElement(tag); el.id = id; el.className = cls; into.append(el); return el; };
    const fleet = make("div", "fleet", "fleet dk", box), sky = make("div", "fsky", "fsky", fleet), c = make("div", "fcam", "fcam", sky);
    make("div", "fbars", "fbars", fleet); make("div", "fcards", "", c);
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), w = document.createElementNS("http://www.w3.org/2000/svg", "path");
    s.setAttribute("class", "fwire"); s.setAttribute("aria-hidden", "true"); w.id = "fwires"; s.append(w); c.prepend(s);
    sky.tabIndex = 0; sky.setAttribute("role", "group");
    sky.setAttribute("aria-label", "Mission control. Drag to move, pinch or press plus and minus to zoom, 0 to fit.");
    const down = new Map(); let moved = false, gap = 0;
    const at = e => { const r = sky.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
    const spread = () => { const [a, b] = [...down.values()]; return Math.hypot(a[0] - b[0], a[1] - b[1]) || 1; };
    sky.addEventListener("pointerdown", e => { if (!down.size) moved = false; down.set(e.pointerId, at(e)); if (down.size === 2) { gap = spread(); moved = true; } });
    window.addEventListener("pointermove", e => {
      const was = down.get(e.pointerId); if (!was) return;
      const now = at(e), dx = now[0] - was[0], dy = now[1] - was[1];
      if (down.size === 1 && !moved && Math.hypot(dx, dy) < 6) return;
      moved = true; down.set(e.pointerId, now); cam.auto = ""; sky.classList.add("drag");
      if (down.size === 2) { const [a, b] = [...down.values()], g = spread(); cam.x += dx / 2; cam.y += dy / 2; zoomAt(cam.k * g / gap, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2); gap = g; }
      else { cam.x += dx; cam.y += dy; look(); }
    });
    const up = e => { down.delete(e.pointerId); if (!down.size) sky.classList.remove("drag"); };
    window.addEventListener("pointerup", up); window.addEventListener("pointercancel", up);
    sky.addEventListener("click", e => { if (moved) { e.stopPropagation(); e.preventDefault(); moved = false; } }, true);
    sky.addEventListener("wheel", e => { e.preventDefault(); const [x, y] = at(e); zoomAt(cam.k * Math.exp(-Math.max(-60, Math.min(60, e.deltaY)) * 0.006), x, y); }, {passive: false});
    sky.addEventListener("scroll", () => { sky.scrollTop = sky.scrollLeft = 0; });
    sky.addEventListener("focusin", e => { const ref = e.target.dataset.ref; if (!down.size && ref && e.target.matches(".fc") && e.target.matches(":focus-visible")) show(ref); });
    sky.addEventListener("keydown", e => {
      const go = {ArrowLeft: [60, 0], ArrowRight: [-60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60]}[e.key];
      if (go) { cam.auto = ""; cam.x += go[0]; cam.y += go[1]; look(); } else if (e.key === "+" || e.key === "=") zoom("in"); else if (e.key === "-") zoom("out"); else if (e.key === "0") fit(); else return;
      e.preventDefault();
    });
    window.addEventListener("resize", () => { if (L) place(); });
  }

  let last = [[], "tree"];
  // Puts every card where it belongs. Called after each draw, with the nodes that were drawn.
  function seat(nodes, view) { if (view !== last[1]) cam.auto = "open"; last = [nodes, view]; place(); }
  function place() {
    const [nodes, view] = last, sky = $("fsky"), world = $("fcards").firstChild;
    if (!sky.clientWidth || !world) return;
    cam.w = sky.clientWidth; cam.h = sky.clientHeight;
    teams = nodes.filter(n => n.kind === "team").map(t => ({id: t.id, name: t.name,
      w: nodes.filter(n => n.parent === t.id).sort((a, b) => (b.kind === "lead") - (a.kind === "lead")).map(n => n.id)}));
    L = layout(view === "orbit", cam.w < cam.h);
    const put = (el, [x, y], w, h) => { Object.assign(el.style, {left: x + "px", top: y + "px"}); if (w) Object.assign(el.style, {width: w + "px", height: h + "px"}); };
    for (const el of world.children) {
      const act = el.dataset.act, ref = el.dataset.ref;
      if (act === "gate") put(el, L.p.gate);
      else if (act === "team") { const id = "team:" + ref, [x, y] = L.p[id]; put(el, [x, y - 112]); put(el.previousElementSibling, L.b[id], L.b[id][2], L.b[id][3]); }
      else if (L.p[ref]) put(el, L.p[ref]);
    }
    $("fwires").setAttribute("d", L.wire);
    if (cam.auto) to(fitted(cam.auto === "all"), true); else look();
  }
  function zoom(way) { zoomAt(cam.k * (way === "in" ? 1.4 : 1 / 1.4), cam.w / 2, cam.h / 2, true); }
  function fit() { cam.auto = "all"; to(fitted(true)); }
  function show(id) {
    if (!L || !L.p[id]) return;
    const [x, y] = L.p[id], k = Math.max(cam.k, 0.7), [t, b] = inset(), low = small() ? 210 : 0;
    cam.auto = "";
    to([(small() ? cam.w : cam.w - 340) / 2 - (x + CW / 2) * k, t + (cam.h - t - b - low) / 2 - (y + CH / 2) * k, k]);
  }

  // A handover: a curved line between two teams with its words travelling along it.
  function fly(h) {
    const sky = $("fsky"), spot = name => { const t = teams.find(x => String(name).startsWith(x.name)), q = t && (L.p[t.w[0]] || [L.b[t.id][0], L.b[t.id][1]]); return q && [q[0] + CW / 2, q[1] + CH / 2]; };
    const a = L && spot(h.from), b = L && spot(h.to);
    if (!a || !b || !sky.clientWidth || document.querySelectorAll(".fmsg").length > 2) return;
    const back = h.from === "Quality", n = document.createElement("div"), s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    n.className = "fmsg" + (back ? " hold" : ""); n.textContent = (back ? "Sent back: " : "Please review: ") + h.title; n.setAttribute("aria-hidden", "true");
    s.setAttribute("class", "fwire"); p.setAttribute("class", "farc" + (back ? " hold" : "")); s.append(p); sky.append(s, n);
    const done = () => { n.remove(); s.remove(); }, on = c => [c[0] * cam.k + cam.x, c[1] * cam.k + cam.y];
    const draw = u => {
      const A = on(a), B = on(b), v = 1 - u, d = Math.hypot(B[0] - A[0], B[1] - A[1]);
      const M = [(A[0] + B[0]) / 2 + (B[1] - A[1]) * 0.22, (A[1] + B[1]) / 2 - Math.abs(B[0] - A[0]) * 0.22 - d * 0.06], at = i => v * v * A[i] + 2 * v * u * M[i] + u * u * B[i];
      p.setAttribute("d", `M${A}Q${M} ${B}`);
      n.style.transform = `translate(${Math.max(6, Math.min(cam.w - n.offsetWidth - 6, at(0) - n.offsetWidth / 2))}px,${at(1) - n.offsetHeight / 2}px)`;
    };
    if (calm()) { draw(0.5); setTimeout(done, 3000); return; }
    const t0 = performance.now(), step = t => {
      if (!n.isConnected) return;
      const u = Math.min(1, (t - t0) / 3600); draw(u < 0.5 ? 2 * u * u : 1 - (2 - 2 * u) ** 2 / 2);
      n.style.opacity = s.style.opacity = u < 0.08 ? u / 0.08 : u > 0.9 ? (1 - u) / 0.1 : 1;
      if (u < 1) requestAnimationFrame(step); else done();
    };
    requestAnimationFrame(step);
  }
  // Only a handover that happened since the last look flies; the older ones are in the list and the footer.
  function news(handovers) {
    const now = handovers.map(h => h.job + "@" + h.at);
    if (seen) handovers.filter((h, i) => !seen.includes(now[i])).slice(0, 3).reverse().forEach((h, i) => setTimeout(() => fly(h), i * 1300));
    seen = now;
  }

  window.OfficeFleet = {mount, seat, zoom, fit, show, news, layout: () => L, camera: cam};
})();
