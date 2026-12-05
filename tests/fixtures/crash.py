"""A launcher that runs the real command line and dies at a named write, as after ``SIGKILL``.

Run as a script: ``crash.py <module:attribute> <before|after> <n> <cli argument>...``. It
replaces the attribute with a wrapper that calls ``os._exit(137)`` before or
after its n-th call, then runs ``sinsekvo`` with the remaining arguments.
With ``delay<seconds>`` instead, the n-th call first writes the file that
``SINSEKVO_TEST_DELAY_MARKER`` names and sleeps, which lets a test act while
the command is in the middle of a write.
Nothing is cleaned up and the production code holds no test hook. The
attribute is looked up where it is called: ``sinsekvo.persistence.state:save_state``
is the state write of every transition, ``...state:append_event`` its event.
"""

import importlib
import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Literal

KILLED = 137
SCRIPT = Path(__file__).resolve()

# The writes of the commands, by where they are called.
STATE_WRITE = "sinsekvo.persistence.state:save_state"
EVENT_APPEND = "sinsekvo.persistence.state:append_event"
INTENT_WRITE = "sinsekvo.persistence.intents:create_exclusive_bytes"
LOCK_CREATE = "sinsekvo.persistence.lock:create_exclusive_bytes"
CHECKBOX_WRITE = "sinsekvo.plans.completion:atomic_write_bytes"
METADATA_WRITE = "sinsekvo.plans.metadata:atomic_write_bytes"
PLAN_MOVE = "os:rename"

When = Literal["before", "after"]
DELAY_MARKER = "SINSEKVO_TEST_DELAY_MARKER"


def _install(target: str, when: str, count: int) -> None:
    module_name, attribute = target.split(":")
    module = importlib.import_module(module_name)
    original: Callable[..., Any] = getattr(module, attribute)
    calls = 0

    def wrapper(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == count and when.startswith("delay"):
            Path(os.environ[DELAY_MARKER]).write_text("waiting")
            time.sleep(float(when.removeprefix("delay")))
        if calls == count and when == "before":
            os._exit(KILLED)
        result = original(*args, **kwargs)
        if calls == count and when == "after":
            os._exit(KILLED)
        return result

    setattr(module, attribute, wrapper)


def main(arguments: list[str]) -> None:
    target, when, count, *cli = arguments
    _install(target, when, int(count))
    from sinsekvo.cli import app

    app(cli, prog_name="sinsekvo")


def run_crashing(
    target: str,
    when: When,
    count: int,
    *args: str,
    cwd: Path,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run ``sinsekvo <args>`` in a subprocess that dies at the n-th call of ``target``."""
    return subprocess.run(
        [sys.executable, str(SCRIPT), target, when, str(count), *args],
        cwd=cwd,
        env={**os.environ, **(env or {})},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )


if __name__ == "__main__":
    main(sys.argv[1:])


def start_delayed(
    target: str, seconds: float, marker: Path, *args: str, cwd: Path
) -> "subprocess.Popen[str]":
    """Start ``sinsekvo <args>`` so that it pauses before the first call of ``target``."""
    return subprocess.Popen(
        [sys.executable, str(SCRIPT), target, f"delay{seconds}", "1", *args],
        cwd=cwd,
        env={**os.environ, DELAY_MARKER: str(marker)},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
    )
