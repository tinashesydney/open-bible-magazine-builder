"""One Markdown configuration for PDF HTML and EPUB XHTML.

PDF and EPUB both use ``extra``, ``sane_lists``, ``smarty``, and ``tables``.
EPUB asks python-markdown for ``output_format="xhtml"`` so the fragment is
XML. Ordered lists, blockquotes, tables, ``####`` headings, footnotes, and
hard line breaks (the Psalm-line form of two trailing spaces) therefore
come from the same parser.
"""

from __future__ import annotations

import markdown

from bible_mag.sanitize import sanitize_fragment, strip_unsafe_html

MARKDOWN_EXTENSIONS = ["extra", "sane_lists", "smarty", "tables"]

_HEBREW_OPEN = '<span xml:lang="he" lang="he" dir="rtl">'
_GREEK_OPEN = '<span xml:lang="grc" lang="grc" dir="ltr">'


def render_markdown(text: str, *, xhtml: bool = False) -> str:
    """Convert a Markdown fragment to sanitized HTML or XHTML."""

    stripped = strip_unsafe_html(text or "").strip()
    if not stripped:
        return ""
    converter = markdown.Markdown(
        extensions=list(MARKDOWN_EXTENSIONS),
        output_format="xhtml" if xhtml else "html",
    )
    rendered = converter.convert(stripped)
    rendered = sanitize_fragment(strip_unsafe_html(rendered), xhtml=xhtml)
    return wrap_scripts(rendered)


def wrap_scripts(html_text: str) -> str:
    """Mark Hebrew and Greek runs in text nodes.

    Hebrew runs keep combining marks, U+034F, U+200C, U+200D, and Hebrew
    presentation forms inside one ``dir="rtl"`` element.
    """

    if not html_text:
        return ""
    parts = _split_tags(html_text)
    out: list[str] = []
    in_svg = False
    for part in parts:
        if part.startswith("<svg"):
            in_svg = True
            out.append(part)
        elif part.startswith("</svg"):
            in_svg = False
            out.append(part)
        elif part.startswith("<") or in_svg:
            out.append(part)
        else:
            hebrew = _wrap_runs(part, _hebrew_end, _HEBREW_OPEN)
            out.append(_wrap_outside_spans(hebrew, _greek_end, _GREEK_OPEN))
    return "".join(out)


def _split_tags(text: str) -> list[str]:
    parts: list[str] = []
    start = 0
    index = 0
    size = len(text)
    while index < size:
        if text[index] != "<":
            index += 1
            continue
        end = text.find(">", index + 1)
        if end == -1:
            break
        if index > start:
            parts.append(text[start:index])
        parts.append(text[index : end + 1])
        index = end + 1
        start = index
    if start < size:
        parts.append(text[start:])
    return parts


def _hebrew_base(char: str) -> bool:
    code = ord(char)
    return 0x0590 <= code <= 0x05FF or 0xFB1D <= code <= 0xFB4F


def _hebrew_filler(char: str) -> bool:
    code = ord(char)
    return (
        _hebrew_base(char)
        or code == 0x034F
        or code in {0x200C, 0x200D, 0x05BE, 0x05C0, 0x05C3, 0x05F3, 0x05F4}
        or char.isspace()
    )


def _hebrew_end(text: str, start: int) -> int | None:
    if not _hebrew_base(text[start]):
        return None
    size = len(text)
    index = start + 1
    last = start
    while index < size and _hebrew_filler(text[index]):
        if _hebrew_base(text[index]):
            last = index
        index += 1
    return last + 1


def _greek_letter(char: str) -> bool:
    code = ord(char)
    return 0x0370 <= code <= 0x03FF or 0x1F00 <= code <= 0x1FFF


def _combining(char: str) -> bool:
    return 0x0300 <= ord(char) <= 0x036F


def _greek_end(text: str, start: int) -> int | None:
    if not _greek_letter(text[start]):
        return None
    size = len(text)
    index = start + 1
    while index < size and _combining(text[index]):
        index += 1
    while index < size:
        if text[index].isspace():
            cursor = index + 1
            while cursor < size and text[cursor].isspace():
                cursor += 1
            if cursor < size and _greek_letter(text[cursor]):
                index = cursor + 1
                while index < size and _combining(text[index]):
                    index += 1
                continue
            break
        if _greek_letter(text[index]):
            index += 1
            while index < size and _combining(text[index]):
                index += 1
            continue
        break
    return index


def _wrap_runs(text: str, end_at, open_tag: str) -> str:
    if not text:
        return ""
    out: list[str] = []
    index = 0
    size = len(text)
    while index < size:
        end = end_at(text, index)
        if end is None:
            out.append(text[index])
            index += 1
            continue
        out.append(open_tag)
        out.append(text[index:end])
        out.append("</span>")
        index = end
    return "".join(out)


def _wrap_outside_spans(text: str, end_at, open_tag: str) -> str:
    if "<span" not in text:
        return _wrap_runs(text, end_at, open_tag)
    out: list[str] = []
    index = 0
    size = len(text)
    while index < size:
        start = text.find("<span", index)
        if start == -1:
            out.append(_wrap_runs(text[index:], end_at, open_tag))
            break
        out.append(_wrap_runs(text[index:start], end_at, open_tag))
        close = text.find("</span>", start)
        if close == -1:
            out.append(text[start:])
            break
        end = close + len("</span>")
        out.append(text[start:end])
        index = end
    return "".join(out)
