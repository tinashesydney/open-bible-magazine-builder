"""Count verses in ordinary Bible citations.

Citations are counted as quoted, not as a unique set. ``Genesis 12:1-3;
15:6`` is four verses. A repeated quotation is counted again. That matches
publisher rules that limit how many verses are quoted, including the Lockman
Foundation's NASB permission (up to and inclusive of 1,000 verses).
"""

from __future__ import annotations

import re

_DASH = r"[\-\u2010\u2011\u2012\u2013\u2014]"
_BOOK = (
    r"(?:[1-3]\s+)?"
    r"[A-Za-z][A-Za-z]+"
    r"(?:\s+[A-Za-z]+)*"
)
_ONE = rf"\d+(?:\s*{_DASH}\s*\d+)?"
# A comma-separated verse is not a new chapter: stop before "15:6".
_VERSES = rf"{_ONE}(?:\s*,\s*(?!\d+\s*:){_ONE})*"
_REF = re.compile(
    rf"(?:(?P<book>{_BOOK})\s+)?(?P<chapter>\d+)\s*:\s*(?P<verses>{_VERSES})\s*"
)
_RANGE = re.compile(rf"^(\d+)(?:\s*{_DASH}\s*(\d+))?$")


class ReferenceError(ValueError):
    """A citation could not be counted."""


def count_reference(citation: str) -> int:
    """Return the number of verses named by `citation`."""

    return sum(item[2] for item in expand_reference(citation))


def expand_reference(citation: str) -> list[tuple[str, int, int]]:
    """Return ``(book, chapter, verse_count)`` triples.

    A segment that omits the book, such as the second half of
    ``Genesis 12:1-3; 15:6``, inherits the previous book. The book is ``""``
    when a citation never names one.
    """

    counts: list[tuple[str, int, int]] = []
    for book, chapter, start, end in iter_ranges(citation):
        if counts and counts[-1][0] == book and counts[-1][1] == chapter:
            previous_book, previous_chapter, previous_count = counts[-1]
            counts[-1] = (previous_book, previous_chapter, previous_count + (end - start + 1))
        else:
            counts.append((book, chapter, end - start + 1))
    return counts


def iter_ranges(citation: str) -> list[tuple[str, int, int, int]]:
    """Return ``(book, chapter, start_verse, end_verse)`` for each range.

    ``Genesis 12:1-3`` is one range. ``Genesis 12:1,3`` is two. A segment
    that omits the book inherits the previous book.
    """

    text = _prepare(citation)
    if not text:
        raise ReferenceError("Scripture reference is empty.")

    pos = 0
    book = ""
    found: list[tuple[str, int, int, int]] = []
    saw_segment = False
    while pos < len(text):
        if saw_segment:
            separator = re.match(r"[\s,;]+", text[pos:])
            if separator is None:
                raise ReferenceError(f"Could not parse scripture reference {citation!r}.")
            pos += separator.end()
            if pos >= len(text):
                break
        match = _REF.match(text, pos)
        if match is None:
            raise ReferenceError(f"Could not parse scripture reference {citation!r}.")
        if match.group("book"):
            book = re.sub(r"\s+", " ", match.group("book")).strip()
        chapter = int(match.group("chapter"))
        for start, end in _verse_ranges(match.group("verses"), citation):
            found.append((book, chapter, start, end))
        saw_segment = True
        pos = match.end()

    if not found:
        raise ReferenceError(f"Could not parse scripture reference {citation!r}.")
    return found


def _prepare(citation: str) -> str:
    text = citation.strip()
    text = text.replace("\u00a0", " ")
    text = re.sub(r"\([^)]*\)", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,;")
    return text


def _verse_ranges(spec: str, citation: str) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    for bit in re.split(r"\s*,\s*", spec.strip()):
        match = _RANGE.fullmatch(bit.strip())
        if match is None:
            raise ReferenceError(f"Could not parse scripture reference {citation!r}.")
        start = int(match.group(1))
        end = int(match.group(2) or start)
        if start < 1 or end < start:
            raise ReferenceError(
                f"Verse range {bit.strip()!r} in {citation!r} is not ascending."
            )
        ranges.append((start, end))
    if not ranges:
        raise ReferenceError(f"Could not parse scripture reference {citation!r}.")
    return ranges
