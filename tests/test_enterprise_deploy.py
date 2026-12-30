"""Backups, and the deployment files that ship with the product."""
import io
import json
import os
import re
import subprocess
import tarfile
from pathlib import Path

import pytest

from office_os import audit, auth, backup, identity

ROOT = Path(__file__).resolve().parents[1]


def test_backup_and_restore_round_trip(office, tmp_path):
    auth.add_token(office, "ci", "read")
    identity.set_role(office, "user", "a@corp.com", "admin")
    audit.record(office, "ci", "http", "t", {}, True)
    result = backup.backup(office, tmp_path / "bk", now=0)
    archive = Path(result["path"])
    assert archive.name == "office-os-state-19700101T000000Z.tar.gz"
    assert oct(archive.stat().st_mode & 0o777) == "0o600"
    assert result["files"] == ["audit.jsonl", "roles.json", "tokens.json"]
    # lose everything, then restore
    for f in ("tokens.json", "roles.json", "audit.jsonl"):
        (office.state / f).write_text("{}")
    out = backup.restore(office, archive)
    assert out["restored"] == ["audit.jsonl", "roles.json", "tokens.json"]
    assert identity.role_for(office, "a@corp.com", []) == "admin"
    assert audit.verify(office)["ok"]
    assert (office.state / "roles.json.before-restore").read_text() == "{}"


def _tar(entries, manifest=True):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in entries.items():
            info = tarfile.TarInfo(name); info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        if manifest:
            import hashlib
            m = json.dumps({"files": {n: hashlib.sha256(d).hexdigest()
                                      for n, d in entries.items()}}).encode()
            info = tarfile.TarInfo(backup.MANIFEST); info.size = len(m)
            tar.addfile(info, io.BytesIO(m))
    return buf.getvalue()


def test_restore_refuses_bad_archives(office, tmp_path):
    bad = tmp_path / "bad.tar.gz"
    bad.write_bytes(_tar({"../escape": b"x"}))
    with pytest.raises(backup.BackupError):
        backup.restore(office, bad)
    bad.write_bytes(_tar({"roles.json": b"{}"}, manifest=False))
    with pytest.raises(backup.BackupError):
        backup.restore(office, bad)
    assert not (tmp_path / "escape").exists()


def test_no_personal_paths_in_the_repo():
    out = subprocess.run(["git", "grep", "-n", "/Users/", "--", ".", ":!tests/*"],
                         cwd=ROOT, capture_output=True, text=True)
    assert out.stdout == "", out.stdout


def test_package_and_image_leave_owner_helpers_out():
    line = [ln for ln in (ROOT / "pyproject.toml").read_text().splitlines() if ln.startswith("packages =")][0]
    assert '"office_os"' in line and "services" not in line
    ignore = (ROOT / ".dockerignore").read_text().split()
    assert ignore[ignore.index("*")] == "*" and "!office_os/" in ignore and "!services/" not in ignore


def test_dockerfile_runs_as_non_root_with_healthcheck():
    text = (ROOT / "Dockerfile").read_text()
    assert re.search(r"^USER office$", text, re.M)
    assert "HEALTHCHECK" in text and "/healthz" in text


def test_systemd_unit_is_hardened():
    text = (ROOT / "deploy" / "systemd" / "office-os.service").read_text()
    for line in ("NoNewPrivileges=yes", "ProtectSystem=strict", "UMask=0077",
                 "CapabilityBoundingSet=", "User=office-os"):
        assert line in text


def test_compose_trusts_only_the_proxy():
    text = (ROOT / "deploy" / "docker" / "compose.yaml").read_text()
    proxy_ip = re.search(r"oauth2-proxy:.*?ipv4_address: ([\d.]+)", text, re.S).group(1)
    assert f"OFFICE_OS_SSO_TRUSTED_PROXIES: {proxy_ip}/32" in text
    alpha = (ROOT / "deploy" / "docker" / "oauth2-proxy.yaml").read_text()
    assert "name: X-Office-OS-Proxy-Secret" in alpha and "fromFile: /run/secrets/sso_secret" in alpha
    assert "uri: http://172.30.0.20:4747/" in alpha
    # only the proxy publishes a port
    assert text.count("ports:") == 1
