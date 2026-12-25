import json

import pytest

from office_os.agency.brain import Brain, BrainError, BudgetExceeded, parse_json


def env(**kw):
    return dict({"NVIDIA_API_KEY": "nvapi-test", "OFFICE_NIM_DAILY_CALLS": "2"}, **kw)


def test_calls_capped_and_logged(office):
    sent = []

    def transport(url, headers, body):
        sent.append((url, headers, body))
        return {"choices": [{"message": {"content": '{"ok": true}'}}],
                "usage": {"total_tokens": 12, "prompt_tokens": 9, "completion_tokens": 3}}
    b = Brain(office, env=env(), transport=transport)
    assert b.chat_json([{"role": "user", "content": "x"}], tier="fast") == {"ok": True}
    b.chat([{"role": "user", "content": "y"}], tier="hard")
    assert sent[0][2]["model"] != sent[1][2]["model"]
    assert sent[0][2]["response_format"] == {"type": "json_object"}
    assert b.usage_today() == {"calls": 2, "tokens": 24, "cap": 2}
    with pytest.raises(BudgetExceeded):
        b.chat([{"role": "user", "content": "z"}])
    assert "nvapi-test" not in b.log.read_text()  # the key is never logged


def test_fast_falls_back_to_hard_on_bad_json(office):
    answers = iter(["not json", '{"a": 1}'])
    tiers = []

    def transport(url, headers, body):
        tiers.append(body["model"])
        return {"choices": [{"message": {"content": next(answers)}}]}
    b = Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="5"), transport=transport)
    assert b.chat_json([{"role": "user", "content": "x"}]) == {"a": 1}
    assert tiers == [b.models["fast"], b.models["hard"]]


def test_no_key_no_call(office):
    with pytest.raises(BrainError, match="NVIDIA_API_KEY"):
        Brain(office, env={}).chat([{"role": "user", "content": "x"}])


def test_parse_json_fences():
    assert parse_json('```json\n{"x": 1}\n```') == {"x": 1}
    assert parse_json("nope") is None


def test_key_is_stripped_and_never_shown(office):
    from office_os.agency import space
    from office_os.agency.brain import redact
    key = "nvapi" + "-" + "AbCdEf1234567890"
    b = Brain(office, env={"NVIDIA_API_KEY": f"  {key}\n"}, transport=lambda u, h, body: {})
    assert b.key == key
    # a transport that leaks the header in its error, as urllib does for a bad header value
    def leaky(url, headers, body):
        raise ValueError(f"Invalid header value {headers['Authorization']!r}")
    out = space.test_brain(office, env={"NVIDIA_API_KEY": key}, transport=leaky)
    assert key not in out and "nvapi-" not in out
    def leaky_brain_error(url, headers, body):
        raise BrainError(f"NIM answered 401 for {headers['Authorization']}", 401)
    with pytest.raises(BrainError) as err:
        Brain(office, env={"NVIDIA_API_KEY": key}, transport=leaky_brain_error).chat([{"role": "user", "content": "x"}])
    assert key not in str(err.value)
    assert redact(f"token {key} and " + "nvapi" + "-zzzzzzzzzz", "") == "token [key hidden] and [key hidden]"
    assert key not in Brain(office, env={"NVIDIA_API_KEY": key}).log.parent.as_posix()


def test_real_http_bad_header_is_redacted(office):
    from office_os.agency import brain as brain_mod
    key = "nvapi" + "-" + "Secret123456789"
    with pytest.raises(BrainError) as err:
        brain_mod._http("https://example.invalid/v1", {"Authorization": f"Bearer {key}\nX: y"}, {})
    assert key not in str(err.value)


def test_retired_model_falls_back(office):
    tried = []

    def transport(url, headers, body):
        tried.append(body["model"])
        if body["model"] == "nvidia/old-retired":
            raise BrainError("NIM answered 410", 410)
        return {"choices": [{"message": {"content": "ok"}}]}
    b = Brain(office, env=env(OFFICE_NIM_FAST_MODEL="nvidia/old-retired", OFFICE_NIM_DAILY_CALLS="9"),
              transport=transport)
    assert b.chat([{"role": "user", "content": "x"}]) == "ok"
    assert tried == ["nvidia/old-retired", "nvidia/nemotron-3.5-lightning-30b-a3b"]
    assert b.models["fast"] == "nvidia/nemotron-3.5-lightning-30b-a3b"

    def all_gone(url, headers, body):
        raise BrainError("NIM answered 410", 410)
    with pytest.raises(BrainError, match="OFFICE_NIM_FAST_MODEL"):
        Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"), transport=all_gone).chat([{"role": "user", "content": "x"}])


