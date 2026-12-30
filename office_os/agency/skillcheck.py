"""Weekly self-check of saved skills.

Nothing here deletes, merges or sends anything: the worst a skill can get
is switched off through the injected ``switch`` callable.
"""

DAY = 24 * 3600
WEEK = 7 * DAY
MONTH = 30 * DAY
WINDOW = 10
KEEP_RATE = 0.6
OFF_RATE = 0.3
OFF_MIN_USES = 5
MIN_USES_MONTH = 3
BRIEF_LINES = 8


def _recent(results, now=None):
    """Split results into the last WINDOW uses and those inside a month."""
    ordered = sorted(results or [], key=lambda r: r["at"])
    recent = ordered[-WINDOW:]
    if now is None:
        now = ordered[-1]["at"] if ordered else 0
    month = [r for r in recent if now - r["at"] <= MONTH]
    return recent, month


def grade(skill, results, now=None):
    """Grade one skill from its recent uses.

    Returns a dict with skill_id, uses, wins, win_rate and verdict.
    """
    recent, month = _recent(results, now)
    uses = len(recent)
    wins = sum(1 for r in recent if r["won"])
    win_rate = wins / uses if uses else 0.0
    if uses >= OFF_MIN_USES and win_rate < OFF_RATE:
        verdict = "switch off"
    elif win_rate < KEEP_RATE or len(month) < MIN_USES_MONTH:
        verdict = "watch"
    else:
        verdict = "keep"
    return {
        "skill_id": skill,
        "uses": uses,
        "wins": wins,
        "win_rate": win_rate,
        "verdict": verdict,
    }


def due(last_run, now):
    """True once a week has passed since last_run."""
    return (now - last_run) >= WEEK


def _line(skill_id, report):
    """One plain dashboard line for a graded skill."""
    return (
        'Skill "%s": won %d of %d recent uses (%.0f%%) - %s.'
        % (
            skill_id,
            report["wins"],
            report["uses"],
            report["win_rate"] * 100,
            report["verdict"],
        )
    )


def weekly(skills, results_by_id, now, switch):
    """Grade every skill, switch off the losers, build a short brief."""
    switched_off = []
    watch = []
    kept = []
    lines = []
    for skill_id in skills:
        report = grade(skill_id, results_by_id.get(skill_id, []), now)
        verdict = report["verdict"]
        if verdict == "switch off":
            switch(skill_id, on=False)
            switched_off.append(skill_id)
        elif verdict == "watch":
            watch.append(skill_id)
        else:
            kept.append(skill_id)
        lines.append(_line(skill_id, report))
    return {
        "switched_off": switched_off,
        "watch": watch,
        "kept": kept,
        "brief": lines[:BRIEF_LINES],
    }
