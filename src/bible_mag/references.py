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

    text = _prepare(citation)
    if not text:
        raise ReferenceError("Scripture reference is empty.")

    pos = 0
    book = ""
    found: list[tuple[str, int, int]] = []
    while pos < len(text):
        if found:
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
        verses = _count_verse_list(match.group("verses"), citation)
        found.append((book, chapter, verses))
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


def _count_verse_list(spec: str, citation: str) -> int:
    total = 0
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
        total += end - start + 1
    if total < 1:
        raise ReferenceError(f"Could not parse scripture reference {citation!r}.")
    return total
