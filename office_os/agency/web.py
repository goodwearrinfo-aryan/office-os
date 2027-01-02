"""The approval dashboard's routes: /agency (the page) and /api/agency/*.

Reading needs the read scope (as for the rest of Office OS). Deciding a check
or a release needs the approve scope and the person's own words in
`owner_said`, and every decision goes in the audit log.
"""
from __future__ import annotations

from http import HTTPStatus
from importlib import resources
from typing import Any, Dict, List, Optional, Tuple

from .. import audit, auth
from . import checks, comparison, releases
from .brain import Brain


def page() -> bytes:
    return resources.files("office_os.agency").joinpath("console.html").read_bytes()


def editor_file(name: str) -> bytes:
    if name not in ("index.html", "editor.js"):
        raise ValueError(name)
    return resources.files("office_os.agency").joinpath("editor", name).read_bytes()


def route(settings, method: str, parts: List[str], query: Dict[str, str],
          body: Optional[Dict[str, Any]], principal) -> Tuple[int, Any]:
    rest = parts[2:]
    if method == "GET":
        if rest == ["checks"]:
            return HTTPStatus.OK, checks.listing(settings, query.get("status") or None)
        if rest == ["releases"]:
            return HTTPStatus.OK, releases.listing(settings, query.get("piece") or None)
        if len(rest) == 2 and rest[0] == "compare":
            try:
                last = [r for r in releases.listing(settings, rest[1]) if r.get("comparison")]
                return HTTPStatus.OK, (last[-1]["comparison"] if last else
                                       comparison.score(rest[1], ()))
            except ValueError as exc:
                return HTTPStatus.NOT_FOUND, {"error": str(exc)}
        if rest == ["brain"]:
            return HTTPStatus.OK, Brain(settings).usage_today()
        if rest == ["sales"]:
            from .space import sales_text
            return HTTPStatus.OK, sales_text(settings)
        if rest == ["n8n"]:
            from .space import n8n_summary
            return HTTPStatus.OK, n8n_summary(settings)
        return HTTPStatus.NOT_FOUND, {"error": "not found"}

    if method == "POST" and len(rest) == 3 and rest[2] in ("approve", "decline"):
        kind, n, verb = rest
        if kind not in ("checks", "releases"):
            return HTTPStatus.NOT_FOUND, {"error": "not found"}
        tool = f"agency_{kind}_{verb}"
        if principal is None or not principal.can(auth.APPROVE):
            if principal is not None:
                audit.record(settings, principal.name, principal.via, tool, {"id": n}, False,
                             "needs the approve scope")
            return HTTPStatus.FORBIDDEN, {"error": "deciding needs the 'approve' scope"}
        said = (body or {}).get("owner_said")
        try:
            if kind == "checks":
                out = checks.decide(settings, n, verb == "approve", said, principal.name)
            else:
                out = releases.decide(settings, n, verb == "approve", said, principal.name,
                                      override=bool((body or {}).get("override")))
        except (checks.CheckError, releases.ReleaseError) as exc:
            audit.record(settings, principal.name, principal.via, tool, {"id": n}, False, str(exc))
            return HTTPStatus.CONFLICT, {"error": str(exc)}
        audit.record(settings, principal.name, principal.via, tool,
                     {"id": n, "owner_said": out.get("owner_said") or said}, True)
        return HTTPStatus.OK, out
    return HTTPStatus.NOT_FOUND, {"error": "not found"}
