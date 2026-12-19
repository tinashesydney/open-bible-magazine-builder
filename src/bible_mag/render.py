"""Turn a loaded project into magazine HTML."""

from __future__ import annotations

import html
import re

from bible_mag import __version__
from bible_mag.blocks import Graphic, Note, Prose, Takeaways, Verse, WordCards
from bible_mag.errors import ProjectError
from bible_mag.css import build_css
from bible_mag.infographics import render_infographic
from bible_mag.load import Project
from bible_mag.markdown_render import render_markdown
from bible_mag.presets import get_preset
from bible_mag.repro import source_stamp
from bible_mag.themes import NAVY_GOLD

DEFAULT_READING_NOTE = (
    "Cream panels are the biblical text. Word cards pause on a Hebrew or Greek word. "
    "Teal or contrasting panels are study notes on commentarial questions. "
    "Navy panels carry a teaching note. The closing box gathers what the chapter asked you to keep."
)


def render_html(project: Project, *, preset: str | None = None) -> str:
    """Return a complete HTML document ready for WeasyPrint."""

    book = project.book
    theme = book.theme or NAVY_GOLD
    page = get_preset(preset or book.preset or "a4")
    toc_rows, body = _chapters(project)
    stamp = source_stamp()
    authors = book.authors or ([book.byline] if book.byline else [])
    author_meta = "".join(
        f'<meta name="author" content="{html.escape(author)}">' for author in authors
    )
    parts = [
        "<!DOCTYPE html>",
        f'<html lang="{html.escape(book.language or "en")}" dir="{_direction(book.language)}">',
        "<head>",
        '<meta charset="utf-8">',
        f"<title>{html.escape(book.title)}</title>",
        f'<meta name="generator" content="open-bible-magazine {html.escape(__version__)}">',
        f'<meta name="dcterms.created" content="{stamp}">',
        f'<meta name="dcterms.modified" content="{stamp}">',
        author_meta,
        f"<style>{build_css(theme, book.header, book.footer, preset=page)}</style>",
        "</head>",
        "<body>",
        _cover(project),
        _contents(project, toc_rows),
        body,
        "</body></html>",
    ]
    document = "\n".join(parts)
    missing = _image_missing_alt(document)
    if missing:
        raise ProjectError(
            "An image has no alt attribute. "
            'Use alt="" for a decorative image, or describe what the image shows. '
            f"Suggestion: edit the Markdown image so it reads ![description](file) or ![](file)."
        )
    return document


def _direction(language: str) -> str:
    code = (language or "en").lower()
    if code == "he" or code.startswith("he-") or code == "ar" or code.startswith("ar-"):
        return "rtl"
    return "ltr"


def _image_missing_alt(document: str) -> bool:
    """True when an ``<img>`` tag does not carry an alt attribute.

    ``alt=""`` is present and means the image is decorative.
    """

    lower = document.lower()
    index = 0
    while True:
        start = lower.find("<img", index)
        if start == -1:
            return False
        end = lower.find(">", start)
        if end == -1:
            return True
        tag = lower[start:end]
        if not _has_alt(tag):
            return True
        index = end + 1


def _has_alt(tag: str) -> bool:
    index = 0
    size = len(tag)
    while index < size:
        if tag.startswith("alt", index) and (index == 0 or not tag[index - 1].isalnum()):
            cursor = index + 3
            while cursor < size and tag[cursor].isspace():
                cursor += 1
            if cursor < size and tag[cursor] == "=":
                return True
        index += 1
    return False


