"""Offline tests. Run from backend with python -m pytest ../tests/test_analyze.py."""
import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from openai import APIConnectionError

from app.services import analyze as ai

SEGMENTS = [
    {"id": i, "start": i*15, "end": (i+1)*15, "text": text}
    for i, text in enumerate(["决策树通过问题分类。", "例如根据天气决定出门。",
                              "随机森林组合多棵树。", "最后通过投票完成分类。"])
]
CLIP = dict(start_segment=0, end_segment=1, title="决策树", reason="有原理和案例", score=90)
GOOD = dict(clips=[CLIP], message="")


def reply(data):
    raw = data if isinstance(data, str) else json.dumps(data)
    choice = SimpleNamespace(message=SimpleNamespace(content=raw), finish_reason="stop")
    return SimpleNamespace(choices=[choice], usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50))


@pytest.fixture
def send(tmp_path, monkeypatch):
    monkeypatch.setattr(ai, "LEDGER", tmp_path / "usage.db")
    monkeypatch.setattr(ai, "load_dotenv", lambda *_: None)
    for name, value in dict(API_KEY="private-token", BASE_URL="https://example.invalid/v1",
                            MODEL="qwen-plus", CALL_LIMIT="100", BUDGET_CNY="3").items():
        monkeypatch.setenv("LLM_" + name, value)
    sdk = MagicMock()
    monkeypatch.setattr(ai, "OpenAI", sdk)
    create = sdk.return_value.__enter__.return_value.chat.completions.create
    create.return_value = reply(GOOD)
    return create


@pytest.mark.parametrize("mode", ["auto", "custom"])
def test_modes(send, mode):
    opts = dict(mode=mode, instruction="决策树", max_clips=1, target_duration=30)
    assert ai.analyze_transcript(SEGMENTS, opts) == GOOD
    args = send.call_args.kwargs
    assert ai.RULES[mode] in args["messages"][0]["content"]
    data = json.loads(args["messages"][1]["content"])
    assert data["instruction"] == ("决策树" if mode == "custom" else "")
    assert data["segments"] == SEGMENTS and data["max_clips"] == 1
    assert args["extra_body"] == {"enable_thinking": False}
    assert args["max_tokens"] == 2000
    assert ai.OpenAI.call_args.kwargs["max_retries"] == 0
    assert ai.OpenAI.call_args.kwargs["timeout"] == 45


def test_no_match(send):
    empty = dict(clips=[], message="没有相关主题")
    send.return_value = reply(empty)
    assert ai.analyze_transcript(SEGMENTS, dict(mode="custom", instruction="航天")) == empty
    assert send.call_count == 1


@pytest.mark.parametrize("bad", [
    "not json", {}, {"clips": []}, {"clips": [CLIP, CLIP]},
    *[{"clips": [CLIP | update]} for update in [
        {"score": 101}, {"score": -1}, {"title": " "}, {"start_segment": True},
        {"end_segment": 4}, {"start_segment": -1}, {"start_segment": 2}, {"end_segment": 0},
    ]],
])
def test_invalid(send, bad):
    send.return_value = reply(bad)
    with pytest.raises(ai.Problem, match="两次"):
        ai.analyze_transcript(SEGMENTS, {})
    assert send.call_count == 2


def test_maximum(send):
    send.return_value = reply({"clips": [CLIP, CLIP | dict(start_segment=2, end_segment=3)]})
    assert len(ai.analyze_transcript(SEGMENTS, {})["clips"]) == 2
    with pytest.raises(ai.Problem):
        ai.analyze_transcript(SEGMENTS, {"max_clips": 1})


@pytest.mark.parametrize("seconds", [19, 20, 90, 91])
def test_duration(seconds):
    data = json.dumps({"clips": [CLIP | dict(end_segment=0)]})
    segments = [{"start": 0, "end": seconds}]
    if 20 <= seconds <= 90:
        assert ai._parse(data, segments, 1)["clips"]
    else:
        with pytest.raises(ai.Problem):
            ai._parse(data, segments, 1)


def test_retry_and_usage(send):
    send.side_effect = [reply("invalid"), reply(GOOD)]
    assert ai.analyze_transcript(SEGMENTS, {}) == GOOD
    with closing(sqlite3.connect(ai.LEDGER)) as db:
        rows = db.execute("SELECT state, input_tokens, output_tokens, cny FROM calls ORDER BY id").fetchall()
    assert rows == [("invalid", 100, 50, 0.00018), ("ok", 100, 50, 0.00018)]


def test_budget(send, monkeypatch):
    monkeypatch.setenv("LLM_BUDGET_CNY", "0.001")
    with pytest.raises(ai.Problem, match="预算"):
        ai.analyze_transcript(SEGMENTS, {})
    send.assert_not_called()


