"""Upgrades the company controls: pinned versions, staged rollout, approval,
rollback and an audit trail for every step.

Office OS keeps each office on a known release and moves it forward only as
the company's policy allows. One policy per office (per tenant when there are
tenants), kept in ``<state>/upgrades/``:

    policy.json      how this office upgrades (below)
    proposals.json   each upgrade offered, and what became of it
    releases/<v>/    unpacked releases; ``current`` points at the live one
    previous         the version that ``rollback`` goes back to
    cache/           downloaded or staged archives, checked by SHA-256

The policy:

    mode        off | approve | auto. ``approve`` (the default) offers an
                upgrade and waits for someone with the approve scope. ``auto``
                approves on its own once the release has passed the staged
                rollout below. ``off`` does nothing.
    ring        canary | general. Canary offices take a release as soon as
                it appears. General offices take it only once the feed marks
                it general, or once it has run healthy on a canary office of
                this install for ``soak_hours``. A rollback on any canary
                stops the release for every general office of the install.
    pin         a version ("1.4.2") or a line ("1.4", which takes 1.4.x
                patches only). Nothing beyond the pin is offered.
    window      "HH:MM-HH:MM" in UTC. Approved upgrades apply only inside it.
    two_person  the person who asked for an upgrade can't also approve it.
    feed        where releases are listed: an https:// URL or a local file.
    health_cmd  a command run inside the new release before it goes live.
    restart_cmd a command run after the switch; if it fails, the switch is
                rolled back on its own.

Releases come from a feed (JSON):

    {"component": "office", "releases": [
      {"version": "1.4.2", "url": "https://.../office-1.4.2.tar.gz",
       "sha256": "<hex>", "ring": "canary", "notes": "..."}]}

or, for a site with no internet, from an archive an admin stages by hand
(``office-os upgrade stage FILE --version V``). Either way the archive's
SHA-256 must match before anything is unpacked, and the archive may not write
outside its own folder.

Going live is one atomic switch of the ``current`` link, so a service started
from ``<state>/upgrades/current`` always sees a whole release, and rollback is
the same switch back. Every check, offer, approval, refusal, apply, failure
and rollback is written to the tamper-evident audit log.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from . import audit
from .config import Settings

try:
    import fcntl
except ImportError:  # pragma: no cover - not on Windows
    fcntl = None  # type: ignore

MODES = ("off", "approve", "auto")
RINGS = ("canary", "general")
VERSION = re.compile(r"^[0-9]+(\.[0-9]+){0,3}([-+][0-9A-Za-z.-]{1,40})?$")
WINDOW = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]-([01][0-9]|2[0-3]):[0-5][0-9]$")
FEED_MAX = 1 << 20            # 1 MB of JSON is plenty for a release list
ARCHIVE_MAX = 512 << 20       # 512 MB per release archive
CMD_TIMEOUT = 300
KEEP_RELEASES = 3
POLICY_ACTOR = "policy"       # who approves in auto mode

DEFAULT_POLICY: Dict[str, Any] = {
    "component": "office",
    "mode": "approve",
    "ring": "general",
    "pin": None,
    "window": None,
    "two_person": False,
    "soak_hours": 24,
    "feed": None,
    "health_cmd": [],
    "restart_cmd": [],
}


class UpgradeError(ValueError):
    pass


# --- where things live -------------------------------------------------------

def root(settings: Settings) -> Path:
    return settings.state / "upgrades"


def install_state(settings: Settings) -> Path:
    """The install-wide state folder, shared by every tenant of this install.

    A tenant's state is <install>/tenants/<id>; the staged-rollout record lives
    at the install level so canary tenants can clear a release for the rest.
    """
    if getattr(settings, "tenant", None):
        return settings.state.parent.parent
    return settings.state


def _rollout_file(settings: Settings) -> Path:
    return install_state(settings) / "upgrades" / "rollout.json"


@contextlib.contextmanager
def _locked(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if fcntl is None:  # pragma: no cover
        yield
        return
    fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as exc:
        raise UpgradeError(f"can't read {path}: {exc}")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + "-")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# --- versions ----------------------------------------------------------------

def check_version(version: str) -> str:
    version = (version or "").strip()
    if not VERSION.match(version):
        raise UpgradeError(f"not a release version: {version!r} (use digits and dots, like 1.4.2)")
    return version


def version_key(version: str) -> Tuple[Tuple[int, ...], int, str]:
    main = re.split(r"[-+]", version, maxsplit=1)[0]
    nums = tuple(int(n) for n in main.split("."))
    nums = nums + (0,) * (4 - len(nums))
    prerelease = "-" in version
    return nums, 0 if prerelease else 1, version


def newer(a: str, b: Optional[str]) -> bool:
    return b is None or version_key(a) > version_key(b)


def within_pin(version: str, pin: Optional[str]) -> bool:
    if not pin:
        return True
    return version == pin or version.startswith(pin + ".")


# --- policy ------------------------------------------------------------------

def load_policy(settings: Settings) -> Dict[str, Any]:
    stored = _read_json(root(settings) / "policy.json", {})
    policy = dict(DEFAULT_POLICY)
    if isinstance(stored, dict):
        policy.update({k: v for k, v in stored.items() if k in DEFAULT_POLICY})
    return policy


def _check_cmd(value: Any, name: str) -> List[str]:
    if value in (None, "", []):
        return []
    if isinstance(value, str):
        import shlex
        value = shlex.split(value)
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise UpgradeError(f"{name} is a command: a list of words, or one string")
    return value


def _check_feed(value: Any) -> Optional[str]:
    if value in (None, ""):
        return None
    value = str(value).strip()
    scheme = urllib.parse.urlsplit(value).scheme
    if scheme == "https" or (scheme == "" and value.startswith("/")) or scheme == "file":
        return value
    raise UpgradeError("the feed is an https:// address or a full path to a local file")


def set_policy(settings: Settings, who: str, via: str, **changes: Any) -> Dict[str, Any]:
    unknown = set(changes) - set(DEFAULT_POLICY)
    if unknown:
        raise UpgradeError(f"unknown policy setting(s): {', '.join(sorted(unknown))}")
    policy = load_policy(settings)
    for key, value in changes.items():
        if key == "mode":
            if value not in MODES:
                raise UpgradeError(f"mode is one of {', '.join(MODES)}")
        elif key == "ring":
            if value not in RINGS:
                raise UpgradeError(f"ring is one of {', '.join(RINGS)}")
        elif key == "pin":
            value = None if value in (None, "", "none") else check_version(str(value))
        elif key == "window":
            value = None if value in (None, "", "none") else str(value).strip()
            if value and not WINDOW.match(value):
                raise UpgradeError("the window is HH:MM-HH:MM in UTC, like 02:00-05:00")
        elif key == "two_person":
            value = bool(value)
        elif key == "soak_hours":
            try:
                value = float(value)
            except (TypeError, ValueError):
                raise UpgradeError("soak_hours is a number of hours")
            if value < 0 or value > 24 * 90:
                raise UpgradeError("soak_hours is between 0 and 2160")
        elif key == "feed":
            value = _check_feed(value)
        elif key in ("health_cmd", "restart_cmd"):
            value = _check_cmd(value, key)
        elif key == "component":
            value = str(value or "").strip()
            if not re.match(r"^[a-z0-9][a-z0-9-]{0,39}$", value):
                raise UpgradeError("component is a short lowercase name, like office")
        policy[key] = value
    with _locked(root(settings) / "lock"):
        _write_json(root(settings) / "policy.json", policy)
    audit.record(settings, who, via, "upgrade_policy", dict(changes), True)
    return policy


def in_window(window: Optional[str], now: float) -> bool:
    if not window:
        return True
    start, end = window.split("-")
    t = datetime.fromtimestamp(now, timezone.utc).strftime("%H:%M")
    if start <= end:
        return start <= t < end
    return t >= start or t < end   # a window across midnight, like 22:00-02:00


# --- releases on disk ----------------------------------------------------------

def current_version(settings: Settings) -> Optional[str]:
    link = root(settings) / "current"
    try:
        return Path(os.readlink(link)).name
    except OSError:
        return None


def previous_version(settings: Settings) -> Optional[str]:
    try:
        text = (root(settings) / "previous").read_text().strip()
    except OSError:
        return None
    return text or None


def installed(settings: Settings) -> List[str]:
    folder = root(settings) / "releases"
    if not folder.is_dir():
        return []
    names = [p.name for p in folder.iterdir() if p.is_dir() and VERSION.match(p.name)]
    return sorted(names, key=version_key)


def _switch(settings: Settings, version: str) -> None:
    """Point ``current`` at releases/<version> in one atomic rename."""
    base = root(settings)
    tmp = base / f".current-{secrets.token_hex(4)}"
    os.symlink(Path("releases") / version, tmp)
    os.replace(tmp, base / "current")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_members(tar: tarfile.TarFile, dest: Path) -> List[tarfile.TarInfo]:
    """Refuse an archive that would write outside dest, or holds devices."""
    out = []
    real = dest.resolve()
    for m in tar.getmembers():
        name = m.name
        if name.startswith("/") or ".." in Path(name).parts:
            raise UpgradeError(f"the archive has an unsafe path: {name}")
        if not (m.isfile() or m.isdir() or m.issym()):
            raise UpgradeError(f"the archive has a special file: {name}")
        target = (dest / name).resolve()
        if real not in target.parents and target != real:
            raise UpgradeError(f"the archive has an unsafe path: {name}")
        if m.issym():
            link = (dest / name).parent / m.linkname
            if os.path.isabs(m.linkname) or real not in link.resolve().parents:
                raise UpgradeError(f"the archive has a link out of its folder: {name}")
        m.mode = (m.mode or 0o644) & 0o755
        m.uid = m.gid = 0
        m.uname = m.gname = ""
        out.append(m)
    return out


def _unpack(archive: Path, dest: Path) -> None:
    dest.mkdir(parents=True, mode=0o755)
    with tarfile.open(archive, "r:*") as tar:
        members = _safe_members(tar, dest)
        try:
            tar.extractall(dest, members=members, filter="data")  # type: ignore[call-arg]
        except TypeError:  # Python before 3.12 has no filter; members are checked above
            tar.extractall(dest, members=members)  # nosec B202
    # An archive with one top folder (office-1.4.2/...) is lifted up one level.
    entries = list(dest.iterdir())
    if len(entries) == 1 and entries[0].is_dir() and not entries[0].is_symlink():
        inner = entries[0]
        for child in list(inner.iterdir()):
            os.replace(child, dest / child.name)
        inner.rmdir()


def _fetch(url: str, out: Path, limit: int) -> None:
    scheme = urllib.parse.urlsplit(url).scheme
    if scheme == "file":
        src = Path(urllib.parse.unquote(urllib.parse.urlsplit(url).path))
    elif scheme == "" and url.startswith("/"):
        src = Path(url)
    elif scheme == "https":
        src = None
    else:
        raise UpgradeError("releases come over https:// or from a local file")
    if src is not None:
        if src.stat().st_size > limit:
            raise UpgradeError(f"{src} is larger than {limit} bytes")
        shutil.copyfile(src, out)
        return
    req = urllib.request.Request(url, headers={"User-Agent": "office-os-upgrades"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(out, "wb") as fh:  # nosec B310
        if resp.geturl() and urllib.parse.urlsplit(resp.geturl()).scheme != "https":
            raise UpgradeError("the release download left https")
        got = 0
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            got += len(chunk)
            if got > limit:
                raise UpgradeError(f"the download is larger than {limit} bytes")
            fh.write(chunk)


def _run(cmd: List[str], cwd: Path, version: str) -> Tuple[bool, str]:
    if not cmd:
        return True, ""
    env = dict(os.environ, OFFICE_RELEASE=version, OFFICE_RELEASE_DIR=str(cwd))
    try:
        done = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True,  # nosec B603
                              text=True, timeout=CMD_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    tail = (done.stdout + done.stderr).strip()[-500:]
    return done.returncode == 0, tail


# --- the feed and the staged rollout ------------------------------------------

def read_feed(policy: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not policy.get("feed"):
        return []
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "feed.json"
        _fetch(policy["feed"], out, FEED_MAX)
        try:
            data = json.loads(out.read_text())
        except ValueError as exc:
            raise UpgradeError(f"the feed isn't JSON: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("releases"), list):
        raise UpgradeError("the feed needs a releases list")
    if data.get("component") not in (None, policy["component"]):
        raise UpgradeError(f"the feed is for {data.get('component')}, not {policy['component']}")
    out_list = []
    for r in data["releases"]:
        if not isinstance(r, dict):
            continue
        try:
            version = check_version(str(r.get("version", "")))
        except UpgradeError:
            continue
        sha = str(r.get("sha256", "")).lower()
        if not re.match(r"^[0-9a-f]{64}$", sha) or not r.get("url"):
            continue
        out_list.append({"version": version, "url": str(r["url"]), "sha256": sha,
                         "ring": r.get("ring") if r.get("ring") in RINGS else "canary",
                         "notes": str(r.get("notes", ""))[:500]})
    return sorted(out_list, key=lambda r: version_key(r["version"]))


def _rollout(settings: Settings) -> Dict[str, Any]:
    data = _read_json(_rollout_file(settings), {})
    return data if isinstance(data, dict) else {}


def _mark_rollout(settings: Settings, component: str, version: str, field: str,
                  now: float, target: str) -> None:
    path = _rollout_file(settings)
    with _locked(path.with_name("rollout.lock")):
        data = _rollout(settings)
        entry = data.setdefault(component, {}).setdefault(version, {})
        entry.setdefault(field, now)
        entry.setdefault(field + "_by", target)
        _write_json(path, data)


def cleared_for(settings: Settings, policy: Dict[str, Any], release: Dict[str, Any],
                now: float) -> Tuple[bool, str]:
    """Whether this office's ring may take the release yet, and why not."""
    seen = _rollout(settings).get(policy["component"], {}).get(release["version"], {})
    if seen.get("rolled_back"):
        return False, f"rolled back on {seen.get('rolled_back_by')}; held for every office"
    if policy["ring"] == "canary" or release.get("ring") == "general":
        return True, ""
    healthy = seen.get("healthy")
    if healthy is None:
        return False, "waiting for a canary office to run it first"
    left = healthy + float(policy["soak_hours"]) * 3600 - now
    if left > 0:
        return False, f"canary soak has {left / 3600:.1f} hours left"
    return True, ""


