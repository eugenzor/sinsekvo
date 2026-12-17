"""Synthetic Claude Code worker transcripts under a temporary home directory.

A transcript is written at
``<home>/.claude/projects/<project>/<session>/subagents/agent-<id>.jsonl``, in
the shape of the transcripts the design examined: a model call appears on one
line per content block, each line repeating the call's ``message.id``,
``message.model`` and ``message.usage``. The other lines (the prompt, tool
results, progress records) carry :data:`MARKER`, so a test can prove that no
text of a transcript leaves it.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

PROJECT: Final = "-tmp-repo"
SESSION: Final = "5d1c0c4e-session"
# Text that appears in every line that is not a counted model call.
MARKER: Final = "TRANSCRIPT-MARKER-7f3a"


@dataclass(frozen=True)
class Call:
    """One model call and the number of transcript lines it appears on."""

    message_id: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    lines: int = 1

    @property
    def total(self) -> int:
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_write_tokens
            + self.cache_read_tokens
        )


def call_line(call: Call, block: int = 0, usage: dict[str, Any] | None = None) -> str:
    """One line of ``call``: the content block ``block`` with the call's usage."""
    return json.dumps(
        {
            "type": "assistant",
            "uuid": f"{call.message_id}-{block}",
            "message": {
                "id": call.message_id,
                "model": call.model,
                "role": "assistant",
                "content": [{"type": "text", "text": f"{MARKER} block {block}"}],
                "usage": usage
                if usage is not None
                else {
                    "input_tokens": call.input_tokens,
                    "output_tokens": call.output_tokens,
                    "cache_creation_input_tokens": call.cache_write_tokens,
                    "cache_read_input_tokens": call.cache_read_tokens,
                    "service_tier": "standard",
                },
            },
        }
    )


def other_lines() -> list[str]:
    """Lines that change no count: a prompt, a tool result, a summary, junk and a blank line."""
    return [
        json.dumps({"type": "user", "message": {"role": "user", "content": f"{MARKER} prompt"}}),
        json.dumps(
            {
                "type": "user",
                "message": {
                    "role": "user",
                    "content": [{"type": "tool_result", "content": f"{MARKER} tool output"}],
                },
                "toolUseResult": {"stdout": f"{MARKER} stdout"},
            }
        ),
        json.dumps({"type": "summary", "summary": f"{MARKER} summary"}),
        json.dumps({"type": "assistant", "message": f"{MARKER} not an object"}),
        json.dumps({"type": "assistant", "message": {"id": 7, "model": "m", "usage": {}}}),
        f"{MARKER} not json",
        "[1, 2, 3]",
        "",
    ]


def transcript_lines(calls: list[Call], *, others: bool = True) -> list[str]:
    """The lines of a transcript of ``calls``, each on ``call.lines`` lines, among other lines."""
    lines = other_lines()[:2] if others else []
    for call in calls:
        lines.extend(call_line(call, block) for block in range(call.lines))
    if others:
        lines.extend(other_lines()[2:])
    return lines


def transcript_path(
    home: Path, worker_id: str, *, project: str = PROJECT, session: str = SESSION
) -> Path:
    return (
        home / ".claude" / "projects" / project / session / "subagents" / f"agent-{worker_id}.jsonl"
    )


def write_transcript(
    home: Path,
    worker_id: str,
    lines: list[str],
    *,
    project: str = PROJECT,
    session: str = SESSION,
) -> Path:
    """Write the transcript of ``worker_id`` with ``lines``, each ended with LF."""
    path = transcript_path(home, worker_id, project=project, session=session)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    return path


def write_calls(home: Path, worker_id: str, calls: list[Call], **where: str) -> Path:
    return write_transcript(home, worker_id, transcript_lines(calls), **where)


# The figures of the sample the design examined: one call on six lines with
# 898 output tokens, and four calls on thirteen lines in all.
SAMPLE_MODEL: Final = "claude-opus-5-5"
SAMPLE_CALLS: Final = [
    Call("msg_01", SAMPLE_MODEL, 3, 898, 21_000, 12_000, lines=6),
    Call("msg_02", SAMPLE_MODEL, 1, 240, 1_500, 33_000, lines=3),
    Call("msg_03", SAMPLE_MODEL, 1, 1_105, 2_200, 34_500, lines=2),
    Call("msg_04", SAMPLE_MODEL, 1, 402, 800, 101_902, lines=2),
]
SAMPLE_TOTAL: Final = sum(call.total for call in SAMPLE_CALLS)
