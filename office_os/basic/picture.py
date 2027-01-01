"""Moving picture of the office as an animated SVG."""
import html
from typing import Any


def steps(values: list[Any]) -> list[tuple[int, Any]]:
    """Keep only indices where value changes, starting with 0."""
    if not values:
        return []
    result = [(0, values[0])]
    for i, v in enumerate(values[1:], 1):
        if v != result[-1][1]:
            result.append((i, v))
    return result


def animate(attr: str, values: list[str], n: int) -> str:
    """Return SMIL animate tag for discrete animation, or empty string if constant."""
    stepped = steps(values)
    if len(stepped) == 1:
        return ""
    key_times = ";".join(f"{i / n:.4f}" for i, _ in stepped)
    vals = ";".join(v for _, v in stepped)
    return f'<animate attributeName="{attr}" calcMode="discrete" dur="{n}s" repeatCount="indefinite" keyTimes="{key_times}" values="{vals}"/>'


STATE_COLORS = {
    "working": "#6d95ff",
    "waiting": "#ff6a5e",
    "idle": "#3a4154",
    "failed": "#ffd23f",
}
STATE_WORDS = {
    "working": "Working",
    "waiting": "Needs you",
    "idle": "Free",
    "failed": "Failed",
}
WIN_COLORS = {
    "working": "#ffd98a",
    "waiting": "#ff6a5e",
    "idle": "#1a1e2a",
    "failed": "#ffd23f",
}


