"""One moving SVG picture of the office, a second per board."""
import html

STROKE = {"working": "#6d95ff", "waiting": "#ff6a5e", "idle": "#3a4154", "failed": "#ffd23f"}
WINDOW = {"working": "#ffd98a", "waiting": "#ff6a5e", "idle": "#1a1e2a", "failed": "#ffd23f"}
WORD = {"working": "Working", "waiting": "Needs you", "idle": "Free", "failed": "Failed"}


def steps(values):
    """Keep only the changes: [(i, v)] where i is 0 or v differs from the one before."""
    out, prev = [], None
    for i, v in enumerate(values):
        if i == 0 or v != prev:
            out.append((i, v))
        prev = v
    return out


def animate(attr, values):
    """A discrete SMIL animate over one value per board, or '' when nothing changes."""
    kept = steps(values)
    if len(kept) == 1:
        return ""
    n = len(values)
    times = ";".join("%.4f" % (i / n) for i, _ in kept)
    vals = ";".join(v for _, v in kept)
    return ('<animate attributeName="%s" calcMode="discrete" dur="%ds" '
            'repeatCount="indefinite" keyTimes="%s" values="%s"/>' % (attr, n, times, vals))


def _places(groups):
    """Map agent id to (column, row) from the first board's groups."""
    places, col = {}, 0
    for group in groups:
        for row, agent in enumerate(group.get("agents", [])):
            places[agent["id"]] = (col, row)
        col += 1
    return places


def _card_mid(place):
    """Middle point of an agent's card."""
    col, row = place
    return (230 + col * 300 + 135, 90 + row * 125 + 55)


def _cut(text):
    """Cut shown text to 34 characters."""
    return (text or "")[:34]


def _line_texts(x, y, values, colour):
    """One text per different value, shown only on the boards that hold it."""
    out, seen = [], []
    for v in values:
        if v not in seen:
            seen.append(v)
    for v in seen:
        shown = ["1" if b == v else "0" for b in values]
        out.append('<text x="%d" y="%d" font-size="15" fill="%s" opacity="%s">%s%s</text>'
                   % (x, y, colour, shown[0], html.escape(_cut(v)), animate("opacity", shown)))
    return out


def _agent_over(boards, agent_id):
    """The agent's record on each board, falling back to the first board's."""
    first = None
    out = []
    for board in boards:
        found = None
        for group in board.get("groups", []):
            for a in group.get("agents", []):
                if a["id"] == agent_id:
                    found = a
        if found is None:
            found = first
        if first is None:
            first = found
        out.append(found or {})
    return out


def _card(agent, over, x, y):
    """One agent card: animated stroke, name, task, newest line and state word."""
    states = [a.get("state", "idle") for a in over]
    out = ['<rect x="%d" y="%d" width="270" height="110" rx="12" fill="#12141c" '
           'stroke-width="2" stroke="%s">%s</rect>'
           % (x, y, STROKE[states[0]], animate("stroke", [STROKE[s] for s in states]))]
    out.append('<text x="%d" y="%d" font-size="18" fill="#e8eaf2" font-weight="bold">%s</text>'
               % (x + 16, y + 28, html.escape(agent.get("name", agent["id"]))))
    out += _line_texts(x + 16, y + 54, [a.get("task", "") for a in over], "#9aa3b8")
    out += _line_texts(x + 16, y + 76, [(a.get("lines") or [""])[0] for a in over], "#c8cede")
    out += _line_texts(x + 16, y + 98, [WORD.get(s, s) for s in states], "#e8eaf2")
    return out


def _building(agents, over_by_id):
    """A night-blue building with one animated window per agent, four across."""
    out = ['<rect x="20" y="90" width="180" height="400" rx="6" fill="#141a2e"/>',
           '<rect x="95" y="430" width="40" height="60" fill="#0a0d18"/>']
    for i, agent in enumerate(agents):
        states = [a.get("state", "idle") for a in over_by_id[agent["id"]]]
        out.append('<rect class="win" x="%d" y="150" width="32" height="44" rx="4" '
                   'fill="%s">%s</rect>'
                   % (32 + (i % 4) * 40, WINDOW[states[0]],
                      animate("fill", [WINDOW[s] for s in states])))
    return out


def _handovers(boards, places):
    """A moving dot for each different handover, between the two cards' middles."""
    span = {}
    for i, board in enumerate(boards):
        for h in board.get("handovers", []):
            key = (h.get("from"), h.get("to"))
            first, _last = span.get(key, (i, i))
            span[key] = (first, i)
    n = len(boards)
    out = []
    for (src, dst), (first, last) in span.items():
        if src not in places or dst not in places:
            continue
        x1, y1 = _card_mid(places[src])
        x2, y2 = _card_mid(places[dst])
        start, end = first / n, min((last + 1) / n, 1.0)
        if end >= 1.0:
            points, times = "0;0;1", "0;%.4f;1" % start
        else:
            points, times = "0;0;1;1", "0;%.4f;%.4f;1" % (start, end)
        visible = ["1" if any(h.get("from") == src and h.get("to") == dst
                              for h in b.get("handovers", [])) else "0" for b in boards]
        out.append('<circle r="6" fill="#ffd23f" opacity="%s">%s'
                   '<animateMotion dur="%ds" repeatCount="indefinite" calcMode="linear" '
                   'keyPoints="%s" keyTimes="%s" path="M%d %d L%d %d"/></circle>'
                   % (visible[0], animate("opacity", visible), n, points, times,
                      x1, y1, x2, y2))
    return out


def svg(boards):
    """Return one looping SVG picture of the office, one second per board."""
    if not boards:
        raise ValueError("boards must not be empty")
    first = boards[0]
    groups = first.get("groups", [])
    places = _places(groups)
    agents = [a for g in groups for a in g.get("agents", [])]
    over_by_id = {a["id"]: _agent_over(boards, a["id"]) for a in agents}
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 520" role="img" '
           'font-family="system-ui, sans-serif">',
           '<title>%s</title>' % html.escape(first.get("title", "Office")),
           '<desc>%s</desc>' % html.escape("One moving picture of the office, a second per board."),
           '<rect x="0" y="0" width="840" height="520" fill="#07080c"/>',
           '<text x="230" y="50" font-size="26" fill="#e8eaf2">%s</text>'
           % html.escape(first.get("title", "Office"))]
    for g in groups:
        col = next(i for i, gg in enumerate(groups) if gg is g)
        out.append('<text x="%d" y="75" font-size="16" fill="#9aa3b8">%s</text>'
                   % (230 + col * 300, html.escape(g.get("name", ""))))
    for agent in agents:
        col, row = places[agent["id"]]
        out += _card(agent, over_by_id[agent["id"]], 230 + col * 300, 90 + row * 125)
    out += _building(agents, over_by_id)
    out += _handovers(boards, places)
    out.append('</svg>')
    return "".join(out)


if __name__ == "__main__":
    import importlib
    sample = importlib.import_module("office_os.basic.sample")
    for t in range(60):
        print(svg([sample.board(t)]))
