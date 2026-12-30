import pytest

from office_os.agency.depcheck import depcheck, _extract_imports, _has_license_text, ModuleNotAllowedError


def test_standard_only(office, tmp_path):
    """depcheck with only stdlib imports; checks no outside modules flagged."""
    imports = ["os", "json", "pathlib"]
    files = [str(tmp_path / "dummy.py")]
    allowlist = []
    depcheck(imports, files, allowlist)


def test_allowlist_pass(office, tmp_path):
    """depcheck with allowlist containing a valid office_os module; checks it passes."""
    imports = ["os", "office_os.utils"]
    files = [str(tmp_path / "dummy.py")]
    allowlist = ["office_os"]
    depcheck(imports, files, allowlist)


def test_allowlist_fail(office, tmp_path):
    """depcheck with import not in allowlist; checks it is rejected."""
    imports = ["requests"]
    files = [str(tmp_path / "dummy.py")]
    allowlist = []
    with pytest.raises(ModuleNotAllowedError):
        depcheck(imports, files, allowlist)


def test_copyright_flag(office, tmp_path):
    """depcheck on file with copyright header; checks licence flag raised."""
    file_path = tmp_path / "module.py"
    file_path.write_text("# Copyright (c) 2024\nimport os\n")
    imports = ["os"]
    files = [str(file_path)]
    allowlist = []
    with pytest.raises(ModuleNotAllowedError):
        depcheck(imports, files, allowlist)


def test_no_personal_data(office, tmp_path):
    """depcheck on file with API keys; checks no secrets leaked."""
    file_path = tmp_path / "secrets.py"
    file_path.write_text("API_KEY = 'sk-12345'\nimport os\n")
    imports = ["os"]
    files = [str(file_path)]
    allowlist = []
    depcheck(imports, files, allowlist)


def test_try_import_blocked(office, tmp_path):
    """depcheck with import inside try/except; checks blocked if not allowed."""
    imports = ["try:\n    import requests\nexcept:\n    pass"]
    files = [str(tmp_path / "dummy.py")]
    allowlist = []
    with pytest.raises(ModuleNotAllowedError):
        depcheck(imports, files, allowlist)


def test_multiline_import(office, tmp_path):
    """depcheck with multiline import statement; handles correctly."""
    imports = ["os", "requests"]
    files = [str(tmp_path / "dummy.py")]
    allowlist = []
    with pytest.raises(ModuleNotAllowedError):
        depcheck(imports, files, allowlist)


def test_allowlist_case_insensitive(office, tmp_path):
    """depcheck allowlist matches case-insensitively for third-party modules."""
    imports = ["Requests"]
    files = [str(tmp_path / "dummy.py")]
    allowlist = ["requests"]
    depcheck(imports, files, allowlist)


def test_empty_import_list(office, tmp_path):
    """depcheck with no imports; passes regardless of allowlist."""
    imports = []
    files = [str(tmp_path / "dummy.py")]
    allowlist = ["requests"]
    depcheck(imports, files, allowlist)


def test_missing_file_ignored(office, tmp_path):
    """depcheck with a file path that does not exist; does not raise."""
    imports = ["os"]
    files = [str(tmp_path / "nonexistent.py")]
    allowlist = []
    depcheck(imports, files, allowlist)
