from office_os.agency.listing_writer import LIMITS, write, _prompt, _fit


def _product(marketplace="amazon"):
    return {"marketplace": marketplace, "name": "Handmade Cotton Tote"}


def test_write_returns_listing_within_limits():
    def fake_ask(prompt):
        assert "Handmade Cotton Tote" in prompt
        assert "warm and plain" in prompt
        return {
            "title": "Handmade Cotton Tote",
            "bullets": ["bullet %d" % i for i in range(5)],
            "description": "A plain tote for daily use.",
        }

    result = write(_product(), "warm and plain", fake_ask)

    assert result["marketplace"] == "amazon"
    assert result["title"] == "Handmade Cotton Tote"
    assert len(result["bullets"]) == 5
    assert result["description"] == "A plain tote for daily use."
    assert len(result["title"]) <= LIMITS["amazon"]["title"]
    for bullet in result["bullets"]:
        assert len(bullet) <= LIMITS["amazon"]["bullet"]
    assert len(result["description"]) <= LIMITS["amazon"]["description"]


def test_write_truncates_long_fields_to_limits():
    def fake_ask(prompt):
        return {
            "title": "word " * 100,
            "bullets": ["b " * 100 for _ in range(5)],
            "description": "d " * 500,
        }

    result = write(_product("flipkart"), "", fake_ask)

    assert len(result["title"]) <= LIMITS["flipkart"]["title"]
    for bullet in result["bullets"]:
        assert len(bullet) <= LIMITS["flipkart"]["bullet"]
    assert len(result["description"]) <= LIMITS["flipkart"]["description"]


def test_write_keeps_only_five_bullets():
    def fake_ask(prompt):
        return {
            "title": "Title",
            "bullets": ["b%d" % i for i in range(8)],
            "description": "Desc",
        }

    result = write(_product(), "", fake_ask)

    assert len(result["bullets"]) == 5


def test_write_uses_generic_limits_for_unknown_marketplace():
    def fake_ask(prompt):
        return {
            "title": "T",
            "bullets": ["b%d" % i for i in range(5)],
            "description": "D",
        }

    result = write(_product("unknown-market"), "", fake_ask)

    assert result["marketplace"] == "unknown-market"
    assert len(result["title"]) <= LIMITS["generic"]["title"]


def test_write_raises_when_model_returns_incomplete_listing():
    def fake_ask(prompt):
        return {"title": "", "bullets": ["only one"], "description": ""}

    try:
        write(_product(), "", fake_ask)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")


def test_prompt_includes_limits_product_and_voice():
    limits = LIMITS["amazon"]
    prompt = _prompt(_product(), "plain and warm", limits)

    assert "200" in prompt
    assert "500" in prompt
    assert "2000" in prompt
    assert "Handmade Cotton Tote" in prompt
    assert "plain and warm" in prompt
    assert "never invent claims" in prompt


def test_fit_keeps_short_text_unchanged():
    assert _fit("  a   short  text ", 100) == "a short text"


def test_fit_truncates_on_word_boundary():
    text = "alpha beta gamma delta epsilon"
    fitted = _fit(text, 20)

    assert len(fitted) <= 20
    assert fitted == "alpha beta gamma"
