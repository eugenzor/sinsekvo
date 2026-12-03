"""The exact bytes of a plan file and the positions derived from them."""

from dataclasses import dataclass

_BYTE_ORDER_MARK = b"\xef\xbb\xbf"
_CR = 0x0D
_LF = 0x0A


class SourceEncodingError(ValueError):
    """The file is not text a plan can be read from."""


@dataclass(frozen=True)
class SourceText:
    """Decoded plan text with a line index over its bytes.

    Lines are numbered from zero, as Markdown tokens number them, and end at
    CRLF, a lone CR or LF. That is exactly how the Markdown parser splits its
    input; form feed and the Unicode separators do not end a line.
    """

    data: bytes
    text: str
    _starts: tuple[int, ...]
    _ends: tuple[int, ...]

    @property
    def line_count(self) -> int:
        return len(self._starts)

    def line_start(self, line: int) -> int:
        """Byte offset at which ``line`` begins; the file length for the line after the last."""
        if line == len(self._starts):
            return len(self.data)
        return self._starts[line]

    def line_end(self, line: int) -> int:
        """Byte offset just past the content of ``line``, before its line ending."""
        return self._ends[line]

    def line_bytes(self, line: int) -> bytes:
        """The bytes of ``line`` without its line ending."""
        return self.data[self._starts[line] : self._ends[line]]

    def line_is_blank(self, line: int) -> bool:
        return not self.line_bytes(line).strip()


def _index_lines(data: bytes) -> tuple[tuple[int, ...], tuple[int, ...]]:
    starts: list[int] = []
    ends: list[int] = []
    length = len(data)
    position = 0
    next_cr = data.find(_CR)
    next_lf = data.find(_LF)
    while position < length:
        if -1 < next_cr < position:
            next_cr = data.find(_CR, position)
        if -1 < next_lf < position:
            next_lf = data.find(_LF, position)
        starts.append(position)
        if next_cr == -1 and next_lf == -1:
            ends.append(length)
            break
        if next_cr != -1 and (next_lf == -1 or next_cr < next_lf):
            ends.append(next_cr)
            position = next_cr + (2 if next_lf == next_cr + 1 else 1)
        else:
            ends.append(next_lf)
            position = next_lf + 1
    return tuple(starts), tuple(ends)


def read_source(data: bytes) -> SourceText:
    """Decode ``data`` as strict UTF-8 and index its lines.

    Invalid UTF-8, a leading byte order mark and NUL bytes are rejected: the
    Markdown parser would silently alter such input, and positions computed
    from its tokens could no longer be trusted.
    """
    if data.startswith(_BYTE_ORDER_MARK):
        raise SourceEncodingError("the file starts with a byte order mark")
    if b"\x00" in data:
        raise SourceEncodingError("the file contains a NUL byte")
    try:
        text = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError as error:
        raise SourceEncodingError(
            f"the file is not valid UTF-8 (byte offset {error.start})"
        ) from error
    starts, ends = _index_lines(data)
    return SourceText(data, text, starts, ends)
