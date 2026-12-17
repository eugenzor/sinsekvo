"""Reading the usage of Claude Code workers from their transcripts."""

import json
import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from sinsekvo.agents import transcripts
from sinsekvo.agents.adapters.claude_code import TRANSCRIPT_SOURCE, ClaudeCodeAdapter
from sinsekvo.agents.adapters.codex import CodexAdapter
from sinsekvo.agents.usage import ModelTokens, UsageReading, WorkerUsage
from tests.fixtures.transcripts import (
    MARKER,
    PROJECT,
    SAMPLE_CALLS,
    SAMPLE_MODEL,
    SAMPLE_TOTAL,
    SESSION,
    Call,
    call_line,
    other_lines,
    transcript_lines,
    transcript_path,
    write_calls,
    write_transcript,
)

CLAUDE = ClaudeCodeAdapter()
OPUS = "claude-opus-5-5"
SONNET = "claude-sonnet-5-5"


def _usage(reading: UsageReading) -> WorkerUsage:
    assert reading.problem is None, reading.problem
    assert reading.usage is not None
    return reading.usage


def _unknown(reading: UsageReading) -> str:
    assert reading.usage is None
    assert reading.problem is not None
    return reading.problem


# The fixture


def test_fixture_writes_the_documented_layout(tmp_path: Path) -> None:
    path = write_calls(tmp_path, "a1b2c3", SAMPLE_CALLS)

    assert path == transcript_path(tmp_path, "a1b2c3")
    assert path.relative_to(tmp_path).parts == (
        ".claude",
        "projects",
        PROJECT,
        SESSION,
        "subagents",
        "agent-a1b2c3.jsonl",
    )
    lines = path.read_text(encoding="utf-8").splitlines()
    counted = [line for line in lines if line.startswith("{") and '"usage": {"input' in line]
    assert len(counted) == sum(call.lines for call in SAMPLE_CALLS) == 13
    assert len({json.loads(line)["message"]["id"] for line in counted}) == 4
    assert MARKER in path.read_text(encoding="utf-8")
    assert SAMPLE_TOTAL == 209_553


# Locating the transcript


def test_transcript_of_one_session_is_read(tmp_path: Path) -> None:
    write_calls(tmp_path, "a1b2c3", [Call("m1", OPUS, 10, 20, 30, 40)])
    write_calls(tmp_path, "other", [Call("m1", OPUS, 1, 1, 1, 1)], session="another")

    usage = _usage(CLAUDE.worker_usage(tmp_path, ["a1b2c3"]))

    assert usage == WorkerUsage(
        TRANSCRIPT_SOURCE, ("a1b2c3",), 1, (ModelTokens(OPUS, 10, 20, 30, 40),)
    )


def test_missing_transcript_is_unknown(tmp_path: Path) -> None:
    write_calls(tmp_path, "other", [Call("m1", OPUS, 1, 1, 1, 1)])

    assert "no transcript of worker `a1b2c3`" in _unknown(CLAUDE.worker_usage(tmp_path, ["a1b2c3"]))


def test_missing_claude_directory_is_unknown(tmp_path: Path) -> None:
    _unknown(CLAUDE.worker_usage(tmp_path / "nowhere", ["a1b2c3"]))


def test_two_matches_are_unknown_and_neither_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_calls(tmp_path, "a1b2c3", [Call("m1", OPUS, 1, 1, 1, 1)])
    write_calls(tmp_path, "a1b2c3", [Call("m1", OPUS, 1, 1, 1, 1)], project="-other-repo")
    monkeypatch.setattr(transcripts, "read_transcript", _never)

    assert "2 transcripts" in _unknown(CLAUDE.worker_usage(tmp_path, ["a1b2c3"]))


def test_link_is_unknown_and_not_followed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "elsewhere.jsonl"
    target.write_text(call_line(Call("m1", OPUS, 1, 1, 1, 1)) + "\n", encoding="utf-8")
    link = transcript_path(tmp_path, "a1b2c3")
    link.parent.mkdir(parents=True)
    link.symlink_to(target)
    monkeypatch.setattr(transcripts, "read_transcript", _never)

    assert "not a regular file" in _unknown(CLAUDE.worker_usage(tmp_path, ["a1b2c3"]))


def test_directory_of_that_name_is_unknown(tmp_path: Path) -> None:
    transcript_path(tmp_path, "a1b2c3").mkdir(parents=True)

    assert "not a regular file" in _unknown(CLAUDE.worker_usage(tmp_path, ["a1b2c3"]))


