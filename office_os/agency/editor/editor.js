// Pipeline editor logic: a graph of steps <-> the pipeline JSON that pipelines.py runs.
// Pure functions, no DOM, so they can be tested with node.
(function (root) {
  const TYPES = ["llm", "tool", "approval", "branch", "team"];

  function order(graph) {
    const ids = graph.nodes.map((n) => n.id);
    const indeg = Object.fromEntries(ids.map((i) => [i, 0]));
    for (const e of graph.edges) {
      if (!(e.from in indeg) || !(e.to in indeg)) throw new Error(`an arrow points at a missing step`);
      indeg[e.to] += 1;
    }
    const pos = Object.fromEntries(graph.nodes.map((n) => [n.id, [n.y || 0, n.x || 0]]));
    const byPos = (a, b) => pos[a][0] - pos[b][0] || pos[a][1] - pos[b][1];
    const ready = ids.filter((i) => indeg[i] === 0).sort(byPos);
    const out = [];
    while (ready.length) {
      const id = ready.shift();
      out.push(id);
      for (const e of graph.edges.filter((x) => x.from === id)) {
        indeg[e.to] -= 1;
        if (indeg[e.to] === 0) { ready.push(e.to); ready.sort(byPos); }
      }
    }
    if (out.length !== ids.length) throw new Error("the arrows make a loop; pipelines run forward only");
    return out;
  }

  function toPipeline(graph) {
    if (!graph.name) throw new Error("give the pipeline a name");
    if (!graph.nodes.length) throw new Error("add at least one step");
    const seen = new Set();
    for (const n of graph.nodes) {
      if (!n.id || seen.has(n.id)) throw new Error("every step needs its own id");
      if (!TYPES.includes(n.type)) throw new Error(`step ${n.id}: unknown type ${n.type}`);
      seen.add(n.id);
    }
    const starts = graph.nodes.filter((n) => !graph.edges.some((e) => e.to === n.id));
    if (starts.length !== 1) throw new Error("exactly one step should have no arrow coming in (the start)");
    const ids = order(graph);
    const byId = Object.fromEntries(graph.nodes.map((n) => [n.id, n]));
    const steps = [];
    ids.forEach((id, i) => {
      const n = byId[id];
      const out = graph.edges.filter((e) => e.from === id);
      const step = Object.assign({ id, type: n.type }, n.props || {});
      if (n.type === "branch") {
        const then = out.find((e) => e.label === "then");
        const els = out.find((e) => e.label === "else");
        if (!step.if) throw new Error(`step ${id}: a branch needs an "if", like score.value >= 6`);
        step.then = then ? then.to : "end";
        step.else = els ? els.to : "end";
        steps.push(step);
        return;
      }
      steps.push(step);
      const next = out.find((e) => !e.label || e.label === "next");
      const following = ids[i + 1];
      if (next && next.to !== following) steps.push({ id: `${id}__go`, type: "branch", go: next.to });
      if (!next && following) steps.push({ id: `${id}__go`, type: "branch", go: "end" });
    });
    const p = { name: graph.name, steps };
    if (graph.max_llm_calls) p.max_llm_calls = Number(graph.max_llm_calls);
    return p;
  }

  function fromPipeline(p) {
    const real = p.steps.filter((s) => !(s.type === "branch" && s.go !== undefined));
    const nodes = real.map((s, i) => {
      const props = Object.assign({}, s);
      delete props.id; delete props.type; delete props.then; delete props.else;
      return { id: s.id, type: s.type, x: 40 + (s.type === "branch" ? 0 : 0), y: 30 + i * 110, props };
    });
    const edges = [];
    p.steps.forEach((s, i) => {
      if (s.type === "branch" && s.go !== undefined) return;
      if (s.type === "branch") {
        if (s.then && s.then !== "end") edges.push({ from: s.id, to: s.then, label: "then" });
        if (s.else && s.else !== "end") edges.push({ from: s.id, to: s.else, label: "else" });
        return;
      }
      let nxt = p.steps[i + 1];
      if (nxt && nxt.type === "branch" && nxt.go !== undefined) {
        if (nxt.go !== "end") edges.push({ from: s.id, to: nxt.go, label: "next" });
        return;
      }
      if (nxt) edges.push({ from: s.id, to: nxt.id, label: "next" });
    });
    return { name: p.name, max_llm_calls: p.max_llm_calls, nodes, edges };
  }

  const api = { TYPES, order, toPipeline, fromPipeline };
  if (typeof module !== "undefined") module.exports = api; else root.PipelineEditor = api;
})(this);
