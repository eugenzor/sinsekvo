"""Shell-free execution of external programs."""

import json
import re
import sys
from pathlib import Path

import pytest

import sinsekvo
from sinsekvo.core.process import run_command
from sinsekvo.errors import IncompatibleEnvironmentError, InvalidInputError

ECHO_ARGUMENTS = "import json, sys; print(json.dumps(sys.argv[1:]))"


def test_arguments_with_shell_metacharacters_arrive_unchanged(tmp_path: Path) -> None:
    arguments = [
        "a; touch hacked",
        "$(touch hacked)",
        "`touch hacked`",
        'it\'s "quoted"',
        "two words",
    ]

    result = run_command([sys.executable, "-c", ECHO_ARGUMENTS, *arguments], cwd=tmp_path)

    assert result.returncode == 0
    assert json.loads(result.stdout) == arguments
    assert list(tmp_path.iterdir()) == []


def test_output_and_exit_code_are_captured(tmp_path: Path) -> None:
    script = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"

    result = run_command([sys.executable, "-c", script], cwd=tmp_path)

    assert (result.returncode, result.stdout, result.stderr) == (3, "out\n", "err\n")
    assert result.argv == (sys.executable, "-c", script)


def test_command_runs_in_the_given_directory(tmp_path: Path) -> None:
    result = run_command([sys.executable, "-c", "import os; print(os.getcwd())"], cwd=tmp_path)

    assert Path(result.stdout.strip()).resolve() == tmp_path.resolve()


def test_environment_is_passed_when_given(tmp_path: Path) -> None:
    result = run_command(
        [sys.executable, "-c", "import os; print(os.environ['MARKER'])"],
        cwd=tmp_path,
        env={"MARKER": "present"},
    )

    assert result.stdout == "present\n"


def test_missing_executable_is_an_incompatible_environment(tmp_path: Path) -> None:
    with pytest.raises(IncompatibleEnvironmentError) as raised:
        run_command(["definitely-not-a-real-program-xyz"], cwd=tmp_path)

    assert raised.value.code == "command.not_found"
    assert "definitely-not-a-real-program-xyz" in raised.value.message


def test_timeout_is_an_incompatible_environment(tmp_path: Path) -> None:
    with pytest.raises(IncompatibleEnvironmentError) as raised:
        run_command(
            [sys.executable, "-c", "import time; time.sleep(30)"], cwd=tmp_path, timeout=0.2
        )

    assert raised.value.code == "command.timeout"


@pytest.mark.parametrize("argv", [[], "echo hello", [""], ["echo", "a\0b"], ["echo", 3]])
def test_invalid_argument_arrays_are_rejected(tmp_path: Path, argv: object) -> None:
    with pytest.raises(InvalidInputError) as raised:
        run_command(argv, cwd=tmp_path)  # type: ignore[arg-type]

    assert raised.value.code == "command.invalid"


def test_no_source_file_uses_a_shell() -> None:
    forbidden = re.compile(r"shell\s*=\s*True|os\.system\(|os\.popen\(|subprocess\.getoutput\(")
    package = Path(sinsekvo.__file__).parent

    offenders = [
        str(path)
        for path in package.rglob("*.py")
        if forbidden.search(path.read_text(encoding="utf-8"))
    ]

    assert offenders == []