def test_linked_project_directory_is_not_searched(tmp_path: Path) -> None:
    real = tmp_path / "real-home"
    write_calls(real, "a1b2c3", [Call("m1", OPUS, 1, 1, 1, 1)])
    home = tmp_path / "home"
    (home / ".claude" / "projects").mkdir(parents=True)
    (home / ".claude" / "projects" / PROJECT).symlink_to(real / ".claude" / "projects" / PROJECT)

    _unknown(CLAUDE.worker_usage(home, ["a1b2c3"]))


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_unreadable_transcript_is_unknown(tmp_path: Path) -> None:
    path = write_calls(tmp_path, "a1b2c3", [Call("m1", OPUS, 1, 1, 1, 1)])
    path.chmod(0)
    try:
        problem = _unknown(CLAUDE.worker_usage(tmp_path, ["a1b2c3"]))
    finally:
        path.chmod(0o600)

    assert "the transcript of worker `a1b2c3` cannot be opened" in problem


@pytest.mark.parametrize("worker_id", ["../../etc", "a/b", "a.b", "", "x" * 129, "agent a"])
def test_malformed_identifier_opens_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, worker_id: str
) -> None:
    monkeypatch.setattr(os, "scandir", _never)
    monkeypatch.setattr(os, "open", _never)

    problem = _unknown(CLAUDE.worker_usage(tmp_path, ["a1b2c3", worker_id]))

    assert "rejected worker identifier" in problem


def _never(*_: object, **__: object) -> Iterator[object]:
    raise AssertionError("nothing may be read")


# Counting model calls


def test_a_call_on_several_lines_counts_once(tmp_path: Path) -> None:
    write_transcript(
        tmp_path, "a1b2c3", [call_line(Call("m1", OPUS, output_tokens=898), b) for b in range(6)]
    )

    usage = _usage(CLAUDE.worker_usage(tmp_path, ["a1b2c3"]))

    assert usage.calls == 1
    assert usage.models == (ModelTokens(OPUS, 0, 898, 0, 0),)


def test_the_sample_counts_four_calls(tmp_path: Path) -> None:
    write_calls(tmp_path, "a1b2c3", SAMPLE_CALLS)

    usage = _usage(CLAUDE.worker_usage(tmp_path, ["a1b2c3"]))

    assert usage.calls == 4
    (tokens,) = usage.models
    assert tokens == ModelTokens(
        SAMPLE_MODEL,
        sum(call.input_tokens for call in SAMPLE_CALLS),
        sum(call.output_tokens for call in SAMPLE_CALLS),
        sum(call.cache_write_tokens for call in SAMPLE_CALLS),
        sum(call.cache_read_tokens for call in SAMPLE_CALLS),
    )
    assert (
        sum((tokens.input_tokens, tokens.output_tokens))
        + tokens.cache_write_tokens
        + (tokens.cache_read_tokens)
        == SAMPLE_TOTAL
    )


def test_other_lines_change_no_count(tmp_path: Path) -> None:
    call = Call("m1", OPUS, 1, 2, 3, 4, lines=2)
    write_transcript(tmp_path, "plain", transcript_lines([call], others=False))
    write_transcript(tmp_path, "noisy", transcript_lines([call]))

    assert (
        _usage(CLAUDE.worker_usage(tmp_path, ["noisy"])).models
        == _usage(CLAUDE.worker_usage(tmp_path, ["plain"])).models
    )


def test_two_models_in_the_order_of_their_first_call(tmp_path: Path) -> None:
    write_calls(
        tmp_path,
        "a1b2c3",
        [
            Call("m1", SONNET, 1, 1, 1, 1),
            Call("m2", OPUS, 10, 10, 10, 10),
            Call("m3", SONNET, 2, 2, 2, 2),
        ],
    )

    usage = _usage(CLAUDE.worker_usage(tmp_path, ["a1b2c3"]))

    assert usage.calls == 3
    assert usage.models == (ModelTokens(SONNET, 3, 3, 3, 3), ModelTokens(OPUS, 10, 10, 10, 10))


def test_the_last_line_of_a_call_wins(tmp_path: Path) -> None:
    write_transcript(
        tmp_path,
        "a1b2c3",
        [
            call_line(Call("m1", OPUS, 5, 1, 0, 0)),
            call_line(Call("m1", OPUS, 5, 300, 0, 0), 1),
        ],
    )

    assert _usage(CLAUDE.worker_usage(tmp_path, ["a1b2c3"])).models == (
        ModelTokens(OPUS, 5, 300, 0, 0),
    )


