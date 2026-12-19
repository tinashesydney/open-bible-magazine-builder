"""Convert a USFM passage into book Markdown.

The parser understands the markers a study export needs: ``\\id``, ``\\c``,
``\\v``, ``\\p``, and ``\\q`` (including numbered ``\\q1``). It does not
import a USFM library.
"""

from __future__ import annotations

import re
from pathlib import Path

from bible_mag.errors import ProjectError
from bible_mag.osis import usfm_book_name

_MARKER = re.compile(r"^\\([A-Za-z0-9]+)\b[ \t]?(.*)$")
_CHAPTER = re.compile(r"^(\d+)")
_VERSE = re.compile(r"^(\d+)(?:\s+(.*))?$")


def usfm_to_markdown(text: str) -> str:
    """Return chapter Markdown with ``:::verse`` blocks for `text`."""

    book = "Scripture"
    chapter: int | None = None
    blocks: list[tuple[int, list[tuple[int, str]], bool]] = []
    verses: list[tuple[int, str]] = []
    poetry = False
    pending: list[str] = []
    current_verse: int | None = None

    def flush_verse() -> None:
        nonlocal pending, current_verse
        if current_verse is None:
            pending = []
            return
        body = " ".join(part.strip() for part in pending if part.strip()).strip()
        verses.append((current_verse, body))
        pending = []
        current_verse = None

    def flush_block() -> None:
        nonlocal verses, poetry
        flush_verse()
        if chapter is None or not verses:
            verses = []
            poetry = False
            return
        blocks.append((chapter, verses, poetry))
        verses = []
        poetry = False

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _MARKER.match(line)
        if match is None:
            if current_verse is not None:
                pending.append(line)
            continue
        marker = match.group(1).lower()
        rest = match.group(2).strip()
        if marker == "id":
            code = rest.split()[0] if rest else ""
            book = usfm_book_name(code)
            continue
        if marker == "c":
            flush_block()
            number = _CHAPTER.match(rest)
            if number is None:
                raise ProjectError(f"USFM chapter marker has no number: {raw_line!r}")
            chapter = int(number.group(1))
            continue
        if marker == "v":
            flush_verse()
            verse_match = _VERSE.match(rest)
            if verse_match is None:
                raise ProjectError(f"USFM verse marker has no number: {raw_line!r}")
            current_verse = int(verse_match.group(1))
            if verse_match.group(2):
                pending.append(verse_match.group(2))
            continue
        if marker == "p":
            flush_block()
            poetry = False
            if rest and current_verse is None:
                pending.append(rest)
            continue
        if marker == "q" or marker.startswith("q") and marker[1:].isdigit():
            poetry = True
            if rest:
                if current_verse is None:
                    pending.append(rest)
                else:
                    pending.append(rest)
            continue
        # Other markers are ignored. Their trailing text is not Scripture.
    flush_block()

    if not blocks:
        raise ProjectError("USFM file has no \\c and \\v markers to import.")

    title = book if len({item[0] for item in blocks}) > 1 else f"{book} {blocks[0][0]}"
    parts = [
        "---",
        f"title: {title}",
        "deck: Imported from USFM",
        "---",
        "",
    ]
    last_chapter: int | None = None
    for number, verse_rows, is_poetry in blocks:
        if last_chapter != number and len(blocks) > 1:
            parts.append(f"## Chapter {number}")
            parts.append("")
        last_chapter = number
        reference = _reference(book, number, [row[0] for row in verse_rows])
        body = _verse_body(verse_rows, poetry=is_poetry)
        parts.append(f":::verse {reference}")
        parts.append(body)
        parts.append(":::")
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def import_usfm_file(path: Path) -> str:
    """Read `path` as UTF-8 USFM and return book Markdown."""

    path = Path(path)
    if not path.is_file():
        raise ProjectError(f"USFM file not found: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProjectError(f"Could not read {path}: {exc}") from exc
    return usfm_to_markdown(text)


def _reference(book: str, chapter: int, numbers: list[int]) -> str:
    ordered = sorted(set(numbers))
    if not ordered:
        return f"{book} {chapter}"
    if ordered == list(range(ordered[0], ordered[-1] + 1)):
        if ordered[0] == ordered[-1]:
            return f"{book} {chapter}:{ordered[0]}"
        return f"{book} {chapter}:{ordered[0]}-{ordered[-1]}"
    return f"{book} {chapter}:" + ",".join(str(number) for number in ordered)


def _verse_body(rows: list[tuple[int, str]], *, poetry: bool) -> str:
    lines = [text for _number, text in rows if text]
    if not lines:
        return ""
    if poetry:
        return "  \n".join(lines)
    return " ".join(lines)
