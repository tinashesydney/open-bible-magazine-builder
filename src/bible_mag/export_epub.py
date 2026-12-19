"""Export a bible-mag project to a pure-MIT EPUB 3 archive.

The writer uses the standard-library :mod:`zipfile` module and stays on the
project's MIT license. The Open Container Format requires the first zip entry to
be the file ``mimetype``, stored with no compression and no extra field,
containing the ASCII bytes ``application/epub+zip``.
"""

from __future__ import annotations

import re
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from bible_mag import __version__
from bible_mag.blocks import Graphic, Note, Prose, Takeaways, Verse, WordCards
from bible_mag.errors import ProjectError
from bible_mag.load import Project
from bible_mag.themes import NAVY_GOLD, Theme

_XHTML_NS = "http://www.w3.org/1999/xhtml"
_EPUB_NS = "http://www.idpf.org/2007/ops"
_OPF_NS = "http://www.idpf.org/2007/opf"
_DC_NS = "http://purl.org/dc/elements/1.1/"
_CONTAINER_NS = "urn:oasis:names:tc:opendocument:xmlns:container"

_HEBREW = re.compile(
    r"[\u0590-\u05FF](?:[\u0590-\u05FF\s\u05BE\u05C0\u05C3\u05F3\u05F4]*[\u0590-\u05FF])?"
)
_GREEK = re.compile(
    r"[\u0370-\u03FF\u1F00-\u1FFF](?:[\u0370-\u03FF\u1F00-\u1FFF\s]*[\u0370-\u03FF\u1F00-\u1FFF])?"
)
_HEADING = re.compile(r"^(#{1,3})\s+(?!#)(.+?)\s*#*\s*$")
_BULLET = re.compile(r"^\s*[-*]\s+(.*\S)\s*$")
_TOKEN = re.compile(
    r"("
    r"\*\*[^*\n]+?\*\*"
    r"|__[^_\n]+?__"
    r"|`[^`\n]+`"
    r"|\[[^\]\n]+\]\([^)\s]+\)"
    r"|(?<!\w)\*[^*\n]+?\*(?!\w)"
    r"|(?<!\w)_[^_\n]+?_(?!\w)"
    r")"
)
_EPUB_UUID_URL = "https://github.com/tinashesydney/open-bible-magazine-builder/epub/"


def export_project_to_epub(project: Project, output: Path) -> Path:
    """Write an EPUB 3 archive for `project`. Returns the output path."""

    if not project.chapters:
        raise ProjectError("Cannot export EPUB 3: the book has no chapters.")

    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)

    language = project.book.language or "en"
    chapters: list[tuple[str, str, str]] = []
    for index, chapter in enumerate(project.chapters, start=1):
        filename = f"chapter-{index:02d}.xhtml"
        title = chapter.title or f"Chapter {index}"
        chapters.append((filename, title, _chapter_document(chapter, index, language)))

    nav_name = "nav.xhtml"
    css_name = "styles.css"
    opf_name = "content.opf"
    files: list[tuple[str, bytes]] = [
        (f"OEBPS/{nav_name}", _nav_document(project, [(name, title) for name, title, _doc in chapters]).encode("utf-8")),
        (f"OEBPS/{css_name}", _stylesheet(project).encode("utf-8")),
    ]
    files.extend((f"OEBPS/{name}", document.encode("utf-8")) for name, _title, document in chapters)
    opf = _package_document(
        project,
        nav_name=nav_name,
        css_name=css_name,
        chapters=[(name, title) for name, title, _doc in chapters],
    ).encode("utf-8")

    _write_epub(
        output,
        [
            ("mimetype", b"application/epub+zip", zipfile.ZIP_STORED),
            ("META-INF/container.xml", _container_document().encode("utf-8"), zipfile.ZIP_DEFLATED),
            (f"OEBPS/{opf_name}", opf, zipfile.ZIP_DEFLATED),
            *[(name, data, zipfile.ZIP_DEFLATED) for name, data in files],
        ],
    )
    return output


