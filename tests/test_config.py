from pathlib import Path

import pytest

from office_os import config


def test_defaults_follow_home(tmp_path):
    s = config.load({"HOME": str(tmp_path)})
    assert s.brain_db == tmp_path / "office" / "brain" / "brain.db"
    assert s.brain_inbox == tmp_path / "office" / "brain" / "inbox"
    assert s.mini_inbox == tmp_path / "ai-office" / "data" / "office-inbox"
    assert (s.host, s.port, s.token) == ("127.0.0.1", 4747, None)


def test_brain_config_yaml_paths_are_used(tmp_path):
    brain = tmp_path / "office" / "brain"
    brain.mkdir(parents=True)
    (brain / "config.yaml").write_text(
        'model:\n  db: "/nope"\npaths:\n  db: "/srv/brain.db"\n'
        "  inbox: '/srv/inbox'  # comment\n  reports: /srv/reports\nagents:\n  x: 1\n")
    s = config.load({"HOME": str(tmp_path)})
    assert s.brain_db == Path("/srv/brain.db")
    assert s.brain_inbox == Path("/srv/inbox")
    assert s.reports == Path("/srv/reports")


def test_env_beats_yaml(tmp_path):
    brain = tmp_path / "office" / "brain"
    brain.mkdir(parents=True)
    (brain / "config.yaml").write_text('paths:\n  db: "/srv/brain.db"\n')
    s = config.load({"HOME": str(tmp_path), "OFFICE_BRAIN_DB": "/x/b.db",
                     "OFFICE_OS_PORT": "4748", "OFFICE_OS_TOKEN": "t"})
    assert s.brain_db == Path("/x/b.db")
    assert s.port == 4748 and s.token == "t"


def test_bad_port(tmp_path):
    with pytest.raises(ValueError):
        config.load({"HOME": str(tmp_path), "OFFICE_OS_PORT": "abc"})
