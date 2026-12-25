from __future__ import annotations

import io
import json
import urllib.error

import pytest

from office_os import think
from office_os.__main__ import main

KEY = "nvapi-test-key-not-real"


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeNIM:
    """Records each request and answers from a list of replies."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return FakeResp(json.dumps(reply).encode())


def answer(text, tin=10, tout=5):
    return {"choices": [{"message": {"content": text, "reasoning_content": "secret thoughts"},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": tin, "completion_tokens": tout}}


def cfg(**env):
    base = {"NVIDIA_API_KEY": KEY}
    base.update(env)
    return think.load_config(base)


def ledger(settings):
    return [json.loads(l) for l in think.ledger_path(settings).read_text().splitlines()]


def test_defaults_are_nim_models_only():
    c = cfg()
    assert c.base_url == "https://integrate.api.nvidia.com/v1"
    assert c.models["fast"] == "nvidia/nemotron-3.5-lightning-30b-a3b"
    assert c.models["medium"] == "nvidia/nemotron-3.5-super-vl-120b-a12b"
    assert c.models["deep"] == "moonshotai/kimi-k3.1-pro"
    assert c.enabled


def test_model_and_cap_overrides():
    c = cfg(OFFICE_THINK_MODEL_DEEP="moonshotai/kimi-k3", OFFICE_THINK_CAP_DEEP="3")
    assert c.models["deep"] == "moonshotai/kimi-k3"
    assert c.caps["deep"] == 3


def test_key_from_file(tmp_path):
    f = tmp_path / "nim.key"
    f.write_text(KEY + "\n")
    assert think.load_config({"OFFICE_NIM_KEY_FILE": str(f)}).key == KEY


def test_plain_http_endpoint_refused():
    with pytest.raises(think.ThinkError):
        think.load_config({"OFFICE_NIM_BASE_URL": "http://example.com/v1"})


def test_call_sends_model_and_key_and_logs_tokens_only(office):
    nim = FakeNIM([answer("route: fixer", 42, 7)])
    out = think.think(office, "Which agent?", level="fast", system="Pick one word.",
                      cfg=cfg(), opener=nim)
    assert out["text"] == "route: fixer"
    req = nim.requests[0]
    assert req.full_url == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert req.get_header("Authorization") == f"Bearer {KEY}"
    body = json.loads(req.data)
    assert body["model"] == "nvidia/nemotron-3.5-lightning-30b-a3b"
    assert body["max_tokens"] == think.MAX_OUTPUT["fast"]
    assert body["messages"][0] == {"role": "system", "content": "Pick one word."}
    rows = ledger(office)
    assert rows[0]["tokens_in"] == 42 and rows[0]["tokens_out"] == 7 and rows[0]["ok"]
    raw = think.ledger_path(office).read_text()
    for secret in (KEY, "Which agent?", "route: fixer", "secret thoughts"):
        assert secret not in raw
    assert "reasoning" not in json.dumps(out)


def test_no_key_refuses_without_sending(office):
    nim = FakeNIM([])
    with pytest.raises(think.ThinkError, match="no NIM key"):
        think.think(office, "hi", cfg=think.load_config({}), opener=nim)
    assert nim.requests == []


def test_daily_call_cap(office):
    c = cfg(OFFICE_THINK_CAP_DEEP="1")
    nim = FakeNIM([answer("plan")])
    think.think(office, "plan it", level="deep", cfg=c, opener=nim)
    with pytest.raises(think.ThinkError, match="cap of 1 deep"):
        think.think(office, "plan it again", level="deep", cfg=c, opener=nim)
    assert len(nim.requests) == 1


def test_daily_token_cap(office):
    c = cfg(OFFICE_THINK_TOKENS_PER_DAY="100")
    nim = FakeNIM([answer("ok", 90, 20)])
    think.think(office, "a", cfg=c, opener=nim)
    with pytest.raises(think.ThinkError, match="tokens is used up"):
        think.think(office, "b", cfg=c, opener=nim)


def test_long_prompt_refused(office):
    with pytest.raises(think.ThinkError, match="summary"):
        think.think(office, "x" * (think.MAX_PROMPT_CHARS["fast"] + 1), cfg=cfg(), opener=FakeNIM([]))


def test_http_error_is_logged_and_hides_key(office):
    err = urllib.error.HTTPError("u", 429, "Too Many Requests", {}, None)
    with pytest.raises(think.ThinkError) as exc:
        think.think(office, "hi", cfg=cfg(), opener=FakeNIM([err]))
    assert "429" in str(exc.value) and KEY not in str(exc.value)
    assert ledger(office)[0]["ok"] is False


def test_checked_climbs_only_when_check_fails(office):
    nim = FakeNIM([answer("not json"), answer('{"steps": [1]}')])
    out = think.think_checked(office, "make a plan", check=lambda t: t.startswith("{"),
                              cfg=cfg(), opener=nim)
    assert out["level"] == "medium" and out["tries"] == ["fast", "medium"]
    assert len(nim.requests) == 2


def test_checked_gives_up_at_top(office):
    nim = FakeNIM([answer("no"), answer("no")])
    with pytest.raises(think.ThinkError, match="tried fast, medium"):
        think.think_checked(office, "x", check=lambda t: False, top="medium", cfg=cfg(), opener=nim)


def test_usage_counts_by_level(office):
    nim = FakeNIM([answer("a", 3, 4), answer("b", 5, 6)])
    c = cfg()
    think.think(office, "1", level="fast", cfg=c, opener=nim)
    think.think(office, "2", level="deep", cfg=c, opener=nim)
    u = think.usage(office, cfg=c)
    assert u["tokens"] == 18
    assert u["levels"]["fast"]["calls"] == 1 and u["levels"]["deep"]["calls"] == 1
    assert u["levels"]["deep"]["left"] == c.caps["deep"] - 1


def test_models_lists_names(office):
    nim = FakeNIM([{"data": [{"id": "moonshotai/kimi-k3.1-pro"}, {"id": "nvidia/x"}]}])
    assert think.models(cfg=cfg(), opener=nim) == ["moonshotai/kimi-k3.1-pro", "nvidia/x"]
    assert nim.requests[0].full_url.endswith("/v1/models")


def test_cli_usage_without_key(office, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(office.office_tree.parent))
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("OFFICE_NIM_KEY_FILE", raising=False)
    assert main(["think-usage", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["enabled"] is False and data["tokens"] == 0


def test_cli_think_without_key_fails_cleanly(office, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(office.office_tree.parent))
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("OFFICE_NIM_KEY_FILE", raising=False)
    assert main(["think", "hello"]) == 2
    assert "no NIM key" in capsys.readouterr().err
