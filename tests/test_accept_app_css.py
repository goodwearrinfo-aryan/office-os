"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import re
from pathlib import Path

import pytest

CSS = Path(__file__).resolve().parents[1] / "office_os" / "webapp" / "layout.css"
if not CSS.exists():
    pytest.skip("office_os/webapp/layout.css isn't written yet", allow_module_level=True)
text = re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)


def rule(selector, src=text):
    """Every declaration block of `selector`, joined."""
    return ";".join(m.group(2) for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", src)
                    if selector in [s.strip() for s in m.group(1).split(",")])


def test_it_parses_and_loads_nothing():
    assert text.count("{") == text.count("}") and "@import" not in text and "url(" not in text


def test_phone_first_then_laptop():
    phone, laptop = text.split("@media (min-width: 820px)", 1)
    assert "position: fixed" in rule("#nav", phone) or "grid-area" in rule("#nav", phone)
    assert "grid-template-columns: 244px minmax(0, 1fr)" in laptop
    assert "safe-area-inset-bottom" in phone and "100dvh" in phone


def test_touch_targets_and_type():
    assert "min-height: 44px" in rule("button") and "min-height: 44px" in rule("#nav a")
    assert "font-size: 16px" in rule("input")      # smaller text makes an iPhone zoom in
    sizes = [int(n) for n in re.findall(r"font-size:\s*(\d+)px", text)]
    assert sizes and min(sizes) >= 13


def test_colours_live_in_one_place():
    outside = re.sub(r":root[^{]*\{[^}]*\}", "", text)
    values = " ".join(re.findall(r"\{([^{}]*)\}", outside))
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", values)
    for name in ("--bg", "--ink", "--mute", "--line", "--brand", "--on-brand", "--lit", "--bad"):
        assert name + ":" in text and f"var({name})" in outside
    assert "prefers-color-scheme: dark" in text


def test_nothing_overflows_a_small_phone():
    assert "min-width: 0" in rule("*") and "box-sizing: border-box" in rule("*")
    assert "overflow-wrap: anywhere" in text
    wide = [int(n) for n in re.findall(r"(?<![-\w])width:\s*(\d+)px", text)]
    assert not [n for n in wide if n > 340]


def test_kind_to_eyes():
    assert ":focus-visible" in text and "prefers-reduced-motion: reduce" in text
