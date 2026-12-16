"""People, roles and single sign-on.

Office OS has two ways to know who is calling:

* a named bearer token (auth.py), for scripts and MCP clients, and
* single sign-on through an identity-aware proxy, for people in a browser.

Single sign-on (OFFICE_OS_SSO=proxy)
  Put an identity-aware proxy in front of Office OS: oauth2-proxy, Pomerium,
  Cloudflare Access, an nginx or Envoy ingress with OIDC, or anything that
  speaks SAML to the company's identity provider (Okta, Entra ID, Google
  Workspace, Keycloak, ...). The proxy signs people in and forwards

      X-Forwarded-Email    who they are          (OFFICE_OS_SSO_USER_HEADER)
      X-Forwarded-Groups   their groups, a,b,c   (OFFICE_OS_SSO_GROUPS_HEADER)
      X-Office-OS-Proxy-Secret  a shared secret  (OFFICE_OS_SSO_SECRET_HEADER)

  Office OS trusts those headers only when the request comes from an address
  in OFFICE_OS_SSO_TRUSTED_PROXIES (default: loopback) AND carries the shared
  secret OFFICE_OS_SSO_SECRET. A request that fails either check gets no
  identity from its headers at all.

Roles
  A person's role comes from <state>/roles.json: by email first, then by
  group; the highest role wins. Someone with no role is refused, so adding a
  group to the identity provider never lets people in by itself.

      viewer    read
      operator  read, submit      (queue brain and mini worker tasks)
      approver  read, submit, approve   (decide Duet requests)
      admin     everything, plus admin  (audit export, roles)

  `python3 -m office_os role ...` manages the file.
"""
from __future__ import annotations

import hmac
import ipaddress
import json
import os
import re
import tempfile
from typing import Dict, FrozenSet, List, Mapping, Optional, Tuple

from . import auth
from .config import Settings, SSOConfig

ROLE_SCOPES: Dict[str, FrozenSet[str]] = {
    "viewer": frozenset({auth.READ}),
    "operator": frozenset({auth.READ, auth.SUBMIT}),
    "approver": frozenset({auth.READ, auth.SUBMIT, auth.APPROVE}),
    "admin": frozenset(auth.SCOPES),
}
ROLE_ORDER = ("viewer", "operator", "approver", "admin")
EMAIL_RE = re.compile(r"^[^\s@<>\"',;]{1,64}@[A-Za-z0-9.-]{1,253}$")
GROUP_RE = re.compile(r"^[^\x00-\x1f,]{1,200}$")
MAX_GROUPS = 200


class IdentityError(ValueError):
    pass


def _roles_file(settings: Settings):
    return settings.state / "roles.json"


def load_roles(settings: Settings) -> Dict[str, object]:
    try:
        data = json.loads(_roles_file(settings).read_text())
    except FileNotFoundError:
        return {"version": 1, "users": {}, "groups": {}}
    except (OSError, ValueError) as exc:
        raise IdentityError(f"can't read {_roles_file(settings)}: {exc}")
    if not isinstance(data, dict):
        raise IdentityError(f"{_roles_file(settings)} is not a JSON object")
    data.setdefault("users", {})
    data.setdefault("groups", {})
    for kind in ("users", "groups"):
        for who, role in list(data[kind].items()):
            if role not in ROLE_SCOPES:
                raise IdentityError(f"{_roles_file(settings)}: {kind} {who!r} has unknown role {role!r}")
    return data


def _save_roles(settings: Settings, data: Dict[str, object]) -> None:
    path = _roles_file(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".part")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _check_role(role: str) -> str:
    role = (role or "").strip().lower()
    if role not in ROLE_SCOPES:
        raise IdentityError(f"unknown role {role!r}; use {', '.join(ROLE_ORDER)}")
    return role


def normalise_email(email: str) -> str:
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise IdentityError(f"not an email address: {email!r}")
    return email


def set_role(settings: Settings, kind: str, who: str, role: str) -> None:
    """kind is 'user' (an email) or 'group' (a group name as the IdP sends it)."""
    role = _check_role(role)
    data = load_roles(settings)
    if kind == "user":
        data["users"][normalise_email(who)] = role
    elif kind == "group":
        who = (who or "").strip()
        if not GROUP_RE.match(who):
            raise IdentityError(f"not a group name: {who!r}")
        data["groups"][who] = role
    else:
        raise IdentityError("kind is 'user' or 'group'")
    _save_roles(settings, data)


def remove_role(settings: Settings, kind: str, who: str) -> bool:
    data = load_roles(settings)
    key = "users" if kind == "user" else "groups"
    name = who.strip().lower() if kind == "user" else who.strip()
    if data[key].pop(name, None) is None:
        return False
    _save_roles(settings, data)
    return True


def list_roles(settings: Settings) -> List[Dict[str, str]]:
    data = load_roles(settings)
    rows = [{"kind": "user", "who": w, "role": r} for w, r in sorted(data["users"].items())]
    rows += [{"kind": "group", "who": w, "role": r} for w, r in sorted(data["groups"].items())]
    return rows


def role_for(settings: Settings, email: str, groups: List[str]) -> Optional[str]:
    """The highest role this person has by email or by any of their groups."""
    data = load_roles(settings)
    found = []
    if email in data["users"]:
        found.append(data["users"][email])
    for g in groups:
        if g in data["groups"]:
            found.append(data["groups"][g])
    if not found:
        return None
    return max(found, key=ROLE_ORDER.index)


def principal_for_role(name: str, role: str, via: str) -> auth.Principal:
    return auth.Principal(name, ROLE_SCOPES[_check_role(role)], via)


# --- single sign-on through a proxy ------------------------------------------

def peer_trusted(sso: SSOConfig, peer: str) -> bool:
    try:
        addr = ipaddress.ip_address((peer or "").split("%", 1)[0])
    except ValueError:
        return False
    if getattr(addr, "ipv4_mapped", None):
        addr = addr.ipv4_mapped
    for net in sso.trusted_proxies:
        try:
            if addr in ipaddress.ip_network(net, strict=False):
                return True
        except ValueError:
            continue
    return False


def parse_groups(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    parts = [p.strip() for p in re.split(r"[,\n]", raw)]
    return [p for p in parts if p and GROUP_RE.match(p)][:MAX_GROUPS]


def sso_principal(settings: Settings, headers: Mapping[str, str],
                  peer: str) -> Tuple[Optional[auth.Principal], Optional[str]]:
    """(principal, None) for a signed-in person, (None, reason) when the request
    tried SSO and failed, and (None, None) when it didn't try at all.

    headers must look up names without regard to case (http.server's do).
    """
    sso = settings.sso
    if sso is None:
        return None, None
    raw_user = headers.get(sso.user_header)
    if not raw_user:
        return None, None
    if not peer_trusted(sso, peer):
        return None, "sign-in headers from an address that isn't a trusted proxy"
    presented = headers.get(sso.secret_header) or ""
    if not hmac.compare_digest(presented.encode(), sso.secret.encode()):
        return None, "sign-in headers without the proxy's secret"
    try:
        email = normalise_email(raw_user)
    except IdentityError as exc:
        return None, str(exc)
    groups = parse_groups(headers.get(sso.groups_header))
    try:
        role = role_for(settings, email, groups)
    except IdentityError as exc:
        return None, str(exc)
    if role is None:
        return None, f"{email} is signed in but has no role in Office OS; ask an admin"
    return principal_for_role(f"sso:{email}", role, "sso"), None
