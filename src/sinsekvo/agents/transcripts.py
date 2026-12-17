"""Claude Code worker transcripts: where one lies and what its model calls used.

Claude Code keeps the transcript of a subagent at
``~/.claude/projects/<project>/<session>/subagents/agent-<id>.jsonl``. The
location is documented by Claude Code; the line format is not. In the
transcripts examined, a model call appears on one line per content block,
every one repeating the same ``message.id``, ``message.model`` and
``message.usage``.

The reader therefore accepts only the members it needs and answers "unknown"
for anything else: a format change empties figures and breaks nothing. The
worker identifier is never joined into a path; the file is found by comparing
directory entry names, and it is opened without following a link.
"""

import json
import os
import stat
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Final

from sinsekvo.agents.usage import ModelTokens
from sinsekvo.config import is_model_id

PROJECTS_DIR: Final = (".claude", "projects")
SUBAGENTS_DIR: Final = "subagents"
_COUNTS: Final = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)
_NO_FOLLOW: Final = getattr(os, "O_NOFOLLOW", 0)


class TranscriptError(Exception):
    """Why the usage of one worker is unknown.

    A problem found while reading is worded to follow "the transcript of worker <id>".
    """


def transcript_name(worker_id: str) -> str:
    return f"agent-{worker_id}.jsonl"


def _directories(path: Path) -> Iterator[Path]:
    """The subdirectories of ``path``, links not followed; none when it cannot be listed."""
    try:
        with os.scandir(path) as entries:
            found = [Path(entry.path) for entry in entries if entry.is_dir(follow_symlinks=False)]
    except OSError:
        return
    yield from sorted(found)


def locate(home: Path, worker_id: str) -> Path:
    """The one regular transcript file of ``worker_id`` below ``home``.

    No match, more than one match, and a match that is a link or not a regular
    file are problems; in none of these cases is a file opened.
    """
    name = transcript_name(worker_id)
    projects = home.joinpath(*PROJECTS_DIR)
    matches: list[tuple[Path, bool]] = []
    for project in _directories(projects):
        for session in _directories(project):
            subagents = session / SUBAGENTS_DIR
            try:
                with os.scandir(subagents) as entries:
                    for entry in entries:
                        if entry.name == name:
                            matches.append((Path(entry.path), entry.is_file(follow_symlinks=False)))
            except OSError:
                continue
    if not matches:
        raise TranscriptError(f"no transcript of worker `{worker_id}` was found")
    if len(matches) > 1:
        raise TranscriptError(f"{len(matches)} transcripts of worker `{worker_id}` were found")
    path, regular = matches[0]
    if not regular:
        raise TranscriptError(f"the transcript of worker `{worker_id}` is not a regular file")
    return path


def _count(usage: dict[str, Any], member: str) -> int:
    value = usage.get(member, 0)
    if type(value) is not int or value < 0:
        raise TranscriptError(f"has a model call that states `{member}` as no count")
    return value


def _calls(lines: Iterator[bytes]) -> dict[str, tuple[str, dict[str, Any]]]:
    """The last model and usage of every message identifier, in the order of first appearance."""
    calls: dict[str, tuple[str, dict[str, Any]]] = {}
    for raw in lines:
        if not raw.strip():
            continue
        try:
            line = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        if not isinstance(line, dict) or line.get("type") != "assistant":
            continue
        message = line.get("message")
        if not isinstance(message, dict):
            continue
        identifier, model, usage = message.get("id"), message.get("model"), message.get("usage")
        if isinstance(identifier, str) and isinstance(model, str) and isinstance(usage, dict):
            calls[identifier] = (model, usage)
    return calls


def summarize(lines: Iterator[bytes]) -> tuple[int, list[ModelTokens]]:
    """The number of counted calls and the tokens per model of one transcript's lines.

    A call whose four counts are all zero is not counted. A counted call with a
    malformed count or model, and a transcript without a counted call, are
    problems: a partial sum would understate silently.
    """
    calls = 0
    models: dict[str, ModelTokens] = {}
    for model, usage in _calls(lines).values():
        counts = [_count(usage, member) for member in _COUNTS]
        if not any(counts):
            continue
        if not is_model_id(model):
            raise TranscriptError("has a model call whose model is not a model identifier")
        calls += 1
        tokens = ModelTokens(model, *counts)
        known = models.get(model)
        models[model] = tokens if known is None else known.plus(tokens)
    if calls == 0:
        raise TranscriptError("holds no model call with token counts")
    return calls, list(models.values())


def read_transcript(path: Path) -> tuple[int, list[ModelTokens]]:
    """Read the transcript at ``path`` line by line, without following a link."""
    try:
        descriptor = os.open(path, os.O_RDONLY | _NO_FOLLOW)
    except OSError as error:
        raise TranscriptError(f"cannot be opened ({error.strerror})") from error
    with os.fdopen(descriptor, "rb") as handle:
        try:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise TranscriptError("is not a regular file")
            return summarize(iter(handle))
        except OSError as error:
            raise TranscriptError(f"cannot be read ({error.strerror})") from error