# --- proposals ---------------------------------------------------------------

def _proposals(settings: Settings) -> List[Dict[str, Any]]:
    data = _read_json(root(settings) / "proposals.json", [])
    return data if isinstance(data, list) else []


def _save_proposals(settings: Settings, rows: List[Dict[str, Any]]) -> None:
    _write_json(root(settings) / "proposals.json", rows[-200:])


def _target(settings: Settings) -> str:
    return getattr(settings, "tenant", None) or "default"


def _find(rows: List[Dict[str, Any]], pid: str) -> Dict[str, Any]:
    for row in rows:
        if row["id"] == pid:
            return row
    raise UpgradeError(f"no upgrade {pid}")


def _offer(settings: Settings, rows: List[Dict[str, Any]], release: Dict[str, Any],
           who: str, now: float) -> Optional[Dict[str, Any]]:
    """Add a pending proposal for release unless one is open; older open ones are superseded."""
    for row in rows:
        if row["version"] == release["version"] and row["status"] in ("pending", "approved"):
            return None
    for row in rows:
        if row["status"] in ("pending", "approved") and version_key(row["version"]) < version_key(release["version"]):
            row["status"] = "superseded"
            row["decided_at"] = now
    row = {"id": "u-" + secrets.token_hex(4), "version": release["version"],
           "from": current_version(settings), "url": release.get("url"),
           "sha256": release["sha256"], "notes": release.get("notes", ""),
           "status": "pending", "created": now, "created_by": who,
           "approved_by": None, "decided_at": None, "applied_at": None, "error": None}
    rows.append(row)
    return row


