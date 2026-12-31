"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import pytest

from office_os import tenants

app_walls = pytest.importorskip("office_os.app_walls")


@pytest.fixture
def two(office, tmp_path):
    for t in ("acme", "globex"):
        (tmp_path / t).mkdir()
        tenants.add(office, t, str(tmp_path / t))
    return tenants.settings_for(office, "acme"), tenants.settings_for(office, "globex")


def test_each_office_has_its_own_folder(two):
    a, b = (app_walls.folder(s) for s in two)
    assert a != b and a.name == "app" and a.is_dir() and (a.stat().st_mode & 0o077) == 0
    assert two[0].state in a.parents or two[0].state == a.parent


def test_a_file_name_cannot_climb_out(two):
    for bad in ("../x.json", "/etc/passwd", "a/b.json", "", ".", "..", "x\\y", "a\0b", "x" * 200):
        with pytest.raises(ValueError):
            app_walls.file(two[0], bad)
    assert app_walls.file(two[0], "sessions.json") == app_walls.folder(two[0]) / "sessions.json"


def test_same_office(two):
    a, b = two
    assert app_walls.same_office(a, "acme") and not app_walls.same_office(a, "globex")
    assert not app_walls.same_office(b, "acme") and not app_walls.same_office(a, None) and not app_walls.same_office(a, "")
    assert not app_walls.same_office(a, "ACME ")


def test_audit_of_what_is_shared(two):
    a, b = two
    assert app_walls.shared_paths(a, b) == []
    assert app_walls.shared_paths(a, a) != []