def test_thinking_models_answers_are_found(office):
    from office_os.agency.brain import answer_text
    msg = lambda **m: {"choices": [{"message": m, "finish_reason": "stop"}]}
    assert answer_text(msg(content="ok")) == "ok"
    assert answer_text(msg(content="<think>hmm</think>\nok")) == "ok"
    assert answer_text(msg(content="", reasoning_content="Let me see.\nok")) == "ok"
    assert answer_text(msg(content=None, reasoning='thinking... {"a": 1}')) == '{"a": 1}'
    assert answer_text(msg(content=[{"type": "text", "text": "ok"}])) == "ok"
    with pytest.raises(BrainError, match="ran out of tokens"):
        answer_text({"choices": [{"message": {"content": ""}, "finish_reason": "length"}]})


def test_fast_calls_turn_thinking_off_and_retry_without(office):
    bodies = []

    def transport(url, headers, body):
        bodies.append(dict(body))
        if "chat_template_kwargs" in body:
            raise BrainError("NIM answered 400", 400)
        return {"choices": [{"message": {"content": "ok"}}]}
    b = Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"), transport=transport)
    assert b.chat([{"role": "user", "content": "x"}], max_tokens=5) == "ok"
    assert bodies[0]["chat_template_kwargs"] == {"enable_thinking": False} and bodies[0]["max_tokens"] == 32
    assert "chat_template_kwargs" not in bodies[1]
    hard = []
    Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"),
          transport=lambda u, h, body: hard.append(body) or {"choices": [{"message": {"content": "ok"}}]}).chat(
        [{"role": "user", "content": "x"}], tier="hard")
    assert "chat_template_kwargs" not in hard[0]


def test_hard_calls_stream_and_join(office):
    from office_os.agency.brain import read_stream
    import time as _t
    lines = [b": keep-alive", b'data: {"choices": [{"delta": {"reasoning_content": "thinking "}}]}',
             b'data: {"choices": [{"delta": {"content": "1. Plan"}}]}',
             b'data: {"choices": [{"delta": {"content": " it"}, "finish_reason": "stop"}], "usage": {"total_tokens": 7}}',
             b"data: [DONE]"]
    out = read_stream(lines, _t.time() + 30)
    assert out["choices"][0]["message"]["content"] == "1. Plan it" and out["usage"]["total_tokens"] == 7
    with pytest.raises(BrainError) as err:
        read_stream(lines, _t.time() - 1)
    assert err.value.code == 408
    seen = []
    b = Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"),
              transport=lambda u, h, body: seen.append(body) or {"choices": [{"message": {"content": "ok"}}]})
    b.chat([{"role": "user", "content": "x"}], tier="hard")
    b.chat([{"role": "user", "content": "x"}], tier="fast")
    assert seen[0].get("stream") is True and "stream" not in seen[1]
    assert b.timeouts == {"fast": 60.0, "hard": 170.0}


def test_real_http_passes_timeouts(office, monkeypatch):
    from office_os.agency import brain as brain_mod
    got = {}
    monkeypatch.setattr(brain_mod, "_http", lambda url, h, body, timeout=0, total=None: got.update(
        timeout=timeout, total=total, stream=body.get("stream")) or {"choices": [{"message": {"content": "ok"}}]})
    b = brain_mod.Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9", OFFICE_NIM_HARD_TIMEOUT="400"))
    b.transport = brain_mod._http
    b.chat([{"role": "user", "content": "x"}], tier="hard")
    assert got == {"timeout": 400.0, "total": 400.0, "stream": True}


def test_stream_stops_at_finish_and_keeps_late_words():
    from office_os.agency.brain import read_stream
    import time as _t

    def endless():
        yield b'data: {"choices": [{"delta": {"content": "1. Do it"}, "finish_reason": "stop"}]}'
        raise AssertionError("read past the finish")
    out = read_stream(endless(), _t.time() + 30)
    assert out["choices"][0]["message"]["content"] == "1. Do it"
    # the limit passes after the answer has started: the words so far are kept
    ticks = iter([0, 0, 99, 99])
    lines = [b'data: {"choices": [{"delta": {"reasoning_content": "hmm"}}]}',
             b'data: {"choices": [{"delta": {"content": "1. Half a plan"}}]}',
             b'data: {"choices": [{"delta": {"content": " more"}}]}']
    out = read_stream(lines, 10, clock=lambda: next(ticks))
    assert out["choices"][0]["message"]["content"] == "1. Half a plan"
    assert out["choices"][0]["finish_reason"] == "time"
    # still only thinking when the limit passes: that's a timeout
    ticks = iter([0, 99])
    with pytest.raises(BrainError) as err:
        read_stream([b'data: {"choices": [{"delta": {"reasoning_content": "hmm"}}]}', b"data: x"], 10,
                    clock=lambda: next(ticks))
    assert err.value.code == 408