def _write_epub(path: Path, entries: list[tuple[str, bytes, int]]) -> None:
    """Write `entries` in order. The first entry is stored uncompressed."""

    if not entries or entries[0][0] != "mimetype" or entries[0][2] != zipfile.ZIP_STORED:
        raise ProjectError("EPUB archive must start with an uncompressed mimetype entry.")
    with zipfile.ZipFile(path, "w") as archive:
        for name, data, method in entries:
            info = zipfile.ZipInfo(filename=name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = method
            info.external_attr = 0o644 << 16
            info.extra = b""
            info.file_size = len(data)
            info.create_system = 0
            archive.writestr(info, data)


def _container_document() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<container version="1.0" xmlns="{_CONTAINER_NS}">\n'
        "  <rootfiles>\n"
        '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
        "  </rootfiles>\n"
        "</container>\n"
    )


def _package_document(
    project: Project,
    *,
    nav_name: str,
    css_name: str,
    chapters: list[tuple[str, str]],
) -> str:
    book = project.book
    language = book.language or "en"
    identifier = "urn:uuid:" + str(_book_uuid(project))
    modified = datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    direction = "rtl" if language.lower().startswith(("he", "ar", "fa")) else "ltr"

    metadata = [
        f'<dc:identifier id="pub-id">{escape(identifier)}</dc:identifier>',
        f"<dc:title>{escape(book.title)}</dc:title>",
        f"<dc:language>{escape(language)}</dc:language>",
        f'<meta property="dcterms:modified">{modified}</meta>',
    ]
    if book.subtitle:
        metadata.append(f"<dc:description>{escape(book.subtitle)}</dc:description>")
    if book.byline:
        metadata.append(f"<dc:creator>{escape(book.byline)}</dc:creator>")
    if book.publisher:
        metadata.append(f"<dc:publisher>{escape(book.publisher)}</dc:publisher>")
    rights = "\n\n".join(
        part.strip()
        for part in (book.scripture.copyright_notice, book.copyright)
        if part and part.strip()
    )
    if rights:
        metadata.append(f"<dc:rights>{escape(rights)}</dc:rights>")
    if book.series:
        metadata.append(f'<meta property="belongs-to-collection" id="series">{escape(book.series)}</meta>')
    metadata.append(
        f'<meta property="schema:generator">open-bible-magazine {escape(__version__)}</meta>'
    )

    manifest = [
        f'<item id="nav" href="{escape(nav_name)}" media-type="application/xhtml+xml" properties="nav"/>',
        f'<item id="css" href="{escape(css_name)}" media-type="text/css"/>',
    ]
    spine = ['<itemref idref="nav"/>']
    for index, (filename, _title) in enumerate(chapters, start=1):
        item_id = f"chap-{index:02d}"
        manifest.append(
            f'<item id="{item_id}" href="{escape(filename)}" media-type="application/xhtml+xml"/>'
        )
        spine.append(f'<itemref idref="{item_id}"/>')

    meta_xml = "\n    ".join(metadata)
    manifest_xml = "\n    ".join(manifest)
    spine_xml = "\n    ".join(spine)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<package xmlns="{_OPF_NS}" version="3.0" unique-identifier="pub-id" xml:lang="{escape(language)}">\n'
        f'  <metadata xmlns:dc="{_DC_NS}">\n'
        f"    {meta_xml}\n"
        "  </metadata>\n"
        "  <manifest>\n"
        f"    {manifest_xml}\n"
        "  </manifest>\n"
        f'  <spine page-progression-direction="{direction}">\n'
        f"    {spine_xml}\n"
        "  </spine>\n"
        "</package>\n"
    )


