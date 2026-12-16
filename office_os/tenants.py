"""Customers (tenants): one Office OS serving several offices, each kept apart.

Each tenant is its own office (its own brain database, inboxes and reports,
usually its own brain process) and its own Office OS state: tokens, roles and
audit log live in ``<state>/tenants/<id>/``. A token or role made for one
tenant does not exist in another's files, so isolation comes from where the
data is kept, not from a filter that could be forgotten.

People reach a tenant at ``/t/<id>/`` (dashboard, ``/t/<id>/api/...``,
``/t/<id>/mcp``, ``/t/<id>/metrics``). The CLI takes ``--tenant ID``.
Without any tenants, Office OS works exactly as before. With
``OFFICE_OS_TENANTS_ONLY=1`` the unprefixed paths are switched off, so a
hosted deployment has no "default" office that someone could reach by
mistake.

The registry is ``<state>/tenants.json``, written atomically, mode 0600:

    {"acme": {"name": "Acme Ltd", "office_tree": "/srv/acme/office",
              "created": 1765876800.0}}
"""
from __future__ import annotations

import dataclasses
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .config import Settings

TENANT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
PREFIX = "/t/"
# Paths a tenant may set beyond office_tree; each defaults from office_tree.
PATH_KEYS = ("brain_db", "brain_inbox", "reports", "mini_root", "duet_cli")


class TenantError(ValueError):
    pass


def registry_file(base: Settings) -> Path:
    return base.state / "tenants.json"


def _read(base: Settings) -> Dict[str, Dict[str, Any]]:
    try:
        data = json.loads(registry_file(base).read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise TenantError(f"can't read {registry_file(base)}: {exc}")
    return data if isinstance(data, dict) else {}


def _write(base: Settings, data: Dict[str, Dict[str, Any]]) -> None:
    path = registry_file(base)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tenants-")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def check_id(tenant_id: str) -> str:
    tenant_id = (tenant_id or "").strip().lower()
    if not TENANT_ID.match(tenant_id):
        raise TenantError("a tenant id is 1-40 lowercase letters, digits or hyphens, "
                          "starting with a letter or digit")
    return tenant_id


def add(base: Settings, tenant_id: str, office_tree: str, name: str = "",
        **paths: Optional[str]) -> Dict[str, Any]:
    tenant_id = check_id(tenant_id)
    data = _read(base)
    if tenant_id in data:
        raise TenantError(f"tenant {tenant_id} already exists")
    entry: Dict[str, Any] = {"name": name or tenant_id,
                             "office_tree": str(Path(office_tree).expanduser()),
                             "created": time.time()}
    for key, value in paths.items():
        if key not in PATH_KEYS:
            raise TenantError(f"unknown tenant setting {key}")
        if value:
            entry[key] = str(Path(value).expanduser())
    data[tenant_id] = entry
    _write(base, data)
    state_dir(base, tenant_id).mkdir(parents=True, exist_ok=True, mode=0o700)
    return {"id": tenant_id, **entry}


def remove(base: Settings, tenant_id: str) -> bool:
    """Take a tenant off the registry. Its state folder is kept for the record."""
    tenant_id = check_id(tenant_id)
    data = _read(base)
    if tenant_id not in data:
        return False
    del data[tenant_id]
    _write(base, data)
    return True


def list_all(base: Settings) -> List[Dict[str, Any]]:
    return [{"id": k, **v} for k, v in sorted(_read(base).items())]


def state_dir(base: Settings, tenant_id: str) -> Path:
    return base.state / "tenants" / tenant_id


def settings_for(base: Settings, tenant_id: str) -> Optional[Settings]:
    """The Settings for one tenant, or None if there is no such tenant."""
    if not TENANT_ID.match(tenant_id or ""):
        return None
    entry = _read(base).get(tenant_id)
    if not entry:
        return None
    tree = Path(entry["office_tree"])

    def path(key: str, default: Path) -> Path:
        return Path(entry[key]) if entry.get(key) else default

    return dataclasses.replace(
        base,
        tenant=tenant_id,
        office_tree=tree,
        brain_db=path("brain_db", tree / "brain" / "brain.db"),
        brain_inbox=path("brain_inbox", tree / "brain" / "inbox"),
        reports=path("reports", tree / "reports"),
        mini_root=path("mini_root", tree.parent / "ai-office"),
        duet_cli=Path(entry["duet_cli"]) if entry.get("duet_cli") else None,
        state_dir=state_dir(base, tenant_id),
        token=None,  # the older single owner token is never a tenant's
    )


def split_path(path: str) -> Tuple[Optional[str], str]:
    """'/t/acme/api/tasks' -> ('acme', '/api/tasks'); '/api/tasks' -> (None, '/api/tasks')."""
    if not path.startswith(PREFIX):
        return None, path
    rest = path[len(PREFIX):]
    tenant_id, sep, tail = rest.partition("/")
    return tenant_id, "/" + tail if sep else "/"