def test_hard_calls_ask_for_less_thinking_and_retry_without(office):
    bodies = []

    def transport(url, headers, body):
        bodies.append(dict(body))
        if "reasoning_effort" in body:
            raise BrainError("NIM answered 400", 400)
        return {"choices": [{"message": {"content": "ok"}}]}
    b = Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"), transport=transport)
    assert b.chat([{"role": "user", "content": "x"}], tier="hard") == "ok"
    assert bodies[0]["reasoning_effort"] == "low" and "reasoning_effort" not in bodies[1]
    seen = []
    Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9", OFFICE_NIM_HARD_EFFORT="off"),
          transport=lambda u, h, body: seen.append(body) or {"choices": [{"message": {"content": "ok"}}]}).chat(
        [{"role": "user", "content": "x"}], tier="hard")
    assert "reasoning_effort" not in seen[0]
    rows = [json.loads(l) for l in b.log.read_text().splitlines()]
    assert all("secs" in r for r in rows)


def test_stream_may_stay_quiet_for_the_whole_limit_and_timeouts_say_which(office, monkeypatch):
    from office_os.agency import brain as brain_mod
    b = brain_mod.Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"))
    assert b.idle == {"fast": 60.0, "hard": 170.0}  # no 90-second cut on a thinking model
    assert brain_mod.Brain(office, env=env(OFFICE_NIM_HARD_IDLE="100")).idle["hard"] == 100.0

    def quiet(req, timeout=0):
        raise TimeoutError("timed out")
    monkeypatch.setattr(brain_mod.urllib.request, "urlopen", quiet)
    with pytest.raises(BrainError) as err:
        brain_mod._http("https://x", {}, {"stream": True}, timeout=100, total=240)
    assert err.value.code == 408 and "sent nothing for 100 s" in str(err.value)

    class Closed:
        def __enter__(self):
            return iter([b": ping"])

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(brain_mod.urllib.request, "urlopen", lambda req, timeout=0: Closed())
    with pytest.raises(BrainError) as err:
        brain_mod._http("https://x", {}, {"stream": True}, timeout=100, total=240)
    assert "closed the stream without an answer" in str(err.value)
    sent = []
    brain_mod.Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"),
                    transport=lambda u, h, body: sent.append(body) or {"choices": [{"message": {"content": "ok"}}]}
                    ).chat([{"role": "user", "content": "x"}], tier="hard")
    assert sent[0]["stream_options"] == {"include_usage": True}


def test_quick_mode_and_per_call_limit(office, monkeypatch):
    from office_os.agency import brain as brain_mod
    sent = []
    b = brain_mod.Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"),
                        transport=lambda u, h, body: sent.append(body) or {"choices": [{"message": {"content": "ok"}}]})
    b.chat([{"role": "user", "content": "x"}], tier="hard", thinking=False)
    assert sent[0]["chat_template_kwargs"]["thinking"] is False and sent[0]["reasoning_effort"] == "low"
    got = {}
    monkeypatch.setattr(brain_mod, "_http", lambda url, h, body, timeout=0, total=None: got.update(
        timeout=timeout, total=total) or {"choices": [{"message": {"content": "ok"}}]})
    b2 = brain_mod.Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"))
    b2.transport = brain_mod._http
    b2.chat([{"role": "user", "content": "x"}], tier="hard", limit=100)
    assert got == {"timeout": 100.0, "total": 100.0}
    # still thinking at the limit: the error says so
    from office_os.agency.brain import read_stream
    ticks = iter([0, 99])
    with pytest.raises(BrainError) as err:
        read_stream([b'data: {"choices": [{"delta": {"reasoning_content": "let me see"}}]}', b"data: x"], 10,
                    clock=lambda: next(ticks))
    assert "still thinking" in str(err.value) and "3 words" in str(err.value)


