"""Basic Office: the moving picture for the front page, made from the sample office. Fixed; skipped until it's written."""
import copy
import re
import xml.etree.ElementTree as ET

import pytest

picture = pytest.importorskip("office_os.basic.picture")
SVG = "{http://www.w3.org/2000/svg}"


def A(i, state, line):
    return {"id": i, "name": i.title(), "state": state, "task": "Read & sort <mail>", "since": 0, "lines": [line], "question": "Send?" if state == "waiting" else ""}


def boards(n=24):
    states = ("working", "waiting", "idle", "failed")
    return [{"title": "Sample office", "sample": True, "at": float(t), "log": [],
             "handovers": [{"from": "ada", "to": "ben", "task": "Prices"}] if 6 <= t < 9 else [],
             "groups": [{"name": "Research", "agents": [A("ada", states[t // 6 % 4], f"Page {t // 3}"), A("cy", "working", "Reading")]},
                        {"name": "Checks", "agents": [A("ben", states[(t // 6 + 1) % 4], "Checking"), A("di", "idle", "")]}]} for t in range(n)]


def test_a_safe_small_picture():
    text = picture.svg(boards())
    root = ET.fromstring(text)
    assert root.tag == SVG + "svg" and root.get("viewBox") and root.get("role") == "img"
    assert root.find(SVG + "title").text and root.find(SVG + "desc").text
    tags = {e.tag.replace(SVG, "") for e in root.iter()}
    assert not tags & {"script", "foreignObject", "image", "use", "a", "iframe"}
    assert not re.search(r"https?://(?!www\.w3\.org/2000/svg)|@import|url\((?!#)|\son\w+=", text)
    assert len(text) < 200_000 and text == picture.svg(boards())


def test_it_shows_the_office_and_it_moves():
    text = picture.svg(boards())
    root = ET.fromstring(text)
    words = " ".join("".join(e.itertext()) for e in root.iter(SVG + "text"))
    for w in ("Sample office", "Research", "Checks", "Ada", "Ben", "Read & sort <mail>", "Page 0", "Page 7", "Needs you", "Working", "Failed", "Free"):
        assert w in words, w
    assert len([e for e in root.iter(SVG + "rect") if (e.get("class") or "").startswith("win")]) == 4, "a building with a window per agent"
    moving = [e for e in root.iter() if e.tag.startswith(SVG + "animate")]
    assert len(moving) >= 4 and all(e.get("repeatCount") == "indefinite" and e.get("dur") == "24s" for e in moving)
    for e in moving:
        times = e.get("keyTimes")
        if times:
            k = [float(x) for x in times.split(";")]
            assert k == sorted(k) and k[0] == 0 and k[-1] <= 1 and len(k) == len((e.get("values") or e.get("keyPoints")).split(";"))
    assert any(e.tag == SVG + "animateMotion" for e in moving)


def test_nothing_changing_still_draws():
    one = copy.deepcopy(boards(1))
    one[0]["handovers"] = []
    ET.fromstring(picture.svg(one * 5))
    with pytest.raises(ValueError):
        picture.svg([])
