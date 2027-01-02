import pytest
from office_os.agency.teach_mode import (
    TeachModeError,
    RISKY_TOOLS,
    _get_store,
    _load_steps,
    record,
    pipeline,
)


def test_record_stores_steps(office, tmp_path):
    store = _get_store(office)
    record([("tool", {"a": 1}, "note")], store=store)
    steps = _load_steps(store)
    assert len(steps) == 1
    step = steps[0]
    assert step["tool"] == "tool"
    assert step["args"] == {"a": 1}
    assert step["note"] == "note"


def test_pipeline_creates_spec(office):
    steps = [("send", {"data": "x"}, "demo")]
    spec = pipeline(steps, "demo")
    assert spec["name"] == "demo"
    assert len(spec["steps"]) == 1
    step = spec["steps"][0]
    assert step["id"] == "step_1"
    assert step["type"] == "tool"
    assert step["tool"] == "send"
    assert step["args"] == {"data": "x"}
    assert step["note"] == "demo"
    assert step["needs_approval"] == ("send" in RISKY_TOOLS)


def test_risky_steps_marked(office):
    steps = [("pay", 100, "payment"), ("send", {"msg": "hi"}, "send")]
    spec = pipeline(steps, "demo")
    for step in spec["steps"]:
        if step["tool"] in RISKY_TOOLS:
            assert step["needs_approval"] is True
        else:
            assert step["needs_approval"] is False


def test_demo_three_steps(office):
    steps = [
        ("send", {"data": "a"}, "first"),
        ("pay", 50, "second"),
        ("merge", "branch", "third"),
    ]
    spec = pipeline(steps, "demo")
    assert len(spec["steps"]) == 3
    step_ids = {s["id"] for s in spec["steps"]}
    assert step_ids == {"step_1", "step_2", "step_3"}
    for s in spec["steps"]:
        assert "needs_approval" in s
    assert spec["steps"][1]["needs_approval"] is True  # pay is risky
    assert spec["steps"][2]["needs_approval"] is True  # merge is risky


def test_empty_steps_in_record(office):
    store = _get_store(office)
    record([], store=store)
    steps = _load_steps(store)
    assert steps == []


def test_empty_steps_in_pipeline(office):
    spec = pipeline([], "empty")
    assert spec["name"] == "empty"
    assert spec["steps"] == []


def test_steps_without_note(office):
    steps = [("send", {"data": "x"}, None)]
    spec = pipeline(steps, "demo")
    step = spec["steps"][0]
    assert step["note"] == ""


def test_steps_with_non_string_note(office):
    steps = [("send", {"data": "x"}, 123)]
    spec = pipeline(steps, "demo")
    step = spec["steps"][0]
    assert step["note"] == "123"


def test_record_invalid_tuple(office):
    store = _get_store(office)
    with pytest.raises(TeachModeError):
        record([("tool", {"a": 1})], store=store)  # missing note


def test_record_invalid_step_count(office):
    store = _get_store(office)
    with pytest.raises(TeachModeError):
        record([("tool", {"a": 1}, "note", "extra")], store=store)  # 4 items


def test_pipeline_invalid_name(office):
    with pytest.raises(TeachModeError):
        pipeline([], "")


def test_pipeline_invalid_step_tuple(office):
    with pytest.raises(TeachModeError):
        pipeline([("tool", {"a": 1})], "demo")  # missing note


def test_pipeline_invalid_step_type(office):
    # The pipeline function only creates tool steps; it doesn't validate tool names.
    # This test ensures that a step with an unknown tool name is still created as a tool step.
    steps = [("unknown", {}, "note")]
    spec = pipeline(steps, "demo")
    assert spec["steps"][0]["tool"] == "unknown"
    assert spec["steps"][0]["needs_approval"] is False  # not in RISKY_TOOLS
