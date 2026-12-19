"""Convert a USFM passage into book Markdown.

The parser understands the markers a study export needs: ``\\id``, ``\\c``,
``\\v``, ``\\p``, and ``\\q`` (including numbered ``\\q1``). It does not
import a USFM library.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from bible_mag.errors import ProjectError
from bible_mag.osis import usfm_book_name

_MARKER = re.compile(r"^\\([A-Za-z0-9]+)\b[ \t]?(.*)$")
_CHAPTER = re.compile(r"^(\d+)")
_VERSE = re.compile(r"^(\d+)(?:\s+(.*))?$")
_MD_META = str.maketrans(
    {
        "\\": "\\\\",
        "`": "\\`",
        "*": "\\*",
        "_": "\\_",
        "[": "\\[",
        "]": "\\]",
        "{": "\\{",
        "}": "\\}",
    }
)


def usfm_to_markdown(text: str, warnings: list[str] | None = None) -> str:
    """Return chapter Markdown with ``:::verse`` blocks for `text`.

    ``\\p`` is paragraph formatting. It does not end the verse that is open,
    so the words after ``\\v 1 First words`` / ``\\p more words`` stay with
    verse 1. Text on a marker this importer does not treat as Scripture is
    kept as prose and named in a warning instead of being dropped.
    """

    book = "Scripture"
    chapter: int | None = None
    blocks: list[tuple[int, list[str], list[tuple[int, str]], bool]] = []
    verses: list[tuple[int, str]] = []
    loose: list[str] = []
    poetry = False
    pending: list[str] = []
    current_verse: int | None = None
    found_warnings: list[str] = []

    def flush_verse() -> None:
        nonlocal pending, current_verse
        if current_verse is None:
            if pending:
                loose.extend(part.strip() for part in pending if part.strip())
            pending = []
            return
        body = " ".join(part.strip() for part in pending if part.strip()).strip()
        verses.append((current_verse, body))
        pending = []
        current_verse = None

    def flush_block() -> None:
        nonlocal verses, poetry, loose
        flush_verse()
        prose = [part for part in loose if part.strip()]
        if chapter is None or (not verses and not prose):
            verses = []
            loose = []
            poetry = False
            return
        blocks.append((chapter, prose, verses, poetry))
        verses = []
        loose = []
        poetry = False

    def keep_text(rest: str) -> None:
        if not rest:
            return
        cleaned = _strip_footnotes(rest)
        if not cleaned:
            return
        if current_verse is not None:
            pending.append(cleaned)
        else:
            loose.append(cleaned)

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _MARKER.match(line)
        if match is None:
            keep_text(_strip_footnotes(line))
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
                pending.append(_strip_footnotes(verse_match.group(2)))
            continue
        if marker == "p":
            poetry = False
            keep_text(rest)
            continue
        if marker == "q" or marker.startswith("q") and marker[1:].isdigit():
            poetry = True
            keep_text(rest)
            continue
        if rest:
            found_warnings.append(
                f"USFM marker \\{match.group(1)} is not supported; its text was kept as prose."
            )
            keep_text(rest)
    flush_block()
    if warnings is not None:
        warnings.extend(found_warnings)

    if not blocks:
        raise ProjectError("USFM file has no \\c and \\v markers to import.")

    title = book if len({item[0] for item in blocks}) > 1 else f"{book} {blocks[0][0]}"
    parts = [
        "---",
        f"title: {json.dumps(title, ensure_ascii=False)}",
        "deck: Imported from USFM",
        "---",
        "",
    ]
    for note in found_warnings:
        parts.append(f"> {note}")
        parts.append("")
    last_chapter: int | None = None
    for number, prose_rows, verse_rows, is_poetry in blocks:
        if last_chapter != number and len(blocks) > 1:
            parts.append(f"## Chapter {number}")
            parts.append("")
        last_chapter = number
        for paragraph in prose_rows:
            parts.append(_escape_imported(paragraph))
            parts.append("")
        if not verse_rows:
            continue
        reference = _reference(book, number, [row[0] for row in verse_rows])
        body = _escape_imported(_verse_body(verse_rows, poetry=is_poetry))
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
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ProjectError(f"Could not read {path}: {exc}") from exc
    return usfm_to_markdown(text)


def _reference(book: str, chapter: int, numbers: list[int]) -> str:
    ordered = sorted(set(numbers))
    if not ordered:
        return f"{book} {chapter}"
    if len(ordered) == 1:
        return f"{book} {chapter}:{ordered[0]}"
    # Contiguous verses are a span. Comparing the ends avoids materializing
    # range(start, end), which is unbounded for a large verse number.
    if ordered[-1] - ordered[0] + 1 == len(ordered):
        return f"{book} {chapter}:{ordered[0]}-{ordered[-1]}"
    return f"{book} {chapter}:" + ",".join(str(number) for number in ordered)


def _strip_footnotes(text: str) -> str:
    """Drop USFM `\\f ... \\f*` notes in one forward pass.

    An unclosed `\\f` ends the kept text. The search never restarts over a
    growing suffix, so a 50 KB note without `\\f*` stays linear.
    """

    if "\\f" not in text:
        return text
    out: list[str] = []
    index = 0
    size = len(text)
    while index < size:
        if text.startswith("\\f", index) and not text.startswith("\\f*", index):
            close = text.find("\\f*", index + 2)
            if close == -1:
                break
            index = close + 3
            continue
        out.append(text[index])
        index += 1
    return "".join(out)


def _escape_imported(text: str) -> str:
    """Keep imported scripture from being read as Markdown or a directive.

    A line that begins with ``:::`` would close or open a bible-mag directive.
    Markdown metacharacters are escaped so emphasis, links, and headings in
    the source text stay literal.
    """

    lines: list[str] = []
    for line in text.splitlines():
        escaped = line.translate(_MD_META)
        indent = len(escaped) - len(escaped.lstrip(" "))
        body = escaped[indent:]
        if body.startswith(":::") or body.startswith("#"):
            body = "\\" + body
        lines.append((" " * indent) + body)
    return "\n".join(lines)


def _verse_body(rows: list[tuple[int, str]], *, poetry: bool) -> str:
    lines = [text for _number, text in rows if text]
    if not lines:
        return ""
    if poetry:
        return "  \n".join(lines)
    return " ".join(lines)