def test_persistent_quota(send, monkeypatch):
    monkeypatch.setenv("LLM_CALL_LIMIT", "1")
    send.return_value = reply("invalid")
    for _ in range(2):
        with pytest.raises(ai.Problem, match="次数"):
            ai.analyze_transcript(SEGMENTS, {})
    assert send.call_count == 1


def test_api_error(send):
    send.side_effect = APIConnectionError(message="private-token", request=MagicMock())
    with pytest.raises(ai.Problem) as error:
        ai.analyze_transcript(SEGMENTS, {})
    assert "private-token" not in str(error.value)
    assert send.call_count == 2


def test_preflight(send, monkeypatch):
    assert ai.analyze_transcript(SEGMENTS[:1], {})["clips"] == []
    with pytest.raises(ai.Problem):
        ai.analyze_transcript(SEGMENTS, {"mode": "custom", "instruction": " "})
    with pytest.raises(ai.Problem):
        ai.analyze_transcript(SEGMENTS[1:], {})
    with pytest.raises(ai.Problem, match="过长"):
        ai.analyze_transcript(SEGMENTS, {"mode": "custom", "instruction": "测"*50000})
    monkeypatch.delenv("LLM_API_KEY")
    with pytest.raises(ai.Problem, match="LLM_API_KEY"):
        ai.analyze_transcript(SEGMENTS, {})
    send.assert_not_called()


def test_sdk_serialization(tmp_path, monkeypatch):
    """Use the installed SDK through request serialization, without a network."""
    from openai import DefaultHttpxClient

    monkeypatch.setattr(ai, "LEDGER", tmp_path / "offline.db")
    monkeypatch.setattr(ai, "load_dotenv", lambda *_: None)
    monkeypatch.setenv("LLM_API_KEY", "offline")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("LLM_MODEL", "qwen-plus")
    monkeypatch.setenv("LLM_CALL_LIMIT", "1")
    monkeypatch.setenv("LLM_BUDGET_CNY", "1")

    def intercept(self, request, **kwargs):
        from importlib import import_module
        http = import_module(type(request).__module__.split(".")[0])
        body = json.loads(request.content)
        assert body["enable_thinking"] is False
        assert body["model"] == "qwen-plus"
        assert body["response_format"] == {"type": "json_object"}
        return http.Response(200, request=request, json={
            "id": "offline", "model": "qwen-plus", "created": 1, "object": "chat.completion",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": json.dumps(GOOD)}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
        })

    monkeypatch.setattr(DefaultHttpxClient, "send", intercept)
    assert ai.analyze_transcript(SEGMENTS, {}) == GOOD


def test_reject_budget_over_team_limit(send, monkeypatch):
    monkeypatch.setenv("LLM_BUDGET_CNY", "3.01")
    with pytest.raises(ai.Problem, match="预算"):
        ai.analyze_transcript(SEGMENTS, {})
    send.assert_not_called()


def test_end_ranges():
    assert ai._end_ranges(SEGMENTS, 30) == [[0, 1, 3, 1], [1, 2, 3, 2], [2, 3, 3, 3]]
    rows = [dict(start=0, end=20), dict(start=25, end=90), dict(start=90, end=91)]
    assert ai._end_ranges(rows, 90) == [[0, 0, 1, 1], [1, 1, 2, 2]]


def test_duration_hint_on_retry(send):
    send.side_effect = [reply({"clips": [CLIP | {"end_segment": 0}]}), reply(GOOD)]
    assert ai.analyze_transcript(SEGMENTS, {"target_duration":30}) == GOOD
    messages = send.call_args.kwargs["messages"]
    assert "end_ranges" in messages[0]["content"]
    assert json.loads(messages[1]["content"])["end_ranges"][0] == [0, 1, 3, 1]


def test_no_legal_range(send):
    assert ai.analyze_transcript([SEGMENTS[0] | {"end": 91}], {})["clips"] == []
    send.assert_not_called()


def test_custom_short_topic_uses_nearby_sentences(send):
    send.return_value = reply({"clips": [CLIP | {"end_segment": 0}]})
    out = ai.analyze_transcript(SEGMENTS, {"mode":"custom", "instruction":"决策树"})
    assert out["clips"][0]["end_segment"] == 1
    assert "上下文" in out["clips"][0]["reason"]
    assert send.call_count == 1


def test_context_respects_pause():
    rows = [SEGMENTS[0], SEGMENTS[1] | {"start":20}]
    with pytest.raises(ai.Problem):
        ai._parse(json.dumps({"clips":[CLIP | {"end_segment":0}]}), rows, 1, custom=True)
