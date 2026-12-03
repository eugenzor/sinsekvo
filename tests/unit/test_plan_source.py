"""The plan source text: decoding and the line index over its bytes."""

import pytest

from sinsekvo.plans.source import SourceEncodingError, SourceText, read_source


def _lines(source: SourceText) -> list[bytes]:
    return [source.line_bytes(line) for line in range(source.line_count)]


def _starts(source: SourceText) -> list[int]:
    return [source.line_start(line) for line in range(source.line_count)]


def test_lf_lines() -> None:
    source = read_source(b"one\ntwo\n\nfour\n")

    assert _lines(source) == [b"one", b"two", b"", b"four"]
    assert _starts(source) == [0, 4, 8, 9]
    assert source.line_start(source.line_count) == len(source.data)


def test_crlf_lines() -> None:
    source = read_source(b"one\r\ntwo\r\n\r\nfour\r\n")

    assert _lines(source) == [b"one", b"two", b"", b"four"]
    assert _starts(source) == [0, 5, 10, 12]
    assert source.line_end(0) == 3


def test_lone_cr_lines() -> None:
    source = read_source(b"one\rtwo\r\rfour\r")

    assert _lines(source) == [b"one", b"two", b"", b"four"]
    assert _starts(source) == [0, 4, 8, 9]


def test_mixed_line_endings() -> None:
    source = read_source(b"one\r\ntwo\nthree\rfour\n\r\nsix")

    assert _lines(source) == [b"one", b"two", b"three", b"four", b"", b"six"]
    assert _starts(source) == [0, 5, 9, 15, 20, 22]


def test_lf_followed_by_cr_is_two_line_endings() -> None:
    source = read_source(b"one\n\rthree")

    assert _lines(source) == [b"one", b"", b"three"]


def test_file_without_a_final_line_ending() -> None:
    source = read_source(b"one\ntwo")

    assert _lines(source) == [b"one", b"two"]
    assert source.line_end(1) == source.line_start(2) == 7


def test_empty_file_has_no_lines() -> None:
    source = read_source(b"")

    assert source.line_count == 0
    assert source.line_start(0) == 0


def test_offsets_count_bytes_not_characters() -> None:
    data = "Zażółć\n日本語\nlast\n".encode()

    source = read_source(data)

    assert source.text == "Zażółć\n日本語\nlast\n"
    assert _starts(source) == [0, 11, 21]
    assert data[source.line_start(2) :] == b"last\n"
    assert source.line_bytes(1).decode("utf-8") == "日本語"


def test_form_feed_and_unicode_separators_do_not_end_a_line() -> None:
    data = (
        "one\x0ctwo\x0bthree\N{LINE SEPARATOR}four\N{PARAGRAPH SEPARATOR}five\x85six\nlast\n"
    ).encode()

    source = read_source(data)

    assert source.line_count == 2
    assert source.line_bytes(1) == b"last"


def test_line_index_matches_the_markdown_parser() -> None:
    from sinsekvo.plans.blocks import Heading, top_level_blocks

    data = b"para\x0cgraph\r\n\r\n# One\r## Two\n\n### Three"
    source = read_source(data)

    headings = [block for block in top_level_blocks(source.text) if isinstance(block, Heading)]

    assert [source.line_bytes(heading.line) for heading in headings] == [
        b"# One",
        b"## Two",
        b"### Three",
    ]


def test_blank_lines_are_recognized() -> None:
    source = read_source(b"text\n\n \t \nmore\n")

    assert [source.line_is_blank(line) for line in range(4)] == [False, True, True, False]


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"\xef\xbb\xbf# Title\n", "byte order mark"),
        (b"# Title\n\x00\n", "NUL byte"),
        (b"# Title \xff\n", "not valid UTF-8"),
        (b"# Title \xc3", "not valid UTF-8"),
    ],
)
def test_text_that_markdown_would_alter_is_rejected(data: bytes, reason: str) -> None:
    with pytest.raises(SourceEncodingError, match=reason):
        read_source(data)
