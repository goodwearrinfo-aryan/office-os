"""Draft marketplace listing copy. Nothing is published."""

LIMITS = {
    "amazon": {"title": 200, "bullet": 500, "description": 2000},
    "flipkart": {"title": 150, "bullet": 300, "description": 1500},
    "generic": {"title": 150, "bullet": 300, "description": 1000},
}


def write(product, voice, ask):
    """Ask the injected model for a title, five bullets and a description."""
    marketplace = product.get("marketplace", "generic")
    limits = LIMITS.get(marketplace, LIMITS["generic"])
    prompt = _prompt(product, voice, limits)
    raw = ask(prompt)
    title = _fit(raw.get("title", ""), limits["title"])
    bullets = [_fit(b, limits["bullet"]) for b in raw.get("bullets", [])][:5]
    description = _fit(raw.get("description", ""), limits["description"])
    if not title or len(bullets) < 5 or not description:
        raise ValueError("model returned an incomplete listing")
    return {
        "marketplace": marketplace,
        "title": title,
        "bullets": bullets,
        "description": description,
    }


def _prompt(product, voice, limits):
    return (
        "Write a marketplace listing for this product. "
        "Use only facts given; never invent claims. "
        "Return title, five bullets and a description. "
        "Limits: title %d chars, bullet %d chars, description %d chars. "
        "Product: %s. Voice notes: %s"
        % (limits["title"], limits["bullet"], limits["description"],
           product.get("name", ""), voice or "")
    )


def _fit(text, limit):
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut or text[:limit]