def _chapters(project: Project) -> tuple[str, str]:
    rows: list[str] = []
    sections: list[str] = []
    for index, chapter in enumerate(project.chapters, start=1):
        chapter_id = f"ch-{index}"
        rows.append(
            "<tr class=\"toc-ch\">"
            f'<td class="toc-num"><span class="tn">{chapter.number:02d}</span></td>'
            f'<td class="toc-title"><a href="#{chapter_id}">{html.escape(chapter.title)}</a></td>'
            f'<td class="toc-page"><a href="#{chapter_id}">&#8203;</a></td>'
            "</tr>"
        )
        chunks: list[str] = []
        heading_index = 0
        for block in chapter.blocks:
            if isinstance(block, Prose):
                headings = []
                for title in _heading_titles(block.markdown):
                    anchor = f"{chapter_id}-s-{heading_index}"
                    heading_index += 1
                    headings.append((anchor, title))
                    rows.append(
                        "<tr class=\"toc-sub\">"
                        '<td class="toc-num"></td>'
                        f'<td class="toc-title"><a href="#{anchor}">{html.escape(title)}</a></td>'
                        f'<td class="toc-page"><a href="#{anchor}">&#8203;</a></td>'
                        "</tr>"
                    )
                chunks.append(_stamp_headings(render_markdown(block.markdown), [h[0] for h in headings]))
            elif isinstance(block, Verse):
                chunks.append(_verse(block))
            elif isinstance(block, WordCards):
                chunks.append(_cards(block))
            elif isinstance(block, Note):
                chunks.append(_note(block))
            elif isinstance(block, Takeaways):
                chunks.append(_takeaways(block))
            elif isinstance(block, Graphic):
                chunks.append(_graphic(block, project))
        deck = f'<span class="opdeck">{html.escape(chapter.deck)}</span>' if chapter.deck else ""
        sections.append(
            f'<section class="chapter" id="{chapter_id}">'
            '<header class="opener">'
            f'<span class="opnum">{chapter.number:02d}</span>'
            f'<h1 class="optitle">{html.escape(chapter.title)}</h1>'
            f"{deck}"
            "</header>"
            f'<div class="chapter-body">{"".join(chunks)}</div>'
            "</section>"
        )
    return "\n".join(rows), "\n".join(sections)


def _cover(project: Project) -> str:
    book = project.book
    title_class = "cover-title"
    if len(book.title) > 42:
        title_class += " longer"
    elif len(book.title) > 22:
        title_class += " long"
    series = f'<p class="cover-series">{html.escape(book.series)}</p>' if book.series else ""
    badge = f'<div class="cover-badge">{html.escape(book.edition)}</div>' if book.edition else ""
    subtitle = f'<p class="cover-sub">{html.escape(book.subtitle)}</p>' if book.subtitle else ""
    meta = _cover_meta(project)
    mark = f'<p class="cover-mark">{html.escape(book.publisher)}</p>' if book.publisher else ""
    footer_bits = [bit for bit in (book.series, book.edition) if bit]
    footer = " · ".join(footer_bits) or book.publisher
    return (
        '<section class="coverpage">'
        f"{mark}"
        '<div class="cover-frame"></div><div class="cover-frame-inner"></div>'
        '<div class="cover-content">'
        f"{badge}{series}"
        f'<h1 class="{title_class}">{html.escape(book.title)}</h1>'
        '<div class="cover-rule"></div>'
        f"{subtitle}"
        f'<p class="cover-meta">{meta}</p>'
        f'<p class="cover-footer">{html.escape(footer)}</p>'
        "</div></section>"
    )


def _cover_meta(project: Project) -> str:
    book = project.book
    if book.cover_note:
        lines = [html.escape(line.strip()) for line in book.cover_note.splitlines() if line.strip()]
        return "<br>".join(lines)
    lines = []
    if book.byline:
        lines.append(html.escape(book.byline))
    if book.scripture.translation:
        lines.append(html.escape(book.scripture.translation) + " Scripture")
    if book.edition:
        lines.append(html.escape(book.edition))
    return "<br>".join(lines)