def _book_uuid(project: Project) -> uuid.UUID:
    book = project.book
    seed = "\n".join((book.title, book.subtitle, book.path.as_posix()))
    return uuid.uuid5(uuid.NAMESPACE_URL, _EPUB_UUID_URL + seed)


def _nav_document(project: Project, chapters: list[tuple[str, str]]) -> str:
    book = project.book
    items = "\n".join(
        f"      <li><a href={quoteattr(filename)}>{escape(title)}</a></li>"
        for filename, title in chapters
    )
    header_bits = ['<header class="titlepage">']
    if book.series:
        header_bits.append(f'<p class="series">{escape(book.series)}</p>')
    if book.edition:
        header_bits.append(f'<p class="edition">{escape(book.edition)}</p>')
    header_bits.append(f"<h1>{escape(book.title)}</h1>")
    if book.subtitle:
        header_bits.append(f'<p class="subtitle">{escape(book.subtitle)}</p>')
    if book.byline:
        header_bits.append(f'<p class="byline">{escape(book.byline)}</p>')
    header_bits.append("</header>")

    rights_blocks: list[str] = []
    for text in (book.scripture.copyright_notice, book.copyright):
        rendered = prose_to_xhtml(text)
        if rendered:
            rights_blocks.append(rendered)
    rights = ""
    if rights_blocks:
        rights = '<section class="rights" epub:type="copyright-page"><h2>Rights</h2>' + "".join(rights_blocks) + "</section>"

    body = (
        "\n".join(header_bits)
        + "\n"
        + '<nav epub:type="toc" id="toc">\n'
        + "  <h2>Contents</h2>\n"
        + "  <ol>\n"
        + f"{items}\n"
        + "  </ol>\n"
        + "</nav>\n"
        + rights
    )
    return _xhtml_document(f"{book.title} — Contents" if book.title else "Contents", book.language, body)


def _chapter_document(chapter, index: int, language: str) -> str:
    chunks: list[str] = []
    for block in chapter.blocks:
        rendered = _render_block(block)
        if rendered:
            chunks.append(rendered)
    deck = f'<p class="deck">{escape(chapter.deck)}</p>' if chapter.deck else ""
    title = chapter.title or f"Chapter {index}"
    body = (
        f'<article class="chapter" id="chapter-{index}" epub:type="chapter">\n'
        "<header>\n"
        f'<p class="chapter-number">{chapter.number:02d}</p>\n'
        f"<h1>{escape(title)}</h1>\n"
        f"{deck}\n"
        "</header>\n"
        + "\n".join(chunks)
        + "\n</article>"
    )
    return _xhtml_document(title, language, body)


def _render_block(block) -> str:
    if isinstance(block, Prose):
        return prose_to_xhtml(block.markdown)
    if isinstance(block, Verse):
        return _verse(block)
    if isinstance(block, WordCards):
        return _word_cards(block)
    if isinstance(block, Takeaways):
        return _takeaways(block)
    if isinstance(block, Note):
        return _note(block)
    if isinstance(block, Graphic):
        return _graphic(block)
    return ""


def _verse(block: Verse) -> str:
    label = block.reference
    if block.translation:
        label = f"{label} · {block.translation}"
    body = prose_to_xhtml(block.text) or f"<p>{inline(block.text)}</p>"
    return (
        '<section class="verse" epub:type="epigraph">'
        f'<p class="vref">{escape(label)}</p>'
        f"{body}"
        "</section>"
    )


def _word_cards(group: WordCards) -> str:
    cards: list[str] = []
    for card in group.cards:
        lang = card.language if card.language in ("he", "el") else "en"
        direction = "rtl" if lang == "he" else "ltr"
        translit = f'<p class="tr">{escape(card.transliteration)}</p>' if card.transliteration else ""
        strongs = f'<p class="st">{escape(card.strongs)}</p>' if card.strongs else ""
        cards.append(
            '<article class="word">'
            f'<p class="orig" lang="{lang}" dir="{direction}">{escape(card.term)}</p>'
            f"{translit}{strongs}"
            f'<p class="mn">{escape(card.meaning)}</p>'
            "</article>"
        )
    return f'<section class="words">{"".join(cards)}</section>'


