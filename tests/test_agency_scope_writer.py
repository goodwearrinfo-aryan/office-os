"""Tests for office_os.agency.scope_writer."""

import pytest
from typing import Callable, Dict, Any

# Import the function to test.
from office_os.agency.scope_writer import scope


@pytest.fixture
def fake_model(request):
    """Create a fake model that returns a deterministic dict."""
    def _model(req: str, ask: str) -> Dict[str, Any]:
        # Use the request and ask only to satisfy the signature; they are not used.
        return {
            "in_scope": ["item1", "item2"],
            "out_of_scope": ["item3"],
            "steps": ["step1", "step2"],
            "client_provides": ["client_data"],
            "price": "1000",  # will be replaced by the scope_writer
        }
    return _model


def test_scope_returns_placeholder_price(fake_model):
    """The price must be the literal '[PRICE]' regardless of model output."""
    result = scope("any_request", "any_ask", fake_model)
    assert result["price"] == "[PRICE]"
    # Verify other keys are passed through unchanged.
    assert result["in_scope"] == ["item1", "item2"]
    assert result["out_of_scope"] == ["item3"]
    assert result["steps"] == ["step1", "step2"]
    assert result["client_provides"] == ["client_data"]


def test_scope_handles_missing_keys(fake_model):
    """If the model omits a key, it should be treated as an empty list."""
    # Create a model that returns a subset of keys.
    def _model(req: str, ask: str) -> Dict[str, Any]:
        return {
            "in_scope": [],
            # out_of_scope omitted
            "steps": [],
            # client_provides omitted
            "price": "2000",
        }
    result = scope("req", "ask", _model)
    assert result["price"] == "[PRICE]"
    assert result["in_scope"] == []
    assert result["out_of_scope"] == []
    assert result["steps"] == []
    assert result["client_provides"] == []


def test_scope_ignores_request_and_ask_parameters(fake_model):
    """The function should not use request or ask values."""
    # Use different values to ensure they are ignored.
    result1 = scope("req1", "ask1", fake_model)
    result2 = scope("req2", "ask2", fake_model)
    assert result1 == result2
    assert result1["price"] == "[PRICE]"


# Additional test to ensure the function returns a dict with all expected keys.
def test_scope_returns_all_keys(fake_model):
    """Validate that the returned dict contains all expected keys."""
    result = scope("req", "ask", fake_model)
    expected_keys = {"in_scope", "out_of_scope", "steps", "client_provides", "price"}
    assert set(result.keys()) == expected_keys
    assert isinstance(result["price"], str)