def svg(boards: list[dict]) -> str:
    """Return an animated SVG string showing the office across all boards."""
    if not boards:
        raise ValueError("boards must not be empty")
    n = len(boards)
    first = boards[0]

    # Collect agents in order, with their fixed positions
    agents = []  # list of (agent_id, group_idx, agent_idx_in_group, group_name, agent_name)
    for gi, group in enumerate(first["groups"]):
        for ai, agent in enumerate(group["agents"]):
            agents.append((agent["id"], gi, ai, group["name"], agent["name"]))

    # Card positions
    card_w, card_h = 270, 110
    group_x = [230 + gi * 300 for gi in range(len(first["groups"]))]
    max_agents = max(len(g["agents"]) for g in first["groups"])
    card_y = [90 + ai * 125 for ai in range(max_agents)]

    # Building window positions (4 across)
    win_w, win_h = 40, 30
    win_start_x, win_start_y = 30, 60
    win_gap_x, win_gap_y = 50, 40

    # Precompute per-board values for each agent
    agent_states = {aid: [] for aid, *_ in agents}
    agent_tasks = {aid: [] for aid, *_ in agents}
    agent_lines = {aid: [] for aid, *_ in agents}
    agent_questions = {aid: [] for aid, *_ in agents}
    for board in boards:
        for group in board["groups"]:
            for agent in group["agents"]:
                aid = agent["id"]
                agent_states[aid].append(agent["state"])
                agent_tasks[aid].append(agent["task"])
                agent_lines[aid].append(agent["lines"][0] if agent["lines"] else "")
                agent_questions[aid].append(agent["question"])

    # Precompute handover paths
    handovers_seen = {}
    for bi, board in enumerate(boards):
        for h in board.get("handovers", []):
            key = (h["from"], h["to"], h["task"])
            if key not in handovers_seen:
                handovers_seen[key] = [bi, bi]
            else:
                handovers_seen[key][1] = bi

    # Build SVG parts
    parts = []
    parts.append('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 600" role="img">')
    parts.append(f"<title>{html.escape(first['title'])}</title>")
    parts.append(f"<desc>Animated office board with {len(agents)} agents across {len(first['groups'])} groups</desc>")
    parts.append('<rect width="1000" height="600" fill="#07080c"/>')
    parts.append(f'<text x="500" y="40" text-anchor="middle" font-family="system-ui, sans-serif" font-size="24" fill="#e8e8e8">{html.escape(first["title"])}</text>')

    # Building background
    parts.append('<rect x="10" y="10" width="180" height="580" rx="8" fill="#0d1220" stroke="#1a1e2a" stroke-width="2"/>')
    parts.append('<rect x="50" y="500" width="100" height="60" fill="#1a1e2a" stroke="#3a4154" stroke-width="2"/>')  # door

    # Windows - one per agent, 4 across
    for idx, (aid, gi, ai, gname, aname) in enumerate(agents):
        col = idx % 4
        row = idx // 4
        wx = win_start_x + col * win_gap_x
        wy = win_start_y + row * win_gap_y
        win_values = [WIN_COLORS[agent_states[aid][bi]] for bi in range(n)]
        anim = animate("fill", win_values, n)
        parts.append(f'<rect class="win" x="{wx}" y="{wy}" width="{win_w}" height="{win_h}" rx="3" fill="{win_values[0]}" stroke="#3a4154" stroke-width="1">{anim}</rect>')

    # Cards for each agent
    for aid, gi, ai, gname, aname in agents:
        cx = group_x[gi]
        cy = card_y[ai]
        # Card background
        parts.append(f'<rect x="{cx}" y="{cy}" width="{card_w}" height="{card_h}" rx="8" fill="#0f141e" stroke="#3a4154" stroke-width="2"/>')
        # Stroke animation
        stroke_values = [STATE_COLORS[agent_states[aid][bi]] for bi in range(n)]
        stroke_anim = animate("stroke", stroke_values, n)
        parts.append(f'<rect x="{cx}" y="{cy}" width="{card_w}" height="{card_h}" rx="8" fill="none" stroke="{stroke_values[0]}" stroke-width="3">{stroke_anim}</rect>')
        # Name
        parts.append(f'<text x="{cx + 15}" y="{cy + 25}" font-family="system-ui, sans-serif" font-size="16" fill="#e8e8e8">{html.escape(aname)}</text>')
        # Group name
        parts.append(f'<text x="{cx + 15}" y="{cy + 45}" font-family="system-ui, sans-serif" font-size="12" fill="#8a8a8a">{html.escape(gname)}</text>')

        # Three lines: task, newest line, state word
        # Task
        task_values = [html.escape(agent_tasks[aid][bi])[:34] for bi in range(n)]
        task_opacity = ["1" if bi == 0 else "0" for bi in range(n)]
        for bi, val in enumerate(task_values):
            if bi == 0 or val != task_values[bi - 1]:
                opacity_anim = animate("opacity", task_opacity, n) if len(set(task_opacity)) > 1 else ""
                parts.append(f'<text x="{cx + 15}" y="{cy + 70}" font-family="system-ui, sans-serif" font-size="12" fill="#e8e8e8">{val}</text>')
        # Newest line
        line_values = [html.escape(agent_lines[aid][bi])[:34] for bi in range(n)]
        line_opacity = ["1" if bi == 0 else "0" for bi in range(n)]
        for bi, val in enumerate(line_values):
            if bi == 0 or val != line_values[bi - 1]:
                opacity_anim = animate("opacity", line_opacity, n) if len(set(line_opacity)) > 1 else ""
                parts.append(f'<text x="{cx + 15}" y="{cy + 90}" font-family="system-ui, sans-serif" font-size="12" fill="#e8e8e8">{val}</text>')
        # State word
        state_values = [STATE_WORDS[agent_states[aid][bi]] for bi in range(n)]
        state_opacity = ["1" if bi == 0 else "0" for bi in range(n)]
        for bi, val in enumerate(state_values):
            if bi == 0 or val != state_values[bi - 1]:
                opacity_anim = animate("opacity", state_opacity, n) if len(set(state_opacity)) > 1 else ""
                parts.append(f'<text x="{cx + 15}" y="{cy + 110}" font-family="system-ui, sans-serif" font-size="12" fill="#e8e8e8">{val}</text>')

    # Handover circles
    for key, (start_bi, end_bi) in handovers_seen.items():
        from_id, to_id, task = key
        # Find middles of cards for from and to agents on first board
        from_agent = None
        to_agent = None
        for ag in first["groups"][0]["agents"] + first["groups"][1]["agents"] if len(first["groups"]) > 1 else first["groups"][0]["agents"]:
            if ag["id"] == from_id:
                from_agent = ag
            if ag["id"] == to_id:
                to_agent = ag
        if from_agent is None or to_agent is None:
            continue
        # Card middle x: group_x[gi] + 135, y: card_y[ai] + 55
        # Simplified: use agent positions from first board
        from_gi = None
        from_ai = None
        to_gi = None
        to_ai = None
        for gi, group in enumerate(first["groups"]):
            for ai, agent in enumerate(group["agents"]):
                if agent["id"] == from_id:
                    from_gi, from_ai = gi, ai
                if agent["id"] == to_id:
                    to_gi, to_ai = gi, ai
        if from_gi is None or to_gi is None:
            continue
        from_cx = group_x[from_gi] + 135
        from_cy = card_y[from_ai] + 55
        to_cx = group_x[to_gi] + 135
        to_cy = card_y[to_ai] + 55
        # Duration n seconds, path between two points
        dur = n
        # start and end are board indices: first board is 0, last is n-1, end value is n
        start_x = from_cx
        start_y = from_cy
        end_x = to_cx
        end_y = to_cy
        # keyPoints: 0;0;1;1 for two points, or 0;0;1 for one segment
        if start_bi == end_bi - 1:  # consecutive boards
            kp = "0;0;1"
            kt = f"0;{start_bi / n:.4f};{(end_bi + 1) / n:.4f};1" if n > 1 else "0;0;1"
        else:
            kp = "0;0;1;1"
            kt = f"0;{start_bi / n:.4f};{end_bi / n:.4f};1"
        circle_cx = (from_cx + to_cx) / 2
        circle_cy = (from_cy + to_cy) / 2
        parts.append(f'<circle cx="{circle_cx}" cy="{circle_cy}" r="5" fill="#ffd23f" opacity="0.5">')
        parts.append(f'<animateMotion dur="{dur}s" repeatCount="indefinite" path="M{start_x} {start_y} L{end_x} {end_y}" calcMode="linear" keyPoints="{kp}" keyTimes="{kt}"/>')
        parts.append('</circle>')

    parts.append('</svg>')
    return "".join(parts)


if __name__ == "__main__":
    import sample
    for t in range(60):
        print(svg([sample.sample_board(t)]))
