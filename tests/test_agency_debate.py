import pytest

from office_os.agency.debate import debate


def test_debate_agrees_early(office, tmp_path):
    """debate stops after the first round when both models pick the same option."""
    agreed_resp = "option_a"

    def ask(mdl, question):
        # First call: case for each option (two models, two options = 4 calls)
        # Second call: pick prompt (two models = 2 calls)
        if "pick" in question and "option_a" in question and "option_b" in question:
            return agreed_resp
        return f"case_for_{question}_{mdl}"

    result = debate(
        question="Should we fix the bug?",
        options=["option_a", "option_b"],
        ask=ask,
        models=["model_x", "model_y"],
        rounds=2,
    )
    assert result["pick"] == "option_a"
    assert result["rounds_used"] == 1
    assert len(result["history"]) == 6  # 4 case calls + 2 pick calls


def test_debate_no_agreement(office, tmp_path):
    """debate exhausts the rounds limit when models never agree."""
    def ask(mdl, question):
        # Distinct responses so picks never match
        if "pick" in question:
            return f"pick_{mdl}"
        return f"case_{mdl}"

    result = debate(
        question="Shutdown the server?",
        options=["yes", "no"],
        ask=ask,
        models=["alpha", "beta"],
        rounds=2,
    )
    assert result["pick"] is None
    assert result["rounds_used"] == 2
    assert len(result["history"]) == 12  # 6 case calls per round * 2 rounds + 4 pick calls


def test_debate_uses_injected_models(office, tmp_path):
    """debate calls ask with the provided models and question."""
    called_models = []
    called_questions = []

    def ask(mdl, question):
        called_models.append(mdl)
        called_questions.append(question)
        return "answered"

    debate(
        question="To be or not to be?",
        options=["a", "b"],
        ask=ask,
        models=["m1", "m2"],
        rounds=1,
    )

    # Check all models were asked at least once
    assert len(called_models) > 0
    # Verify each model appeared in the call history
    for mdl in ["m1", "m2"]:
        assert mdl in called_models
