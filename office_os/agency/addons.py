from __future__ import annotations

import fnmatch
import hashlib
import importlib
import io
import json
import os
import pkgutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from office_os.agency import store


class AddonError(RuntimeError):
    """Raised when an add-on operation fails."""


@dataclass(frozen=True)
class Addon:
    """Immutable add-on description."""
    key: str
    name: str
    line: str
    repo: str
    commit: str
    version: str
    licence: str
    notice: str
    keep: Tuple[str, ...]
    digest: str


def matches(path: str, keep: Tuple[str, ...]) -> bool:
    """Return True if path matches any pattern in keep.

    Each pattern must have the same number of '/' parts as path.
    Each part is matched with fnmatch.fnmatchcase.
    """
    path_parts = path.split('/')
    for pattern in keep:
        pattern_parts = pattern.split('/')
        if len(pattern_parts) != len(path_parts):
            continue
        if all(fnmatch.fnmatchcase(p, pat) for p, pat in zip(path_parts, pattern_parts)):
            return True
    return False


def fingerprint(files: Dict[str, bytes]) -> str:
    """Compute SHA256 over sorted paths: path + '\\n' + sha256(bytes) + '\\n'."""
    h = hashlib.sha256()
    for path in sorted(files):
        h.update(path.encode())
        h.update(b'\n')
        file_hash = hashlib.sha256(files[path]).hexdigest()
        h.update(file_hash.encode())
        h.update(b'\n')
    return h.hexdigest()


def folder(settings, addon: Addon) -> Path:
    """Return the add-on's installation folder."""
    return store.agency_root(settings) / 'addons' / addon.key / addon.commit


def need(settings, addon: Addon) -> Path:
    """Return the add-on folder if installed, else raise AddonError with install command."""
    target = folder(settings, addon)
    if (target / '.ready').is_file():
        return target
    raise AddonError(
        f"Add-on '{addon.key}' not installed. Run: python3 -m office_os.agency.addons add {addon.key}"
    )


def _default_get(url: str) -> bytes:
    """Default downloader: urllib, 60s timeout, max 60MB, same host only."""
    req = urllib.request.Request(url, headers={'User-Agent': 'Office/1.0'})
    with urllib.request.urlopen(req, timeout=60) as resp:  # nosec B310
        if resp.geturl() != url:
            raise AddonError("Redirect not allowed")
        data = resp.read(60 * 1024 * 1024 + 1)
        if len(data) > 60 * 1024 * 1024:
            raise AddonError("Download exceeds 60 MB")
        return data


def add(settings, addon: Addon, get: Optional[Callable[[str], bytes]] = None,
        check: Optional[Callable[[Path], None]] = None) -> Path:
    """Download, verify, and install add-on. Returns the installed folder."""
    target = folder(settings, addon)
    if (target / '.ready').is_file():
        return target

    get = get or _default_get
    url = f"https://codeload.github.com/{addon.repo}/tar.gz/{addon.commit}"
    tarball = get(url)

    # Extract in memory
    extracted: Dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(tarball), mode='r:gz') as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            name = member.name
            # Drop first folder
            parts = name.split('/', 1)
            if len(parts) != 2:
                continue
            rel = parts[1]
            # Skip absolute and '..'
            if os.path.isabs(rel) or '..' in rel.split('/'):
                continue
            if not matches(rel, addon.keep):
                continue
            data = tf.extractfile(member).read()
            extracted[rel] = data

    # Verify fingerprint
    if fingerprint(extracted) != addon.digest:
        raise AddonError("Fingerprint mismatch")

    # Write to temporary folder beside target
    parent = target.parent
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent, prefix=f'.{addon.commit}.') as tmp:
        stage = Path(tmp)
        for rel, data in extracted.items():
            dest = stage / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        # Run check if provided
        if check is not None:
            try:
                check(stage)
            except Exception as e:
                raise AddonError(str(e)) from e
        # Write .ready
        (stage / '.ready').write_text('')
        # Atomic replace
        os.replace(stage, target)
    return target


BOOT = (
    "import sys, json, os\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "DATA = json.load(sys.stdin)\n"
)


