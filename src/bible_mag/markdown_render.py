"""One Markdown configuration for PDF HTML and EPUB XHTML.

PDF and EPUB both use ``extra``, ``sane_lists``, ``smarty``, and ``tables``.
EPUB asks python-markdown for ``output_format="xhtml"`` so the fragment is
XML. Ordered lists, blockquotes, tables, ``####`` headings, footnotes, and
hard line breaks (the Psalm-line form of two trailing spaces) therefore
come from the same parser.
"""

from __future__ import annotations

import re

import markdown

from bible_mag.sanitize import sanitize_fragment, strip_unsafe_html

MARKDOWN_EXTENSIONS = ["extra", "sane_lists", "smarty", "tables"]

# A Hebrew run may include points, presentation forms (U+FB1D–FB4F), the
# combining grapheme joiner (U+034F), and ZWJ/ZWNJ (U+200D/U+200C) without
# splitting a pointed word into several spans.
_HEBREW = re.compile(
    r"[\u0590-\u05FF\uFB1D-\uFB4F]"
    r"(?:[\u034F\u0590-\u05FF\u200C\u200D\uFB1D-\uFB4F\s\u05BE\u05C0\u05C3\u05F3\u05F4]*"
    r"[\u0590-\u05FF\uFB1D-\uFB4F])?"
)
# Combining marks (U+0300–U+036F) stay inside the run so NFD Greek, where the
# accent is a separate code point after the letter, is not split.
_GREEK = re.compile(
    r"[\u0370-\u03FF\u1F00-\u1FFF][\u0300-\u036F]*"
    r"(?:[\u0370-\u03FF\u1F00-\u1FFF][\u0300-\u036F]*"
    r"|\s+[\u0370-\u03FF\u1F00-\u1FFF][\u0300-\u036F]*)*"
)
_TAG = re.compile(r"(<[^>]+>)")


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
    parts = _TAG.split(html_text)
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
            wrapped = _HEBREW.sub(
                lambda match: (
                    '<span xml:lang="he" lang="he" dir="rtl">'
                    f"{match.group(0)}</span>"
                ),
                part,
            )
            wrapped = _GREEK.sub(
                lambda match: (
                    '<span xml:lang="grc" lang="grc" dir="ltr">'
                    f"{match.group(0)}</span>"
                ),
                wrapped,
            )
            out.append(wrapped)
    return "".join(out)
