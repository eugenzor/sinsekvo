"""Processes that are alive or conclusively gone, for lock ownership tests."""

import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager


def dead_pid() -> int:
    """The ID of a child process that has exited and been reaped."""
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait(timeout=30)
    return child.pid


@contextmanager
def living_process() -> Iterator[int]:
    """A sleeping child process for the duration of the block."""
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    try:
        yield child.pid
    finally:
        child.kill()
        child.wait(timeout=30)
