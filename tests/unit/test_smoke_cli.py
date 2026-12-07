"""The command line of the session harness and the documents that describe it."""

import shlex
from pathlib import Path

import pytest

from tests.fixtures.instructions import bundled_instructions, fences, instruction
from tests.smoke import __main__ as harness
from tests.smoke import phases
from tests.smoke.workspace import REPOSITORY

DOCUMENT = REPOSITORY / "docs" / "smoke" / "README.md"
PREFIX = ["uv", "run", "python", "-m", "tests.smoke"]


def _documented_commands() -> list[list[str]]:
    text = DOCUMENT.read_text(encoding="utf-8")
    commands = []
    for fence in fences(text):
        if fence.info != "bash":
            continue
        for line in fence.content.splitlines():
            words = shlex.split(line)
            if words[: len(PREFIX)] == PREFIX:
                commands.append(words[len(PREFIX) :])
    return commands


def test_help_lists_both_commands() -> None:
    text = harness.parser().format_help()

    assert "python -m tests.smoke" in text
    assert "{run,record}" in text
    assert "perform the procedure; stop at the first failed check" in text
    assert "write the sanitized record of a session" in text


def test_documented_commands_are_the_ones_the_module_accepts() -> None:
    commands = _documented_commands()

    assert [command[0] for command in commands] == ["run", "run", "record"]
    for command in commands:
        concrete = [
            {"<dir>": "/work", "<step>": "apply", "<file>": "defects.md"}.get(word, word)
            for word in command
        ]
        arguments = harness.parser().parse_args(concrete)
        assert arguments.command == command[0]
    options = {word for command in commands for word in command if word.startswith("--")}
    assert options == {"--workdir", "--from", "--to", "--out", "--defects"}


def test_steps_are_documented_in_order() -> None:
    text = DOCUMENT.read_text(encoding="utf-8")
    positions = [text.index(f"**`{step}`.**") for step in harness.STEPS]

    assert positions == sorted(positions)
    assert list(harness.STEP_FUNCTIONS) == list(harness.STEPS)
    assert set(phases.PHASES) == set(harness.STEPS) - {"setup", "final"}


def test_unknown_step_and_reversed_range_are_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        harness.parser().parse_args(["run", "--workdir", str(tmp_path), "--from", "resume"])
    capsys.readouterr()
    (tmp_path / "session.json").write_text('{"model": "fable", "phases": {}}', encoding="utf-8")

    code = harness.main(["run", "--workdir", str(tmp_path), "--from", "apply", "--to", "explore"])

    assert code == 2
    assert "--to explore comes before --from apply" in capsys.readouterr().err


def test_run_needs_a_fresh_directory_and_continuing_needs_a_session(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    used = tmp_path / "used"
    used.mkdir()
    (used / "leftover").write_text("x", encoding="utf-8")

    assert harness.main(["run", "--workdir", str(used)]) == 2
    assert "is not empty; a session starts fresh" in capsys.readouterr().err
    assert harness.main(["run", "--workdir", str(tmp_path / "none"), "--from", "apply"]) == 2
    assert "holds no session to continue" in capsys.readouterr().err
    assert (
        harness.main(["record", "--workdir", str(tmp_path / "none"), "--out", str(tmp_path / "o")])
        == 2
    )
    assert "holds no session to record" in capsys.readouterr().err
    assert not (tmp_path / "o").exists()


def test_codex_is_stated_as_not_yet_supported() -> None:
    readme = (REPOSITORY / "README.md").read_text(encoding="utf-8")
    procedure = DOCUMENT.read_text(encoding="utf-8")
    apply = instruction(bundled_instructions(), "skill", "sinsekvo-apply")

    assert "**Codex is not yet supported.**" in readme
    assert "Codex is not yet supported." in procedure
    assert "no session has proven the workflows there" in procedure
    assert "**Codex.** Codex is not yet supported" in apply.body
    assert "only when `codex` is installed and `codex.models` maps every stage" in " ".join(
        procedure.split()
    )


def test_record_directory_holds_only_real_sessions() -> None:
    procedure = " ".join(DOCUMENT.read_text(encoding="utf-8").split())

    assert "Results of a simulated agent are never stored here." in procedure
    assert "not something to replace with a simulated agent" in procedure
