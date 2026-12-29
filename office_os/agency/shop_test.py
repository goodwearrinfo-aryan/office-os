"""Test-shopper planner and driver for Office.

Built switched off: does nothing unless the owner sets OFFICE_SHOP_TEST=on.
Even then it only prepares drafts or Approvals-tab requests; nothing is
sent, paid or changed without the owner's yes.
"""

import os

_ENV_FLAG = "OFFICE_SHOP_TEST"
_STEP_PATHS = ["/", "/product", "/size", "/cart", "/checkout"]
_STEP_NAMES = ["home", "product", "size", "cart", "checkout"]


def _enabled():
    return os.environ.get(_ENV_FLAG, "").strip().lower() == "on"


def plan(store_url):
    """List the steps a test shopper takes, or an empty plan when off."""
    if not _enabled():
        return {"enabled": False, "store_url": store_url, "steps": []}
    base = (store_url or "").rstrip("/")
    steps = [
        {"step": name, "url": base + path}
        for name, path in zip(_STEP_NAMES, _STEP_PATHS)
    ]
    return {"enabled": True, "store_url": store_url, "steps": steps}


def run(steps, browser):
    """Drive an injected browser up to the checkout page.

    Never enters payment details or places an order. Returns the first
    broken step, or None if every step loaded.
    """
    if not _enabled():
        return {"enabled": False, "first_broken": None, "results": []}
    results = []
    for item in steps or []:
        if isinstance(item, dict):
            name, url = item.get("step"), item.get("url")
        else:
            name, url = item, item
        try:
            ok = bool(browser.visit(url))
        except Exception:
            ok = False
        results.append({"step": name, "ok": ok})
        if not ok:
            return {
                "enabled": True,
                "first_broken": name,
                "results": results,
                "approval_request": {
                    "action": "shop_test",
                    "status": "pending_owner_yes",
                },
            }
    return {
        "enabled": True,
        "first_broken": None,
        "results": results,
        "approval_request": {
            "action": "shop_test",
            "status": "pending_owner_yes",
        },
    }
