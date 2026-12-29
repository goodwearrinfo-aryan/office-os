"""Tests for office_os.agency.scope_writer.

Everything runs offline: the model is a fake callable, no keys, no network,
no sleeping. All data here is made up.
"""

import pytest

from office_os.agency.scope_writer import (
    PRICE_PLACEHOLDER,
    SECTION_CLIENT_PROVIDES,
    SECTION_IN_SCOPE,
    SECTION_ORDER,
    SECTION_OUT_OF_SCOPE,
    SECTION_STEPS,
    _BULLETS,
    _EMPTY_LINE,
    ScopeNote,
    ScopeRequest,
    ScopeWriter,
    _add,
    _bullet,
    _check_request,
    _heading,
    build_note,
)


def make_request(**over):
    """A made-up scope request, with any field overridden."""
    data = {
        "business": "Test Bazaar",
        "client": "Test Client",
        "job": "Test Job",
        "notes": "",
    }
    data.update(over)
    return ScopeRequest(**data)


def fake_model(answer, seen=None):
    """A model callable that returns a fixed answer and records the prompt."""

    def call(prompt):
        if seen is not None:
            seen.append(prompt)
        return answer

    return call


ANSWER = "\n".join(
    [
        "In scope:",
        "- One made-up item",
        "- Two made-up items",
        "Out of scope:",
        "- Anything else made-up",
        "Steps:",
        "- First made-up step",
        "Client provides:",
        "- A made-up file",
    ]
)


def test_price_placeholder_is_a_string():
    """The price stays a plain placeholder string."""
    assert PRICE_PLACEHOLDER == "[PRICE]"


def test_section_order_is_fixed():
    """The four sections appear in the order the owner reads them."""
    assert SECTION_ORDER == (
        SECTION_IN_SCOPE,
        SECTION_OUT_OF_SCOPE,
        SECTION_STEPS,
        SECTION_CLIENT_PROVIDES,
    )


def test_section_names_are_plain():
    """Section names are short human words."""
    assert SECTION_IN_SCOPE == "In scope"
    assert SECTION_OUT_OF_SCOPE == "Out of scope"
    assert SECTION_STEPS == "Steps"
    assert SECTION_CLIENT_PROVIDES == "Client provides"


def test_bullet_marks_are_known():
    """The reader knows which marks start a line."""
    assert "-" in _BULLETS
    assert "*" in _BULLETS


def test_empty_line_marker():
    """An empty section is shown with a short marker."""
    assert _EMPTY_LINE.startswith("-")


def test_request_prompt_has_the_facts():
    """The prompt carries business, client and job."""
    prompt = make_request().as_prompt()
    assert "Test Bazaar" in prompt
    assert "Test Client" in prompt
    assert "Test Job" in prompt


def test_request_prompt_has_headings():
    """The prompt asks for every section heading."""
    prompt = make_request().as_prompt()
    for name in SECTION_ORDER:
        assert name in prompt


def test_request_prompt_has_notes_when_given():
    """Notes are added only when the owner wrote some."""
    assert "Made-up note" in make_request(notes="Made-up note").as_prompt()
    assert "Notes:" not in make_request(notes="   ").as_prompt()


def test_request_prompt_asks_no_price():
    """The prompt tells the model not to write a price."""
    assert "price" in make_request().as_prompt().lower()


def test_note_starts_empty():
    """A new note has no items and the placeholder price."""
    note = ScopeNote()
    assert note.is_empty()
    assert note.price == PRICE_PLACEHOLDER


def test_note_not_empty_with_one_item():
    """One item anywhere makes the note not empty."""
    note = ScopeNote(steps=["One made-up step"])
    assert not note.is_empty()


def test_note_text_lists_sections_in_order():
    """The text shows each heading, in the fixed order."""
    text = build_note(ANSWER).as_text()
    positions = [text.index(name) for name in SECTION_ORDER]
    assert positions == sorted(positions)


def test_note_text_shows_items():
    """Items are written as '- ' lines."""
    text = build_note(ANSWER).as_text()
    assert "- One made-up item" in text
    assert "- A made-up file" in text


def test_note_text_marks_empty_section():
    """A section with no items shows the empty marker."""
    text = ScopeNote(in_scope=["One made-up item"]).as_text()
    assert text.count(_EMPTY_LINE) == 3


def test_note_text_shows_placeholder_price():
    """The owner sees the price placeholder, never a number."""
    text = build_note(ANSWER).as_text()
    assert "Price: " + PRICE_PLACEHOLDER in text


def test_build_note_reads_all_sections():
    """Each heading fills its own list."""
    note = build_note(ANSWER)
    assert note.in_scope == ["One made-up item", "Two made-up items"]
    assert note.out_of_scope == ["Anything else made-up"]
    assert note.steps == ["First made-up step"]
    assert note.client_provides == ["A made-up file"]


def test_build_note_keeps_placeholder_price():
    """Building a note never sets a price."""
    assert build_note(ANSWER).price == PRICE_PLACEHOLDER


def test_build_note_handles_none():
    """No answer gives an empty note."""
    note = build_note(None)
    assert note.is_empty()
    assert note.price == PRICE_PLACEHOLDER


def test_build_note_handles_empty_text():
    """An empty answer gives an empty note."""
    assert build_note("").is_empty()