def test_hard_work_goes_to_glm_flash_with_nemotron_behind(office):
    from office_os.agency.brain import short_name
    b = Brain(office, env=env())
    assert b.models["hard"] == "z-ai/glm-5.3-flash"
    assert b.fallbacks["hard"] == ["zai-org/glm-5.3-flash", "nvidia/nemotron-3-ultra-550b-a55b"]
    assert "moonshotai/kimi-k3.1-pro" not in b.fallbacks["hard"]
    assert short_name("z-ai/glm-5.3-flash") == "GLM Flash" and short_name("nvidia/nemotron-3.5-bolt-e4b") == "Nemotron"
    # if the catalog id is the container's spelling, the second id is tried
    tried = []

    def transport(url, headers, body):
        tried.append(body["model"])
        if body["model"] == "z-ai/glm-5.3-flash":
            raise BrainError("NIM answered 404", 404)
        return {"choices": [{"message": {"content": "ok"}}]}
    b = Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"), transport=transport)
    assert b.chat([{"role": "user", "content": "x"}], tier="hard") == "ok"
    assert tried == ["z-ai/glm-5.3-flash", "zai-org/glm-5.3-flash"] and b.models["hard"] == "zai-org/glm-5.3-flash"
    sent = []
    Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"),
          transport=lambda u, h, body: sent.append(body) or {"choices": [{"message": {"content": "ok"}}]}).chat(
        [{"role": "user", "content": "x"}], tier="hard", thinking=False)
    assert sent[0]["reasoning_effort"] == "low"  # GLM can't skip thinking, so it thinks the least


def test_gateway_cut_offs_try_the_next_model(office):
    tried = []

    def transport(url, headers, body):
        tried.append(body["model"])
        if body["model"] == "z-ai/glm-5.3-flash":
            raise BrainError("NIM answered 504", 504)
        if body["model"] == "zai-org/glm-5.3-flash":
            raise BrainError("NIM answered 404", 404)
        return {"choices": [{"message": {"content": "1. Ultra's plan"}}]}
    b = Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"), transport=transport)
    assert b.chat([{"role": "user", "content": "x"}], tier="hard") == "1. Ultra's plan"
    assert tried == ["z-ai/glm-5.3-flash", "zai-org/glm-5.3-flash", "nvidia/nemotron-3-ultra-550b-a55b"]
    # all of them busy: one error naming each, with the code the caller can act on
    b = Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"),
              transport=lambda u, h, body: (_ for _ in ()).throw(BrainError("the model took longer than allowed", 408)))
    with pytest.raises(BrainError) as err:
        b.chat([{"role": "user", "content": "x"}], tier="hard")
    assert err.value.code == 408 and "every hard model was tried" in str(err.value)
    assert str(err.value).count("took longer") == 3
    # a real refusal is not hidden behind the next model
    b = Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"),
              transport=lambda u, h, body: (_ for _ in ()).throw(BrainError("NIM answered 401", 401)))
    with pytest.raises(BrainError) as err:
        b.chat([{"role": "user", "content": "x"}], tier="hard")
    assert err.value.code == 401


def test_backups_come_from_what_nim_serves(office):
    b = Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"))
    assert b.chain("hard")[0] == "z-ai/glm-5.3-flash"  # nothing known yet: the built-in list
    served = ["z-ai/glm-5.3-flash", "nvidia/nemotron-3-super-120b-a12b", "deepseek-ai/deepseek-v4-flash",
              "nvidia/nv-embedqa-e5-v5", "qwen/qwen3-next-80b-a3b-instruct", "nvidia/nemotron-3.5-lightning-30b-a3b"]
    assert b.refresh_models(lister=lambda: served) == sorted(served)
    chain = b.chain("hard")
    assert chain[0] == "z-ai/glm-5.3-flash"
    assert "zai-org/glm-5.3-flash" not in chain and "nvidia/nemotron-3-ultra-550b-a55b" not in chain
    assert chain[1:] == ["nvidia/nemotron-3-super-120b-a12b", "deepseek-ai/deepseek-v4-flash",
                         "qwen/qwen3-next-80b-a3b-instruct"]
    assert not any("embed" in m for m in chain)
    # cached for 12 hours; a failed check keeps the last list
    assert b.refresh_models(lister=lambda: []) == sorted(served)
    def boom():
        raise OSError("offline")
    assert b.refresh_models(lister=boom, force=True) == sorted(served)
    tried = []

    def transport(url, headers, body):
        tried.append(body["model"])
        if body["model"].startswith("z-ai"):
            raise BrainError("NIM answered 504", 504)
        return {"choices": [{"message": {"content": "ok"}}]}
    Brain(office, env=env(OFFICE_NIM_DAILY_CALLS="9"), transport=transport).chat(
        [{"role": "user", "content": "x"}], tier="hard")
    assert tried == ["z-ai/glm-5.3-flash", "nvidia/nemotron-3-super-120b-a12b"]