def check(settings: Settings, who: str = POLICY_ACTOR, via: str = "cli",
          now: Optional[float] = None) -> Dict[str, Any]:
    """Read the feed and offer the newest release this office may take."""
    now = time.time() if now is None else now
    policy = load_policy(settings)
    current = current_version(settings)
    try:
        releases = read_feed(policy)
    except (OSError, UpgradeError) as exc:
        audit.record(settings, who, via, "upgrade_check", {"feed": policy.get("feed")}, False, str(exc))
        raise UpgradeError(f"couldn't read the release feed: {exc}")
    held: List[Dict[str, str]] = []
    choice = None
    for release in reversed(releases):
        if not newer(release["version"], current):
            break
        if not within_pin(release["version"], policy["pin"]):
            held.append({"version": release["version"], "why": f"pinned to {policy['pin']}"})
            continue
        ok, why = cleared_for(settings, policy, release, now)
        if not ok:
            held.append({"version": release["version"], "why": why})
            continue
        choice = release
        break
    offered = None
    with _locked(root(settings) / "lock"):
        rows = _proposals(settings)
        if choice and policy["mode"] != "off":
            offered = _offer(settings, rows, choice, who, now)
            if offered and policy["mode"] == "auto":
                offered["status"] = "approved"
                offered["approved_by"] = POLICY_ACTOR
                offered["decided_at"] = now
        _save_proposals(settings, rows)
    audit.record(settings, who, via, "upgrade_check",
                 {"current": current, "offered": offered and offered["version"],
                  "held": [h["version"] for h in held]}, True)
    if offered:
        audit.record(settings, who, via, "upgrade_offer",
                     {"id": offered["id"], "version": offered["version"],
                      "auto_approved": offered["status"] == "approved"}, True)
    return {"current": current, "latest": releases[-1]["version"] if releases else None,
            "offered": offered, "held": held}