def test_build_note_ignores_unknown_lines():
    """Plain talk is dropped; bullets count only after a heading."""
    note = build_note("Random talk\n- Kept item\nMore talk\n")
    assert note.is_empty()


def test_build_note_ignores_bullets_before_heading():
    """Bullets before any heading are dropped."""
    note = build_note("- Early item\nIn scope:\n- Kept item\n")
    assert note.in_scope == ["Kept item"]


def test_build_note_reads_hash_headings():
    """Headings written with a hash still work."""
    note = build_note("# Steps:\n- One made-up step\n")
    assert note.steps == ["One made-up step"]


def test_build_note_reads_star_and_dot_bullets():
    """Other bullet marks are read too."""
    note = build_note("Steps:\n* One made-up step\n\u2022 Two made-up steps\n")
    assert note.steps == ["One made-up step", "Two made-up steps"]


def test_build_note_moves_on_at_next_heading():
    """Items go to the section their heading opens."""
    note = build_note("Steps:\n- One made-up step\nIn scope:\n- One made-up item\n")
    assert note.steps == ["One made-up step"]
    assert note.in_scope == ["One made-up item"]


def test_build_note_drops_empty_bullets():
    """A bullet with no text is dropped."""
    note = build_note("Steps:\n-\n- One made-up step\n")
    assert note.steps == ["One made-up step"]


def test_check_request_accepts_full_request():
    """A request with the three facts passes."""
    _check_request(make_request())


@pytest.mark.parametrize("field", ["business", "client", "job"])
def test_check_request_needs_each_field(field):
    """Each of the three facts is required."""
    with pytest.raises(ValueError):
        _check_request(make_request(**{field: "  "}))


def test_heading_reads_known_name():
    """A known heading is returned in its normal form."""
    assert _heading("In scope:") == SECTION_IN_SCOPE
    assert _heading("  steps ") == SECTION_STEPS


def test_heading_rejects_other_lines():
    """Unknown lines start no section."""
    assert _heading("Price:") is None
    assert _heading("") is None
    assert _heading("- item") is None


def test_bullet_reads_item():
    """A bullet line gives its text."""
    assert _bullet("- One made-up item") == "One made-up item"


def test_bullet_rejects_plain_line():
    """A line without a bullet mark is not an item."""
    assert _bullet("One made-up item") is None
    assert _bullet("") is None
    assert _bullet("-") is None


def test_add_puts_item_in_section():
    """Each section name writes to its own list."""
    note = ScopeNote()
    _add(note, SECTION_IN_SCOPE, "One made-up item")
    _add(note, SECTION_OUT_OF_SCOPE, "Anything else made-up")
    _add(note, SECTION_STEPS, "One made-up step")
    _add(note, SECTION_CLIENT_PROVIDES, "A made-up file")
    assert note.in_scope == ["One made-up item"]
    assert note.out_of_scope == ["Anything else made-up"]
    assert note.steps == ["One made-up step"]
    assert note.client_provides == ["A made-up file"]


def test_add_ignores_unknown_section():
    """An unknown section name changes nothing."""
    note = ScopeNote()
    _add(note, "Nowhere", "One made-up item")
    assert note.is_empty()


def test_writer_needs_a_callable():
    """The model must be a callable."""
    with pytest.raises(TypeError):
        ScopeWriter("not callable")


def test_writer_asks_model_once():
    """One call to scope makes one call to the model."""
    seen = []
    writer = ScopeWriter(fake_model(ANSWER, seen))
    writer.scope(make_request())
    assert len(seen) == 1


def test_writer_prompt_comes_from_request():
    """The model receives the request prompt."""
    seen = []
    writer = ScopeWriter(fake_model(ANSWER, seen))
    writer.scope(make_request(notes="Made-up note"))
    assert seen[0] == make_request(notes="Made-up note").as_prompt()


def test_writer_returns_note():
    """The model answer becomes a scope note."""
    writer = ScopeWriter(fake_model(ANSWER))
    note = writer.scope(make_request())
    assert isinstance(note, ScopeNote)
    assert note.steps == ["First made-up step"]


def test_writer_keeps_price_placeholder():
    """Even a priced answer leaves the placeholder in place."""
    writer = ScopeWriter(fake_model(ANSWER + "\nPrice: 500000\n"))
    note = writer.scope(make_request())
    assert note.price == PRICE_PLACEHOLDER
    assert "500000" not in note.as_text()


def test_writer_checks_request_first():
    """A bad request raises before the model is called."""
    seen = []
    writer = ScopeWriter(fake_model(ANSWER, seen))
    with pytest.raises(ValueError):
        writer.scope(make_request(job=""))
    assert seen == []


def test_writer_survives_empty_answer():
    """An empty answer gives an empty note, not an error."""
    writer = ScopeWriter(fake_model(""))
    assert writer.scope(make_request()).is_empty()


def test_settings_object_is_not_a_dict(office):
    """Settings arrive as an object, never a dict."""
    assert not isinstance(office, dict)


def test_note_text_is_plain_text(tmp_path, office):
    """The note can be written to a folder as plain text."""
    path = tmp_path / "scope.txt"
    path.write_text(build_note(ANSWER).as_text(), encoding="utf-8")
    assert PRICE_PLACEHOLDER in path.read_text(encoding="utf-8")