def run_python(folder: Path, code: str, data: Dict[str, Any],
               timeout: int = 60, run: Callable = subprocess.run) -> Dict[str, Any]:
    """Run Python code in isolated environment, return stdout as JSON."""
    with tempfile.TemporaryDirectory() as cwd:
        try:
            proc = run(
                [sys.executable, '-I', '-S', '-c', BOOT + code, str(folder)],
                input=json.dumps(data).encode(),
                capture_output=True,
                timeout=timeout,
                cwd=cwd,
                env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'},
            )
        except subprocess.TimeoutExpired as e:
            raise AddonError("Timeout") from e
    if proc.returncode != 0:
        err = proc.stderr.decode().strip().splitlines()[-1] if proc.stderr else 'unknown error'
        raise AddonError(err[:200])
    try:
        return json.loads(proc.stdout.decode())
    except json.JSONDecodeError:
        raise AddonError("Invalid JSON output")


def card(text: str) -> Tuple[Dict[str, str], str]:
    """Parse 'key: value' lines between two '---' lines at top."""
    lines = text.splitlines()
    if len(lines) >= 3 and lines[0] == '---':
        meta = {}
        i = 1
        while i < len(lines) and lines[i] != '---':
            line = lines[i]
            if ':' in line:
                key, val = line.split(':', 1)
                key = key.strip()
                val = val.strip()
                # Remove outer quotes if present
                if (val.startswith("'") and val.endswith("'")) or (val.startswith('"') and val.endswith('"')):
                    val = val[1:-1]
                meta[key] = val
            i += 1
        body = '\n'.join(lines[i+1:]) if i < len(lines) else ''
        return meta, body
    return {}, text


def _modules() -> Dict[str, Any]:
    """Import office_os.agency.addon_* modules; return module by ADDON key, sorted."""
    from office_os import agency
    modules: Dict[str, Any] = {}
    for _, name, _ in pkgutil.iter_modules(agency.__path__):
        if not name.startswith('addon_'):
            continue
        try:
            module = importlib.import_module('office_os.agency.' + name)
        except Exception:
            continue
        addon = getattr(module, 'ADDON', None)
        if addon is not None:
            modules[addon.key] = module
    return {key: modules[key] for key in sorted(modules)}


def catalogue() -> Dict[str, Addon]:
    """Return each add-on's ADDON by key."""
    return {key: module.ADDON for key, module in _modules().items()}


def notices() -> List[Dict[str, str]]:
    """Return a list of dicts with name, repo, commit, licence, notice for each addon."""
    result = []
    for addon in catalogue().values():
        result.append({
            'name': addon.name,
            'repo': addon.repo,
            'commit': addon.commit,
            'licence': addon.licence,
            'notice': addon.notice,
        })
    return result


def tool(settings) -> Dict[str, Any]:
    """Return a tool description for the addons dashboard."""
    rows = []
    for addon in catalogue().values():
        state = 'On' if (folder(settings, addon) / '.ready').is_file() else 'Off'
        rows.append([addon.name, addon.line, addon.licence, state])
    return {
        'id': 'addons',
        'name': 'Add-ons',
        'line': 'Outside tools Office can switch on',
        'columns': ['Add-on', 'What it does', 'Licence', 'State'],
        'rows': rows,
    }


def main(argv: Optional[List[str]] = None, settings=None,
         get: Optional[Callable[[str], bytes]] = None) -> int:
    """Command line entry: list, notices, add KEY."""
    from office_os import config
    if argv is None:
        argv = sys.argv[1:]
    if settings is None:
        settings = config.load()
    command = argv[0] if argv else 'list'
    if command == 'list':
        for key, addon in catalogue().items():
            state = 'On' if (folder(settings, addon) / '.ready').is_file() else 'Off'
            print(f"{key}: {addon.line} ({state})")
        return 0
    if command == 'notices':
        for item in notices():
            print(item['name'])
            print(item['repo'])
            print(item['commit'])
            print(item['licence'])
            print(item['notice'])
        return 0
    if command == 'add' and len(argv) == 2:
        modules = _modules()
        if argv[1] not in modules:
            print(f"Unknown add-on: {argv[1]}")
            return 1
        module = modules[argv[1]]
        try:
            add(settings, module.ADDON, get=get, check=getattr(module, 'check', None))
        except (AddonError, OSError, tarfile.TarError) as e:
            print(str(e)[:200])
            return 1
        except Exception as e:
            print(str(e)[:200])
            return 1
        print(f"{module.ADDON.name} is on")
        return 0
    print("Usage: addons [list|notices|add KEY]")
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