def test_a_missing_count_is_zero(tmp_path: Path) -> None:
    call = Call("m1", OPUS)
    write_transcript(tmp_path, "a1b2c3", [call_line(call, usage={"output_tokens": 7})])

    assert _usage(CLAUDE.worker_usage(tmp_path, ["a1b2c3"])).models == (
        ModelTokens(OPUS, 0, 7, 0, 0),
    )


def test_an_all_zero_call_is_not_counted(tmp_path: Path) -> None:
    write_calls(tmp_path, "a1b2c3", [Call("m1", "<synthetic>"), Call("m2", OPUS, 1, 0, 0, 0)])

    usage = _usage(CLAUDE.worker_usage(tmp_path, ["a1b2c3"]))

    assert (usage.calls, usage.models) == (1, (ModelTokens(OPUS, 1, 0, 0, 0),))


@pytest.mark.parametrize("lines", [[], ["", "  "], [call_line(Call("m1", OPUS))], other_lines()])
def test_a_transcript_without_a_counted_call_is_unknown(tmp_path: Path, lines: list[str]) -> None:
    write_transcript(tmp_path, "a1b2c3", lines)

    assert "holds no model call" in _unknown(CLAUDE.worker_usage(tmp_path, ["a1b2c3"]))


@pytest.mark.parametrize("value", [-1, 1.5, "12", True, None, [1]])
def test_a_malformed_count_makes_the_usage_unknown(tmp_path: Path, value: object) -> None:
    write_transcript(
        tmp_path,
        "a1b2c3",
        [
            call_line(Call("m1", OPUS, 100, 100, 100, 100)),
            call_line(Call("m2", OPUS), usage={"input_tokens": 1, "output_tokens": value}),
        ],
    )

    assert "`output_tokens`" in _unknown(CLAUDE.worker_usage(tmp_path, ["a1b2c3"]))


@pytest.mark.parametrize("model", ["", "two words", "x" * 129, "tab\there"])
def test_a_malformed_model_makes_the_usage_unknown(tmp_path: Path, model: str) -> None:
    write_calls(tmp_path, "a1b2c3", [Call("m1", model, 1, 1, 1, 1)])

    assert "not a model identifier" in _unknown(CLAUDE.worker_usage(tmp_path, ["a1b2c3"]))


def test_invalid_utf8_line_is_ignored(tmp_path: Path) -> None:
    path = write_calls(tmp_path, "a1b2c3", [Call("m1", OPUS, 1, 1, 1, 1)])
    path.write_bytes(path.read_bytes() + b"\xff\xfe broken\n")

    assert _usage(CLAUDE.worker_usage(tmp_path, ["a1b2c3"])).calls == 1


# Several workers


def test_two_workers_are_summed(tmp_path: Path) -> None:
    write_calls(tmp_path, "first", [Call("m1", OPUS, 1, 2, 3, 4)])
    write_calls(tmp_path, "second", [Call("m1", SONNET, 5, 5, 5, 5), Call("m2", OPUS, 1, 1, 1, 1)])

    usage = _usage(CLAUDE.worker_usage(tmp_path, ["first", "second"]))

    assert usage.worker_ids == ("first", "second")
    assert usage.calls == 3
    assert usage.models == (ModelTokens(OPUS, 2, 3, 4, 5), ModelTokens(SONNET, 5, 5, 5, 5))


def test_one_of_two_workers_without_a_transcript_makes_the_usage_unknown(tmp_path: Path) -> None:
    write_calls(tmp_path, "first", [Call("m1", OPUS, 1, 2, 3, 4)])

    assert "`second`" in _unknown(CLAUDE.worker_usage(tmp_path, ["first", "second"]))


def test_a_worker_named_twice_counts_once(tmp_path: Path) -> None:
    write_calls(tmp_path, "first", [Call("m1", OPUS, 1, 2, 3, 4)])

    usage = _usage(CLAUDE.worker_usage(tmp_path, ["first", "first"]))

    assert (usage.worker_ids, usage.calls) == (("first",), 1)


def test_codex_reports_no_usage(tmp_path: Path) -> None:
    write_calls(tmp_path, "a1b2c3", [Call("m1", OPUS, 1, 1, 1, 1)])

    assert "codex" in _unknown(CodexAdapter().worker_usage(tmp_path, ["a1b2c3"]))