def stage(settings: Settings, archive: Path, version: str, who: str, via: str = "cli",
          notes: str = "", now: Optional[float] = None) -> Dict[str, Any]:
    """Offer a release from an archive on this machine (for sites with no internet)."""
    now = time.time() if now is None else now
    version = check_version(version)
    archive = Path(archive).expanduser()
    if not archive.is_file():
        raise UpgradeError(f"no archive at {archive}")
    if archive.stat().st_size > ARCHIVE_MAX:
        raise UpgradeError("the archive is too large")
    cache = root(settings) / "cache"
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    kept = cache / f"{version}.tar.gz"
    shutil.copyfile(archive, kept)
    release = {"version": version, "url": str(kept), "sha256": _sha256(kept), "notes": notes}
    with _locked(root(settings) / "lock"):
        rows = _proposals(settings)
        row = _offer(settings, rows, release, who, now)
        _save_proposals(settings, rows)
    if row is None:
        raise UpgradeError(f"{version} is already waiting")
    audit.record(settings, who, via, "upgrade_stage",
                 {"id": row["id"], "version": version, "sha256": row["sha256"]}, True)
    return row


def decide(settings: Settings, pid: str, approve: bool, who: str, via: str = "cli",
           note: str = "", now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    policy = load_policy(settings)
    tool = "upgrade_approve" if approve else "upgrade_refuse"
    try:
        with _locked(root(settings) / "lock"):
            rows = _proposals(settings)
            row = _find(rows, pid)
            if row["status"] != "pending":
                raise UpgradeError(f"{pid} is {row['status']}, not waiting for a decision")
            if (approve and policy["two_person"] and row["created_by"] == who
                    and who != POLICY_ACTOR):
                raise UpgradeError("this office needs a second person to approve an upgrade "
                                   "they asked for")
            row["status"] = "approved" if approve else "refused"
            row["approved_by" if approve else "refused_by"] = who
            row["decided_at"] = now
            if note:
                row["note"] = note[:300]
            _save_proposals(settings, rows)
    except UpgradeError as exc:
        audit.record(settings, who, via, tool, {"id": pid}, False, str(exc))
        raise
    audit.record(settings, who, via, tool, {"id": pid, "version": row["version"]}, True)
    return row


def apply(settings: Settings, who: str = POLICY_ACTOR, via: str = "cli",
          pid: Optional[str] = None, ignore_window: bool = False,
          now: Optional[float] = None) -> Dict[str, Any]:
    """Put an approved upgrade live: verify, unpack, health-check, switch, restart."""
    now = time.time() if now is None else now
    policy = load_policy(settings)
    if not ignore_window and not in_window(policy["window"], now):
        raise UpgradeError(f"outside the upgrade window {policy['window']} UTC")
    base = root(settings)
    with _locked(base / "lock"):
        rows = _proposals(settings)
        if pid:
            row = _find(rows, pid)
        else:
            ready = [r for r in rows if r["status"] == "approved"]
            if not ready:
                raise UpgradeError("nothing approved to apply")
            row = max(ready, key=lambda r: version_key(r["version"]))
        if row["status"] != "approved":
            raise UpgradeError(f"{row['id']} is {row['status']}; it must be approved first")
        version = row["version"]
        ok, error = _install(settings, policy, row)
        if ok:
            before = current_version(settings)
            if before == version:
                ok, error = False, f"{version} is already live"
        if ok:
            _switch(settings, version)
            if before:
                (base / "previous").write_text(before + "\n")
            good, tail = _run(policy["restart_cmd"], base / "current", version)
            if not good:
                if before:
                    _switch(settings, before)
                    _run(policy["restart_cmd"], base / "current", before)
                ok, error = False, f"restart failed, so it went back to {before}: {tail}"
        row["status"] = "applied" if ok else "failed"
        row["applied_at" if ok else "failed_at"] = now
        row["applied_by" if ok else "failed_by"] = who
        row["error"] = None if ok else error
        _save_proposals(settings, rows)
        if ok:
            _prune(settings)
    audit.record(settings, who, via, "upgrade_apply",
                 {"id": row["id"], "version": version, "from": row.get("from")}, ok, error)
    if not ok:
        raise UpgradeError(error or "the upgrade failed")
    if policy["ring"] == "canary":
        _mark_rollout(settings, policy["component"], version, "healthy", now, _target(settings))
    return row


def _install(settings: Settings, policy: Dict[str, Any], row: Dict[str, Any]) -> Tuple[bool, str]:
    """Fetch, verify and unpack a release. Returns (ok, error)."""
    base = root(settings)
    version = row["version"]
    dest = base / "releases" / version
    if dest.is_dir():
        return True, ""
    cache = base / "cache"
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    archive = cache / f"{version}.tar.gz"
    try:
        if not archive.is_file() or _sha256(archive) != row["sha256"]:
            if not row.get("url"):
                return False, "no download address for this release"
            part = cache / f".{version}.part"
            _fetch(row["url"], part, ARCHIVE_MAX)
            os.replace(part, archive)
        got = _sha256(archive)
        if got != row["sha256"]:
            archive.unlink(missing_ok=True)
            return False, f"checksum mismatch: expected {row['sha256']}, got {got}"
        work = base / "releases" / f".{version}.partial"
        if work.exists():
            shutil.rmtree(work)
        work.parent.mkdir(parents=True, exist_ok=True)
        _unpack(archive, work)
    except (OSError, tarfile.TarError, UpgradeError) as exc:
        return False, f"couldn't unpack {version}: {exc}"
    good, tail = _run(policy["health_cmd"], work, version)
    if not good:
        shutil.rmtree(work, ignore_errors=True)
        return False, f"health check failed: {tail}"
    os.replace(work, dest)
    return True, ""


def _prune(settings: Settings) -> None:
    """Keep the live release, the previous one and a few more; drop older ones."""
    keep = {current_version(settings), previous_version(settings)}
    names = installed(settings)
    for name in names[:-KEEP_RELEASES]:
        if name not in keep:
            shutil.rmtree(root(settings) / "releases" / name, ignore_errors=True)


def rollback(settings: Settings, who: str, via: str = "cli", reason: str = "",
             now: Optional[float] = None) -> Dict[str, Any]:
    """Go back to the release before this one, and hold the bad one."""
    now = time.time() if now is None else now
    policy = load_policy(settings)
    base = root(settings)
    with _locked(base / "lock"):
        bad = current_version(settings)
        back = previous_version(settings)
        if not bad or not back or not (base / "releases" / back).is_dir():
            audit.record(settings, who, via, "upgrade_rollback", {"from": bad}, False,
                         "no earlier release to go back to")
            raise UpgradeError("there's no earlier release to go back to")
        _switch(settings, back)
        (base / "previous").write_text(bad + "\n")
        good, tail = _run(policy["restart_cmd"], base / "current", back)
        rows = _proposals(settings)
        for row in reversed(rows):
            if row["version"] == bad and row["status"] == "applied":
                row["status"] = "rolled_back"
                row["rolled_back_at"] = now
                row["rolled_back_by"] = who
                if reason:
                    row["note"] = reason[:300]
                break
        _save_proposals(settings, rows)
    _mark_rollout(settings, policy["component"], bad, "rolled_back", now, _target(settings))
    audit.record(settings, who, via, "upgrade_rollback",
                 {"from": bad, "to": back, "reason": reason[:300]}, good,
                 None if good else f"restart after rollback failed: {tail}")
    return {"from": bad, "to": back, "restarted": good}


def run(settings: Settings, now: Optional[float] = None) -> Dict[str, Any]:
    """One pass for a timer: check the feed, then apply what's approved and in the window."""
    now = time.time() if now is None else now
    policy = load_policy(settings)
    if policy["mode"] == "off":
        return {"mode": "off"}
    out: Dict[str, Any] = {"mode": policy["mode"]}
    if policy["feed"]:
        out["check"] = check(settings, POLICY_ACTOR, "timer", now)
    ready = [r for r in _proposals(settings) if r["status"] == "approved"]
    if ready and in_window(policy["window"], now):
        try:
            out["applied"] = apply(settings, POLICY_ACTOR, "timer", now=now)
        except UpgradeError as exc:
            out["error"] = str(exc)
    elif ready:
        out["waiting_for_window"] = policy["window"]
    return out


def status(settings: Settings) -> Dict[str, Any]:
    rows = _proposals(settings)
    return {"policy": load_policy(settings), "current": current_version(settings),
            "previous": previous_version(settings), "installed": installed(settings),
            "waiting": [r for r in rows if r["status"] in ("pending", "approved")],
            "history": rows[-20:][::-1]}