def _contents(project: Project, rows: str) -> str:
    book = project.book
    subtitle = f'<p class="contents-sub">{html.escape(book.subtitle)}</p>' if book.subtitle else ""
    note = book.reading_note or DEFAULT_READING_NOTE
    copyright_html = _copyright_paragraphs(book.scripture.copyright_notice, "copyright")
    book_copyright = _copyright_paragraphs(book.copyright, "copyright small")
    return (
        '<section class="contents">'
        '<p class="eyebrow">Contents</p>'
        "<h2>In this study</h2>"
        f"{subtitle}"
        f'<table class="toc">{rows}</table>'
        '<div class="howto"><h3>How to read this book</h3>'
        f"<p>{html.escape(note)}</p></div>"
        f"{copyright_html}{book_copyright}"
        "</section>"
    )


def _verse(block: Verse) -> str:
    label = block.reference
    if block.translation:
        label = f"{label} · {block.translation}"
    return (
        '<div class="verse">'
        f'<p class="vref">{html.escape(label)}</p>'
        f"<blockquote>{render_markdown(block.text)}</blockquote>"
        "</div>"
    )


def _cards(group: WordCards) -> str:
    cards = []
    for card in group.cards:
        lang = card.language if card.language in ("he", "el") else "en"
        html_lang = "grc" if lang == "el" else lang
        translit = f'<div class="tr">{html.escape(card.transliteration)}</div>' if card.transliteration else ""
        strongs = f'<div class="st">{html.escape(card.strongs)}</div>' if card.strongs else ""
        cards.append(
            '<div class="word">'
            f'<div class="orig {lang}" lang="{html_lang}" dir="{"rtl" if lang == "he" else "ltr"}">'
            f"{html.escape(card.term)}</div>"
            f"{translit}{strongs}"
            f'<div class="mn">{html.escape(card.meaning)}</div>'
            "</div>"
        )
    return f'<div class="words">{"".join(cards)}</div>'


def _note(block: Note) -> str:
    kind = "rabbi" if block.kind == "rabbis" else "faith"
    head = "rhead" if kind == "rabbi" else "fhead"
    source = f'<p class="rsource">{html.escape(block.source)}</p>' if block.source else ""
    return (
        f'<div class="{kind}">'
        f'<p class="{head}">{html.escape(block.heading)}</p>'
        f"{source}"
        f"{render_markdown(block.body)}"
        "</div>"
    )


def _takeaways(block: Takeaways) -> str:
    items = "".join(f"<li>{_inline(item)}</li>" for item in block.items)
    return (
        '<div class="take">'
        f'<p class="takeh">{html.escape(block.heading)}</p>'
        f"<ul>{items}</ul>"
        "</div>"
    )


def _graphic(block: Graphic, project: Project) -> str:
    theme = project.book.theme or NAVY_GOLD
    caption = f'<p class="ig-cap">{html.escape(block.caption)}</p>' if block.caption else ""
    return (
        '<figure class="infographic">'
        f'<p class="ig-eyebrow">{html.escape(block.eyebrow)}</p>'
        f'<p class="ig-title">{html.escape(block.title)}</p>'
        f"{render_infographic(block, theme)}"
        f"{caption}"
        "</figure>"
    )


def _copyright_paragraphs(text: str, css_class: str) -> str:
    if not text.strip():
        return ""
    rendered = render_markdown(text)
    return rendered.replace("<p>", f'<p class="{css_class}">', 1).replace("<p>", f'<p class="{css_class}">')


def _inline(text: str) -> str:
    rendered = render_markdown(text)
    match = re.fullmatch(r"<p>(.*)</p>", rendered, flags=re.S)
    return match.group(1) if match else rendered


def _heading_titles(markdown_text: str) -> list[str]:
    from bible_mag.blocks import markdown_headings

    return markdown_headings(markdown_text)


def _stamp_headings(rendered: str, anchors: list[str]) -> str:
    index = 0

    def replace(match: re.Match) -> str:
        nonlocal index
        anchor = anchors[index] if index < len(anchors) else f"section-{index}"
        index += 1
        return f'<h2 id="{anchor}">{match.group(1)}</h2>'

    return re.sub(r"<h2>(.*?)</h2>", replace, rendered, flags=re.S)


