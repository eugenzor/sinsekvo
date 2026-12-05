"""Text that the terminal can encode: an ASCII fallback instead of an encoding error."""

import sys


def output_encoding() -> str:
    """The encoding of stdout, as the interpreter configured it."""
    return getattr(sys.stdout, "encoding", None) or "utf-8"


def can_encode(text: str, encoding: str | None = None) -> bool:
    try:
        text.encode(encoding or output_encoding())
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def printable(text: str, encoding: str | None = None) -> str:
    """``text`` with every character stdout cannot encode replaced by ``?``."""
    target = encoding or output_encoding()
    try:
        return text.encode(target, errors="replace").decode(target)
    except LookupError:
        return text.encode("ascii", errors="replace").decode("ascii")


def choose(preferred: str, fallback: str, encoding: str | None = None) -> str:
    """``preferred`` when stdout can encode it, else ``fallback``."""
    return preferred if can_encode(preferred, encoding) else fallback
