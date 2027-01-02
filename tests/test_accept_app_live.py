"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import pytest

app_live = pytest.importorskip("office_os.app_live")


def test_same_data_has_the_same_tag():
    a = app_live.tag({"at_work": 1, "workers": [{"name": "a", "seconds": 5}]})
    b = app_live.tag({"workers": [{"seconds": 9, "name": "a"}], "at_work": 1})
    assert a == b                                    # order and the running clock don't count as news
    assert a.startswith('"') and a.endswith('"') and len(a) == 18
    assert a != app_live.tag({"at_work": 2, "workers": []})


def test_an_unchanged_page_sends_nothing():
    data = {"at_work": 1}
    status, body, headers = app_live.reply(data, None)
    assert status == 200 and body == data and headers["ETag"] == app_live.tag(data)
    assert headers["Cache-Control"] == "no-store"
    status, body, headers = app_live.reply(data, headers["ETag"])
    assert status == 304 and body is None and "ETag" in headers


def test_how_often_a_phone_asks():
    assert app_live.wait_seconds(visible=True, busy=True, errors=0) == 4
    assert app_live.wait_seconds(visible=True, busy=False, errors=0) == 15
    assert app_live.wait_seconds(visible=False, busy=True, errors=0) == 60
    waits = [app_live.wait_seconds(visible=True, busy=True, errors=n) for n in range(0, 9)]
    assert waits[:4] == [4, 8, 16, 32] and max(waits) == 120 and waits == sorted(waits)


def test_what_changed_in_words():
    old = {"jobs": {"working": [{"id": 1, "title": "GST check"}], "failed": [], "finished": []}}
    new = {"jobs": {"working": [{"id": 3, "title": "Report"}], "failed": [{"id": 2, "title": "Photo"}],
                    "finished": [{"id": 1, "title": "GST check"}]}}
    assert app_live.news(old, new) == ["Finished: GST check", "Failed: Photo", "Started: Report"]
    assert app_live.news(new, new) == [] and app_live.news({}, {}) == []
