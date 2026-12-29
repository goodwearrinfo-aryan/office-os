"""Tests for the Office demo workspace builder.

All data is invented; no network, no sleeps, no keys. Clocks are injected.
"""

import json
import os

from office_os.agency import demo_workspace


def _fixed_clock():
    """Return a fixed invented timestamp string."""
    return "2024-01-01 10:00:00"


def _load(path):
    """Read a JSON file from disk."""
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def test_every_offering_has_a_report(tmp_path):
    """Each offering gets one sample report file."""
    written = demo_workspace.build(str(tmp_path), clock=_fixed_clock)
    for offering in demo_workspace.OFFERINGS:
        rel = os.path.join("reports", offering + ".json")
        assert rel in written
        payload = _load(tmp_path / rel)
        assert payload["offering"] == offering
        assert payload["tag"] == demo_workspace.SAMPLE_TAG


def test_reports_are_marked_sample(tmp_path):
    """Every written file carries the sample tag or sample text."""
    written = demo_workspace.build(str(tmp_path), clock=_fixed_clock)
    for rel in written:
        path = tmp_path / rel
        if rel.endswith(".json"):
            payload = _load(path)
            assert payload["tag"] == demo_workspace.SAMPLE_TAG
        else:
            text = path.read_text(encoding="utf-8")
            assert "sample" in text.lower()


def test_no_real_names_appear(tmp_path):
    """Business, jobs and reports contain only invented sample names."""
    demo_workspace.build(str(tmp_path), clock=_fixed_clock)
    business = _load(tmp_path / "business.json")
    assert "Sample" in business["business"]["name"]
    jobs = _load(tmp_path / "jobs.json")["jobs"]
    assert len(jobs) == len(demo_workspace.OFFERINGS)
    for job in jobs:
        assert job["status"] == demo_workspace.SAMPLE_TAG
        assert "SAMPLE" in job["id"]
    for offering in demo_workspace.OFFERINGS:
        report = _load(tmp_path / "reports" / (offering + ".json"))
        assert report["report"] == demo_workspace._REPORTS[offering]


def test_readme_lists_all_offerings(tmp_path):
    """README mentions Office and every offering."""
    demo_workspace.build(str(tmp_path), clock=_fixed_clock)
    text = (tmp_path / "README.txt").read_text(encoding="utf-8")
    assert "Office" in text
    for offering in demo_workspace.OFFERINGS:
        assert offering in text


def test_injected_clock_is_used(tmp_path):
    """The injected clock supplies the generated timestamp."""
    def clock():
        return "2000-06-15 08:30:00"

    demo_workspace.build(str(tmp_path), clock=clock)
    payload = _load(tmp_path / "reports" / "gst_check.json")
    assert payload["generated"] == "2000-06-15 08:30:00"


def test_tagged_and_report_payload_helpers():
    """Helpers tag payloads and honour the injected clock."""
    payload = demo_workspace._tagged({"a": 1}, _fixed_clock)
    assert payload["tag"] == demo_workspace.SAMPLE_TAG
    assert payload["generated"] == _fixed_clock()
    report = demo_workspace._report_payload("gst_check", _fixed_clock)
    assert report["offering"] == "gst_check"
    assert report["generated"] == _fixed_clock()


def test_default_clock_and_readme():
    """Default clock returns a fixed string; readme honours the clock."""
    assert demo_workspace._default_clock() == "2024-01-01 10:00:00"
    text = demo_workspace._readme(_fixed_clock)
    assert demo_workspace._OFFICE_NOTE in text


def test_write_helpers(tmp_path):
    """Write helpers create files and parent folders."""
    json_path = str(tmp_path / "nested" / "data.json")
    demo_workspace._write_json(json_path, {"x": 1})
    assert _load(json_path) == {"x": 1}
    text_path = str(tmp_path / "nested" / "note.txt")
    demo_workspace._write_text(text_path, "hello")
    assert (tmp_path / "nested" / "note.txt").read_text(encoding="utf-8") == "hello"
