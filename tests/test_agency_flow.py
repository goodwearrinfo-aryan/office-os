"""Tests for office_os/agency/flow.py."""

from __future__ import annotations

import pytest

from office_os.agency.flow import Flow, FlowValidationError, Step


def test_flow_creation_validates_and_builds(office, tmp_path):
    steps = [
        {"name": "first", "kind": "llm", "inputs": {}, "next": "second"},
        {"name": "second", "kind": "tool", "inputs": {"data": "{prev}"}, "next": ""},
    ]
    posted = []
    logged = []

    def mock_post(kind, title, inputs):
        posted.append((kind, title, inputs))
        return f"job_{title}"

    def mock_log(line):
        logged.append(line)

    flow = Flow(steps, mock_post, mock_log)
    assert isinstance(flow, Flow)
    assert len(flow._steps) == 2
    assert flow._steps[0].name == "first"
    assert flow._steps[1].name == "second"
    assert "first" in flow._step_by_name
    assert "second" in flow._step_by_name


def test_start_posts_first_step_and_returns_job_id(office, tmp_path):
    steps = [
        {"name": "first", "kind": "llm", "inputs": {"prompt": "hello"}, "next": "second"},
        {"name": "second", "kind": "llm", "inputs": {}, "next": ""},
    ]
    posted = []

    def mock_post(kind, title, inputs):
        posted.append((kind, title, inputs))
        return f"job_{title}"

    def mock_log(line):
        pass

    flow = Flow(steps, mock_post, mock_log)
    job_id = flow.start(first_inputs={"extra": "value"})
    assert job_id == "job_first"
    assert flow._job_to_step[job_id] == "first"
    assert flow._retry_counts[job_id] == 0
    assert len(posted) == 1
    kind, title, inputs = posted[0]
    assert kind == "llm"
    assert title == "first"
    assert inputs == {"prompt": "hello", "extra": "value"}


def test_advance_posts_next_step_with_prev_filled_and_logs(office, tmp_path):
    steps = [
        {"name": "first", "kind": "llm", "inputs": {}, "next": "second"},
        {"name": "second", "kind": "tool", "inputs": {"data": "{prev}"}, "next": ""},
    ]
    posted = []
    logged = []

    def mock_post(kind, title, inputs):
        posted.append((kind, title, inputs))
        return f"job_{title}"

    def mock_log(line):
        logged.append(line)

    flow = Flow(steps, mock_post, mock_log)
    job1 = flow.start()
    result = "result_text"
    job2 = flow.advance(job1, result)

    assert job2 == "job_second"
    assert flow._job_to_step[job2] == "second"
    assert len(posted) == 2
    kind, title, inputs = posted[1]
    assert kind == "tool"
    assert title == "second"
    assert inputs == {"data": "result_text"}
    assert logged == ["first finished; handed to second"]


def test_advance_at_end_returns_none(office, tmp_path):
    steps = [
        {"name": "only", "kind": "llm", "inputs": {}, "next": ""},
    ]
    posted = []

    def mock_post(kind, title, inputs):
        posted.append((kind, title, inputs))
        return f"job_{title}"

    def mock_log(line):
        pass

    flow = Flow(steps, mock_post, mock_log)
    job1 = flow.start()
    job2 = flow.advance(job1, "result")
    assert job2 is None


def test_advance_with_unknown_job_id_returns_none(office, tmp_path):
    steps = [
        {"name": "first", "kind": "llm", "inputs": {}, "next": "second"},
        {"name": "second", "kind": "llm", "inputs": {}, "next": ""},
    ]

    def mock_post(kind, title, inputs):
        return f"job_{title}"

    def mock_log(line):
        pass

    flow = Flow(steps, mock_post, mock_log)
    job1 = flow.start()
    job2 = flow.advance("unknown_job", "result")
    assert job2 is None


