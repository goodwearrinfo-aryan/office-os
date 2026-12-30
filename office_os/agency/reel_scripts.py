"""Office agency reel scripts.

Builds short reel scripts from trend notes and a product.
All outside calls are injected; nothing is posted or fetched.
"""

MAX_WORDS = 120

MEDICAL_TERMS = ("cure", "cures", "treat", "treats", "heal", "heals", "medical", "disease", "pain relief")
FALSE_CLAIM_TERMS = ("guaranteed", "no side effects", "100%", "miracle", "always works")
BRAND_NAMES = ("nike", "adidas", "apple", "samsung", "amazon", "sony", "dell")

REQUIRED_KEYS = ("hook", "shots", "on_screen_text", "caption", "hashtags")


def _word_count(text):
    """Count words in text."""
    return len(str(text).split())


def _script_text(script):
    """Join all script parts into one text."""
    parts = [script.get("hook", "")]
    shots = script.get("shots") or []
    parts.extend(str(s) for s in shots)
    parts.append(script.get("on_screen_text", ""))
    parts.append(script.get("caption", ""))
    hashtags = script.get("hashtags") or []
    parts.extend(str(h) for h in hashtags)
    return " ".join(str(p) for p in parts if p)


def check(script):
    """Return list of refusal reasons; empty means ok."""
    if not isinstance(script, dict):
        return ["script must be a dict"]
    reasons = []
    for key in REQUIRED_KEYS:
        if key not in script:
            reasons.append("missing key: " + key)
    if reasons:
        return reasons
    text = _script_text(script).lower()
    for term in MEDICAL_TERMS:
        if term in text:
            reasons.append("medical claim: " + term)
            break
    for term in FALSE_CLAIM_TERMS:
        if term in text:
            reasons.append("false claim: " + term)
            break
    for brand in BRAND_NAMES:
        if brand in text:
            reasons.append("other brand: " + brand)
            break
    if _word_count(text) > MAX_WORDS:
        reasons.append("over 120 words")
    return reasons


def _build_prompt(trends, product, n):
    """Build the prompt sent to the injected model."""
    trend_lines = []
    for t in trends or []:
        trend_lines.append(
            "- hook: {hook} | format: {fmt} | why: {why}".format(
                hook=t.get("hook", ""),
                fmt=t.get("format", ""),
                why=t.get("why_it_works", ""),
            )
        )
    points = ", ".join(str(p) for p in (product.get("selling_points") or []))
    return (
        "Office reel script writer. Product: {name} ({category}). "
        "Selling points: {points}. Write {n} short reel scripts. "
        "Each script: hook in first 2 seconds, 3 to 5 shots, on-screen text, "
        "caption and hashtags, under 120 words. No medical claims, no false "
        "claims, no other brands' names. Trends:\n{trends}"
    ).format(
        name=product.get("name", ""),
        category=product.get("category", ""),
        points=points,
        n=n,
        trends="\n".join(trend_lines),
    )


def scripts(trends, product, ask, n=3):
    """Ask the injected model for n checked reel scripts."""
    if not callable(ask):
        raise TypeError("ask must be callable")
    if not isinstance(n, int) or n < 1:
        raise ValueError("n must be a positive integer")
    prompt = _build_prompt(trends, product, n)
    result = ask(prompt)
    if not isinstance(result, list) or len(result) < n:
        raise ValueError("model returned too few scripts")
    out = []
    for s in result[:n]:
        reasons = check(s)
        if reasons:
            raise ValueError("script rejected: " + "; ".join(reasons))
        out.append(s)
    return out
