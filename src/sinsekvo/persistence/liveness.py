"""Whether a process exists on this host.

A process that is gone never comes back, so "gone" is conclusive. A process
that exists may carry a reused ID; that errs towards keeping a lock.
"""

import os


def process_exists(pid: int) -> bool:
    """Whether a process with ``pid`` exists, including one of another user."""
    if pid < 1:
        raise ValueError(f"process ID {pid} does not name one process")
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