def test_retry_allows_two_retries_then_stops_and_logs(office, tmp_path):
    steps = [
        {"name": "first", "kind": "llm", "inputs": {}, "next": "second"},
        {"name": "second", "kind": "llm", "inputs": {}, "next": ""},
    ]
    posted = []
    logged = []

    def mock_post(kind, title, inputs):
        posted.append((kind, title, inputs))
        return f"job_{title}"

    def mock_log(line):
        logged.append(line)

    flow = Flow(steps, mock_post, mock_log)
    job1 = flow.start()

    # First retry
    job2 = flow.retry(job1)
    assert job2 == "job_first"
    assert flow._retry_counts[job2] == 1
    assert len(posted) == 2

    # Second retry
    job3 = flow.retry(job2)
    assert job3 == "job_first"
    assert flow._retry_counts[job3] == 2
    assert len(posted) == 3

    # Third retry should stop and log
    job4 = flow.retry(job3)
    assert job4 is None
    assert logged == ["first failed after 2 retries; flow stopped"]


def test_retry_on_unknown_job_id_returns_none(office, tmp_path):
    steps = [
        {"name": "first", "kind": "llm", "inputs": {}, "next": ""},
    ]

    def mock_post(kind, title, inputs):
        return f"job_{title}"

    def mock_log(line):
        pass

    flow = Flow(steps, mock_post, mock_log)
    job1 = flow.start()
    result = flow.retry("unknown_job")
    assert result is None


def test_duplicate_step_names_raises(office, tmp_path):
    steps = [
        {"name": "first", "kind": "llm", "inputs": {}, "next": "second"},
        {"name": "first", "kind": "llm", "inputs": {}, "next": ""},
    ]

    def mock_post(kind, title, inputs):
        pass

    def mock_log(line):
        pass

    with pytest.raises(FlowValidationError, match="duplicate step name"):
        Flow(steps, mock_post, mock_log)


def test_next_step_not_existing_raises(office, tmp_path):
    steps = [
        {"name": "first", "kind": "llm", "inputs": {}, "next": "missing"},
    ]

    def mock_post(kind, title, inputs):
        pass

    def mock_log(line):
        pass

    with pytest.raises(FlowValidationError, match="next step .* does not exist"):
        Flow(steps, mock_post, mock_log)


def test_self_loop_raises(office, tmp_path):
    steps = [
        {"name": "first", "kind": "llm", "inputs": {}, "next": "first"},
    ]

    def mock_post(kind, title, inputs):
        pass

    def mock_log(line):
        pass

    with pytest.raises(FlowValidationError, match="step cannot next to itself"):
        Flow(steps, mock_post, mock_log)


def test_cycle_of_two_steps_raises(office, tmp_path):
    steps = [
        {"name": "first", "kind": "llm", "inputs": {}, "next": "second"},
        {"name": "second", "kind": "llm", "inputs": {}, "next": "first"},
    ]

    def mock_post(kind, title, inputs):
        pass

    def mock_log(line):
        pass

    with pytest.raises(FlowValidationError, match="flow contains a loop"):
        Flow(steps, mock_post, mock_log)


def test_empty_steps_list_raises(office, tmp_path):
    steps = []

    def mock_post(kind, title, inputs):
        pass

    def mock_log(line):
        pass

    with pytest.raises(FlowValidationError, match="flow must have at least one step"):
        Flow(steps, mock_post, mock_log)


def test_missing_required_fields_raises(office, tmp_path):
    steps = [
        {"name": "first", "kind": "llm"},  # missing inputs and next
    ]

    def mock_post(kind, title, inputs):
        pass

    def mock_log(line):
        pass

    with pytest.raises(FlowValidationError, match="each step must have"):
        Flow(steps, mock_post, mock_log)


def test_inputs_must_be_dict(office, tmp_path):
    steps = [
        {"name": "first", "kind": "llm", "inputs": "not a dict", "next": ""},
    ]

    def mock_post(kind, title, inputs):
        pass

    def mock_log(line):
        pass

    with pytest.raises(FlowValidationError, match="inputs must be a dict"):
        Flow(steps, mock_post, mock_log)


def test_next_must_be_string(office, tmp_path):
    steps = [
        {"name": "first", "kind": "llm", "inputs": {}, "next": 123},
    ]

    def mock_post(kind, title, inputs):
        pass

    def mock_log(line):
        pass

    with pytest.raises(FlowValidationError, match="next must be a string"):
        Flow(steps, mock_post, mock_log)