def _takeaways(block: Takeaways) -> str:
    items = "".join(f"<li>{inline(item)}</li>" for item in block.items)
    return (
        '<section class="takeaways">'
        f"<h2>{escape(block.heading)}</h2>"
        f"<ul>{items}</ul>"
        "</section>"
    )


def _note(block: Note) -> str:
    kind = "rabbis" if block.kind == "rabbis" else "teachers"
    source = f'<p class="source">{escape(block.source)}</p>' if block.source else ""
    body = prose_to_xhtml(block.body)
    return (
        f'<aside class="note {kind}">'
        f"<h2>{escape(block.heading)}</h2>"
        f"{source}{body}"
        "</aside>"
    )


def _graphic(block: Graphic) -> str:
    items = "".join(
        f"<li><strong>{escape(item.label)}</strong> {escape(item.detail)}</li>" if item.detail
        else f"<li>{escape(item.label)}</li>"
        for item in block.items
    )
    caption = f"<figcaption>{escape(block.caption)}</figcaption>" if block.caption else ""
    columns = ""
    if block.left or block.right:
        columns = f'<p class="columns">{escape(block.left)} · {escape(block.right)}</p>'
    return (
        '<figure class="infographic">'
        f'<p class="eyebrow">{escape(block.eyebrow)}</p>'
        f"<h2>{escape(block.title)}</h2>"
        f"{columns}<ol>{items}</ol>{caption}"
        "</figure>"
    )


def prose_to_xhtml(markdown: str) -> str:
    """Convert a Markdown fragment to a well-formed XHTML fragment."""

    if not markdown or not markdown.strip():
        return ""
    parts: list[str] = []
    paragraph: list[str] = []
    bullets: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            parts.append(f"<p>{inline(' '.join(paragraph))}</p>")
            paragraph.clear()

    def flush_bullets() -> None:
        if bullets:
            items = "".join(f"<li>{inline(item)}</li>" for item in bullets)
            parts.append(f"<ul>{items}</ul>")
            bullets.clear()

    for line in markdown.splitlines():
        heading = _HEADING.match(line)
        bullet = _BULLET.match(line)
        if heading:
            flush_paragraph()
            flush_bullets()
            level = len(heading.group(1))
            tag = "h3" if level >= 3 else "h2"
            parts.append(f"<{tag}>{inline(heading.group(2).strip())}</{tag}>")
        elif bullet:
            flush_paragraph()
            bullets.append(bullet.group(1).strip())
        elif not line.strip():
            flush_paragraph()
            flush_bullets()
        else:
            flush_bullets()
            paragraph.append(line.strip())
    flush_paragraph()
    flush_bullets()
    return "\n".join(parts)


def inline(text: str) -> str:
    """Escape text and render a small inline Markdown subset as XHTML."""

    if not text:
        return ""
    pieces: list[str] = []
    cursor = 0
    for match in _TOKEN.finditer(text):
        pieces.append(_scripts(escape(text[cursor : match.start()])))
        token = match.group(0)
        if token.startswith("**"):
            pieces.append(f"<strong>{_scripts(escape(token[2:-2]))}</strong>")
        elif token.startswith("__"):
            pieces.append(f"<strong>{_scripts(escape(token[2:-2]))}</strong>")
        elif token.startswith("`"):
            pieces.append(f"<code>{escape(token[1:-1])}</code>")
        elif token.startswith("["):
            label, href = token[1:].split("](", 1)
            href = href[:-1]
            if _safe_href(href):
                pieces.append(f"<a href={quoteattr(href)}>{_scripts(escape(label))}</a>")
            else:
                pieces.append(_scripts(escape(token)))
        else:
            pieces.append(f"<em>{_scripts(escape(token[1:-1]))}</em>")
        cursor = match.end()
    pieces.append(_scripts(escape(text[cursor:])))
    return "".join(pieces)


