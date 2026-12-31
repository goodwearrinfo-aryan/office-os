import os
import plistlib
import socket
import sys
from pathlib import Path

from office_os import config, doctor, service
from tests.conftest import make_brain_db


def levels(report):
    return {c["name"]: c["level"] for c in report["checks"]}


def test_doctor_happy(office):
    office.mini_inbox.mkdir(parents=True)
    office.brain_inbox.mkdir(parents=True)
    r = doctor.run(office, check_port=False)
    lv = levels(r)
    assert r["ok"] and lv["brain_db"] == "ok" and lv["duet"] == "ok"
    assert lv["brain_inbox"] == lv["mini_inbox"] == "ok" and lv["token"] == "ok"
    assert not list(office.mini_inbox.iterdir())  # probe cleaned up


def test_doctor_failures(tmp_path):
    s = config.load({"HOME": str(tmp_path), "OFFICE_OS_TOKEN": "short", "OFFICE_OS_HOST": "0.0.0.0"})
    lv = levels(doctor.run(s, check_port=False))
    assert lv["brain_db"] == "fail" and lv["token"] == "fail" and lv["host"] == "warn"
    assert lv["mini_inbox"] == "ok"  # no mini worker here at all: it's optional


def test_doctor_brain_without_duet(tmp_path):
    (tmp_path / "office" / "brain").mkdir(parents=True)
    make_brain_db(tmp_path / "office" / "brain" / "brain.db", duet=False)
    lv = levels(doctor.run(config.load({"HOME": str(tmp_path)}), check_port=False))
    assert lv["brain_db"] == "ok" and lv["duet"] == "warn"


def test_doctor_port_in_use(office):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        import dataclasses
        r = doctor.run(dataclasses.replace(office, port=port))
    assert levels(r)["port"] == "warn"


def test_token_file(tmp_path):
    f = tmp_path / "tok"
    f.write_text("z" * 40 + "\n")
    s = config.load({"HOME": str(tmp_path), "OFFICE_OS_TOKEN_FILE": str(f)})
    assert s.token == "z" * 40
    import pytest
    with pytest.raises(ValueError):
        config.load({"HOME": str(tmp_path), "OFFICE_OS_TOKEN_FILE": str(tmp_path / "missing")})


def test_plist(tmp_path):
    xml = service.render(4748, "/usr/bin/python3", repo=Path("/r & d"), home=tmp_path,
                         token_file="~/.config/office-os/token")
    p = plistlib.loads(xml.encode())
    assert p["Label"] == "com.aryan.office-os"
    assert p["ProgramArguments"] == ["/usr/bin/python3", "-m", "office_os", "serve"]
    env = p["EnvironmentVariables"]
    assert env["OFFICE_OS_PORT"] == "4748" and env["OFFICE_OS_HOST"] == "127.0.0.1"
    assert env["PYTHONPATH"] == "/r & d"
    assert "OFFICE_OS_TOKEN" not in env and env["OFFICE_OS_TOKEN_FILE"].endswith("token")


def test_install_scripts_are_posix_sh():
    root = Path(__file__).resolve().parents[1] / "deploy"
    for name in ("install.sh", "uninstall.sh"):
        text = (root / name).read_text()
        assert text.startswith("#!/bin/sh") and "set -eu" in text
        assert os.access(root / name, os.X_OK)
        assert "rm -rf" not in text
