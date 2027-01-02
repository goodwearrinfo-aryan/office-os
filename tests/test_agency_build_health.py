import pytest

from office_os.agency.build_health import BuildHealthReport


def test_pass_rate_with_all_pass(office, tmp_path) -> None:
    data = {
        "job1": [{"status": "pass"}, {"status": "pass"}, {"status": "pass"}],
    }
    report = BuildHealthReport(data)
    result = report.compute_pass_rate()
    assert result == 1.0


def test_pass_rate_with_all_fail(office, tmp_path) -> None:
    data = {
        "job1": [{"status": "fail"}, {"status": "fail"}, {"status": "fail"}],
    }
    report = BuildHealthReport(data)
    result = report.compute_pass_rate()
    assert result == 0.0


def test_pass_rate_mixed(office, tmp_path) -> None:
    data = {
        "job1": [{"status": "pass"}, {"status": "fail"}],
    }
    report = BuildHealthReport(data)
    result = report.compute_pass_rate()
    assert result == 0.5


def test_flaky_jobs_below_threshold(office, tmp_path) -> None:
    data = {
        "job1": [{"status": "pass"}, {"status": "pass"}],
    }
    report = BuildHealthReport(data)
    result = report.compute_flaky_jobs(0.9)
    assert result == []


def test_flaky_jobs_above_threshold(office, tmp_path) -> None:
    data = {
        "job1": [{"status": "fail"}, {"status": "fail"}, {"status": "pass"}],
    }
    report = BuildHealthReport(data)
    result = report.compute_flaky_jobs(0.1)
    assert result == ["job1"]


def test_trend_arrow_improving(office, tmp_path) -> None:
    result = BuildHealthReport.compute_trend_arrow(0.5, 0.8)
    assert result == "up"


def test_trend_arrow_declining(office, tmp_path) -> None:
    result = BuildHealthReport.compute_trend_arrow(0.8, 0.5)
    assert result == "down"


def test_trend_arrow_stable(office, tmp_path) -> None:
    result = BuildHealthReport.compute_trend_arrow(0.5, 0.5)
    assert result == "stable"


def test_generate_report_structure(office, tmp_path) -> None:
    data = {
        "job1": [{"status": "pass"}, {"status": "fail"}],
        "job2": [{"status": "pass"}],
    }
    report = BuildHealthReport(data)
    result = report.generate_report()
    assert isinstance(result, dict)
    assert set(result.keys()) == {"pass_rate", "flaky_jobs", "trend_arrow", "total_jobs"}
    assert result["pass_rate"] == 2 / 3
    assert result["flaky_jobs"] == ["job1"]
    assert result["trend_arrow"] == "stable"
    assert result["total_jobs"] == 2
