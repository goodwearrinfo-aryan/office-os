"""Office app names: human-readable role names for workers."""
import re
from collections import Counter

_TEAM_TO_ROLE = {
    "Product": "Planner",
    "Engineering": "Builder",
    "Quality": "Tester",
    "Operations": "Operator",
    "Growth": "Writer",
    "Training": "Coach",
}


def people(workers):
    """Map each worker name to its role name, numbering duplicates."""
    name_to_role = {}
    role_counts = Counter()

    for w in workers:
        name = w["name"]
        if name in name_to_role:
            continue
        team = w.get("team")
        role = _TEAM_TO_ROLE.get(team, "Helper")
        name_to_role[name] = role
        role_counts[role] += 1

    role_counters = {role: 0 for role, count in role_counts.items() if count > 1}
    result = {}
    for name, role in name_to_role.items():
        if role in role_counters:
            role_counters[role] += 1
            result[name] = f"{role} {role_counters[role]}"
        else:
            result[name] = role
    return result


def model(name):
    """Return the model name before ' #'."""
    if name is None:
        return ""
    if " #" in name:
        return name.split(" #")[0]
    return name


def say(text, who):
    """Replace worker names (with #) in text with their roles from who."""
    if text is None:
        return ""
    if not who:
        return text

    names_with_hash = [name for name in who if "#" in name]
    names_with_hash.sort(key=len, reverse=True)

    result = text
    for name in names_with_hash:
        pattern = re.escape(name) + r"(?!\d)"
        result = re.sub(pattern, who[name], result)
    return result