def _scripts(escaped: str) -> str:
    escaped = _HEBREW.sub(lambda match: f'<span lang="he" dir="rtl">{match.group(0)}</span>', escaped)
    return _GREEK.sub(lambda match: f'<span lang="el">{match.group(0)}</span>', escaped)


def _safe_href(url: str) -> bool:
    lowered = url.strip().lower()
    if not lowered or any(char in url for char in (' ', '"', "'", "<", ">", "\\")):
        return False
    if lowered.startswith(("http://", "https://", "mailto:")):
        return True
    if ":" in lowered:
        return False
    return True


def _xhtml_document(title: str, language: str, body: str) -> str:
    lang = escape(language or "en")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<html "
        f'xmlns="{_XHTML_NS}" xmlns:epub="{_EPUB_NS}" '
        f'lang="{lang}" xml:lang="{lang}">\n'
        "<head>\n"
        '  <meta charset="utf-8"/>\n'
        f"  <title>{escape(title)}</title>\n"
        '  <link rel="stylesheet" type="text/css" href="styles.css"/>\n'
        "</head>\n"
        "<body>\n"
        f"{body}\n"
        "</body>\n"
        "</html>\n"
    )


def _stylesheet(project: Project) -> str:
    theme: Theme = project.book.theme or NAVY_GOLD
    return f"""
html {{
  font-family: "Iowan Old Style", Palatino, "Palatino Linotype", Georgia, serif;
  line-height: 1.55;
  color: {theme.body};
  background: {theme.paper};
}}
body {{
  margin: 1.2rem;
}}
h1, h2, h3 {{
  font-family: "Source Serif 4", Georgia, serif;
  color: {theme.ink};
  line-height: 1.2;
}}
a {{ color: {theme.rabbi}; }}
.titlepage .series,
.chapter-number,
.vref,
.eyebrow {{
  letter-spacing: 0.08em;
  text-transform: uppercase;
  font-size: 0.78rem;
  color: {theme.muted};
}}
.deck, .subtitle {{
  font-style: italic;
  color: {theme.ink};
}}
.verse {{
  background: {theme.cream};
  border-left: 4px solid {theme.accent};
  padding: 0.8rem 1rem;
  margin: 1.2rem 0;
}}
.verse p {{ margin: 0.4rem 0; }}
.words {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(9rem, 1fr));
  gap: 0.8rem;
  margin: 1.2rem 0;
}}
.word {{
  border: 1px solid {theme.accent};
  background: white;
  padding: 0.7rem 0.8rem;
}}
.orig {{
  font-size: 1.45rem;
  color: {theme.ink};
  margin: 0;
}}
.orig[dir="rtl"] {{ text-align: right; }}
.tr, .st {{
  margin: 0.15rem 0;
  color: {theme.muted};
  font-size: 0.92rem;
}}
.mn {{ margin: 0.35rem 0 0; }}
.takeaways {{
  background: {theme.ink};
  color: {theme.on_ink};
  padding: 0.9rem 1.1rem;
  margin: 1.4rem 0;
}}
.takeaways h2 {{ color: {theme.accent_bright}; margin-top: 0; }}
.note {{
  background: {theme.rabbi_bg};
  border-top: 3px solid {theme.rabbi};
  padding: 0.8rem 1rem;
  margin: 1.2rem 0;
}}
.note h2 {{ color: {theme.rabbi}; }}
.infographic {{
  border: 1px solid {theme.ink};
  padding: 0.8rem 1rem;
  margin: 1.2rem 0;
}}
.rights {{
  font-size: 0.92rem;
  color: {theme.muted};
  margin-top: 2rem;
}}
span[lang="he"] {{ font-size: 1.05em; }}
""".strip() + "\n"
