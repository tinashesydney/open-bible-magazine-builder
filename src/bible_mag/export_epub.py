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
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from xml.sax.saxutils import escape, quoteattr

from bible_mag import __version__
from bible_mag.blocks import Graphic, Note, Prose, Takeaways, Verse, WordCards
from bible_mag.errors import ProjectError
from bible_mag.load import Project
from bible_mag.preflight import atomic_publish, preflight
from bible_mag.sanitize import strip_unsafe_html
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
_FENCE = re.compile(r"^[ ]{0,3}```")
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


@dataclass
class _ChapterTarget:
    filename: str
    rel: str
    title: str
    anchor_ids: list[str] = field(default_factory=list)

    @property
    def anchors(self) -> set[str]:
        return set(self.anchor_ids)


@dataclass
class _LinkIndex:
    chapters: list[_ChapterTarget]

    def __post_init__(self) -> None:
        self.by_rel = {chapter.rel: chapter for chapter in self.chapters}

    def rewrite(self, current: _ChapterTarget, href: str) -> str | None:
        """Return an EPUB href, None to leave the token as text, or raise."""

        stripped = href.strip()
        lowered = stripped.lower()
        if lowered.startswith(("http://", "https://", "mailto:")):
            return stripped if _safe_href(stripped) else None
        if re.match(r"^[a-z][a-z0-9+.-]*:", lowered):
            return None
        if any(char in stripped for char in (' ', '"', "'", "<", ">", "\\")):
            raise ProjectError(
                f"{current.rel}: internal link {href!r} contains characters that are not allowed in a target."
            )
        path_part, _, fragment = stripped.partition("#")
        fragment = fragment.strip()
        if any(sep in fragment for sep in ("#", "?", "/")):
            raise ProjectError(f"{current.rel}: internal link {href!r} is not a chapter heading.")
        target = current if path_part in {"", ".", current.filename} else self.lookup(current, path_part)
        if target is None:
            raise ProjectError(
                f"{current.rel}: internal link {href!r} does not match a chapter in this book."
            )
        if fragment and fragment not in target.anchors:
            raise ProjectError(
                f"{current.rel}: internal link {href!r} has no heading {fragment!r} in {target.rel}."
            )
        if fragment:
            return f"{target.filename}#{fragment}"
        return target.filename

    def lookup(self, current: _ChapterTarget, path_part: str) -> _ChapterTarget | None:
        raw = path_part.split("?", 1)[0].split("#", 1)[0]
        if not raw:
            return current
        current_dir = PurePosixPath(current.rel).parent
        relative = _posix_norm(PurePosixPath(current_dir, raw))
        if relative in self.by_rel:
            return self.by_rel[relative]
        rooted = _posix_norm(PurePosixPath(raw))
        if rooted in self.by_rel:
            return self.by_rel[rooted]
        name = PurePosixPath(raw).name
        matches = [
            chapter
            for chapter in self.chapters
            if PurePosixPath(chapter.rel).name == name or chapter.filename == name
        ]
        if len(matches) == 1:
            return matches[0]
        return None


def _posix_norm(path: PurePosixPath) -> str:
    parts: list[str] = []
    for part in path.parts:
        if part in {"", "."}:
            continue
        if part == "..":
            if parts:
                parts.pop()
            else:
                parts.append("..")
            continue
        parts.append(part)
    return "/".join(parts)


def _slug_heading(text: str) -> str:
    folded = text.replace("’", "'").replace("'", "")
    slug = re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")
    return slug or "section"


def _unique_heading_id(text: str, used: set[str]) -> str:
    slug = _slug_heading(text)
    if slug not in used:
        used.add(slug)
        return slug
    number = 2
    while f"{slug}-{number}" in used:
        number += 1
    ident = f"{slug}-{number}"
    used.add(ident)
    return ident


def heading_titles(markdown: str) -> list[str]:
    """Return heading texts in the order `prose_to_xhtml` will emit them."""

    titles: list[str] = []
    in_code = False
    for line in strip_unsafe_html(markdown or "").splitlines():
        if _FENCE.match(line):
            in_code = not in_code
            continue
        if in_code:
            continue
        match = _HEADING.match(line)
        if match:
            titles.append(match.group(2).strip())
    return titles


def _prose_sources(chapter) -> list[str]:
    sources: list[str] = []
    for block in chapter.blocks:
        if isinstance(block, Prose):
            sources.append(block.markdown)
        elif isinstance(block, Verse):
            sources.append(block.text)
        elif isinstance(block, Note):
            sources.append(block.body)
    return sources


def _link_index(project: Project) -> _LinkIndex:
    chapters: list[_ChapterTarget] = []
    for index, chapter in enumerate(project.chapters, start=1):
        used: set[str] = set()
        anchor_ids: list[str] = []
        for source in _prose_sources(chapter):
            for title in heading_titles(source):
                anchor_ids.append(_unique_heading_id(title, used))
        chapters.append(
            _ChapterTarget(
                filename=f"chapter-{index:02d}.xhtml",
                rel=chapter.path.as_posix(),
                title=chapter.title or f"Chapter {index}",
                anchor_ids=anchor_ids,
            )
        )
    return _LinkIndex(chapters)


def export_project_to_epub(
    project: Project,
    output: Path,
    *,
    profile: str | None = None,
    skip_check: bool = False,
) -> Path:
    """Write an EPUB 3 archive for `project`. Returns the output path."""

    preflight(project, profile=profile, skip_check=skip_check)
    if not project.chapters:
        raise ProjectError("Cannot export EPUB 3: the book has no chapters.")

    output = Path(output)
    language = project.book.language or "en"
    index = _link_index(project)
    chapters: list[tuple[str, str, str]] = []
    for number, (chapter, target) in enumerate(zip(project.chapters, index.chapters), start=1):
        chapters.append(
            (
                target.filename,
                target.title,
                _chapter_document(chapter, number, language, target, index),
            )
        )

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

    entries = [
        ("mimetype", b"application/epub+zip", zipfile.ZIP_STORED),
        ("META-INF/container.xml", _container_document().encode("utf-8"), zipfile.ZIP_DEFLATED),
        (f"OEBPS/{opf_name}", opf, zipfile.ZIP_DEFLATED),
        *[(name, data, zipfile.ZIP_DEFLATED) for name, data in files],
    ]
    atomic_publish(output, lambda temporary: _write_epub(temporary, entries))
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
    metadata.extend(
        [
            '<meta property="schema:accessMode">textual</meta>',
            '<meta property="schema:accessModeSufficient">textual</meta>',
            '<meta property="schema:accessibilityFeature">structuralNavigation</meta>',
            '<meta property="schema:accessibilityFeature">tableOfContents</meta>',
            '<meta property="schema:accessibilityFeature">readingOrder</meta>',
            '<meta property="schema:accessibilityHazard">none</meta>',
            (
                '<meta property="schema:accessibilitySummary">'
                "Structured textual study with a table of contents, reading order, and chapter navigation."
                "</meta>"
            ),
        ]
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


def _chapter_document(chapter, index: int, language: str, target: _ChapterTarget, index_map: _LinkIndex) -> str:
    chunks: list[str] = []
    anchors = list(target.anchor_ids)

    def resolve_link(href: str) -> str | None:
        return index_map.rewrite(target, href)

    for block in chapter.blocks:
        rendered = _render_block(block, anchors=anchors, resolve_link=resolve_link)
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


def _render_block(block, *, anchors: list[str], resolve_link) -> str:
    if isinstance(block, Prose):
        return prose_to_xhtml(block.markdown, anchors=anchors, resolve_link=resolve_link)
    if isinstance(block, Verse):
        return _verse(block, anchors=anchors, resolve_link=resolve_link)
    if isinstance(block, WordCards):
        return _word_cards(block)
    if isinstance(block, Takeaways):
        return _takeaways(block, resolve_link=resolve_link)
    if isinstance(block, Note):
        return _note(block, anchors=anchors, resolve_link=resolve_link)
    if isinstance(block, Graphic):
        return _graphic(block)
    return ""


def _verse(block: Verse, *, anchors: list[str], resolve_link) -> str:
    label = block.reference
    if block.translation:
        label = f"{label} · {block.translation}"
    body = prose_to_xhtml(block.text, anchors=anchors, resolve_link=resolve_link) or (
        f"<p>{inline(block.text, resolve_link=resolve_link)}</p>"
    )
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
        html_lang = "grc" if lang == "el" else lang
        direction = "rtl" if lang == "he" else "ltr"
        translit = f'<p class="tr">{escape(card.transliteration)}</p>' if card.transliteration else ""
        strongs = f'<p class="st">{escape(card.strongs)}</p>' if card.strongs else ""
        cards.append(
            '<article class="word">'
            f'<p class="orig" xml:lang="{html_lang}" lang="{html_lang}" dir="{direction}">{escape(card.term)}</p>'
            f"{translit}{strongs}"
            f'<p class="mn">{escape(card.meaning)}</p>'
            "</article>"
        )
    return f'<section class="words">{"".join(cards)}</section>'


def _takeaways(block: Takeaways, *, resolve_link) -> str:
    items = "".join(f"<li>{inline(item, resolve_link=resolve_link)}</li>" for item in block.items)
    return (
        '<section class="takeaways">'
        f"<h2>{escape(block.heading)}</h2>"
        f"<ul>{items}</ul>"
        "</section>"
    )


def _note(block: Note, *, anchors: list[str], resolve_link) -> str:
    kind = "rabbis" if block.kind == "rabbis" else "teachers"
    source = f'<p class="source">{escape(block.source)}</p>' if block.source else ""
    body = prose_to_xhtml(block.body, anchors=anchors, resolve_link=resolve_link)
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


def prose_to_xhtml(markdown: str, *, anchors: list[str] | None = None, resolve_link=None) -> str:
    """Convert a Markdown fragment to a well-formed XHTML fragment."""

    markdown = strip_unsafe_html(markdown or "")
    if not markdown.strip():
        return ""
    parts: list[str] = []
    paragraph: list[str] = []
    bullets: list[str] = []
    in_code = False

    def flush_paragraph() -> None:
        if paragraph:
            parts.append(f"<p>{inline(' '.join(paragraph), resolve_link=resolve_link)}</p>")
            paragraph.clear()

    def flush_bullets() -> None:
        if bullets:
            items = "".join(f"<li>{inline(item, resolve_link=resolve_link)}</li>" for item in bullets)
            parts.append(f"<ul>{items}</ul>")
            bullets.clear()

    for line in markdown.splitlines():
        if _FENCE.match(line):
            flush_paragraph()
            flush_bullets()
            in_code = not in_code
            continue
        heading = None if in_code else _HEADING.match(line)
        bullet = None if in_code else _BULLET.match(line)
        if heading:
            flush_paragraph()
            flush_bullets()
            level = len(heading.group(1))
            tag = "h3" if level >= 3 else "h2"
            title = heading.group(2).strip()
            if anchors is not None:
                if not anchors:
                    raise ProjectError(f"Heading {title!r} has no precomputed identifier.")
                ident = anchors.pop(0)
            else:
                ident = _slug_heading(title)
            parts.append(f'<{tag} id="{escape(ident)}">{inline(title, resolve_link=resolve_link)}</{tag}>')
        elif bullet:
            flush_paragraph()
            bullets.append(bullet.group(1).strip())
        elif not line.strip():
            flush_paragraph()
            flush_bullets()
        else:
            flush_bullets()
            paragraph.append(strip_unsafe_html(line).strip())
    flush_paragraph()
    flush_bullets()
    return "\n".join(parts)


def inline(text: str, *, resolve_link=None) -> str:
    """Escape text and render a small inline Markdown subset as XHTML."""

    text = strip_unsafe_html(text or "")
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
            resolved = resolve_link(href) if resolve_link is not None else (href if _safe_href(href) else None)
            if resolved:
                pieces.append(f"<a href={quoteattr(resolved)}>{_scripts(escape(label))}</a>")
            else:
                pieces.append(_scripts(escape(token)))
        else:
            pieces.append(f"<em>{_scripts(escape(token[1:-1]))}</em>")
        cursor = match.end()
    pieces.append(_scripts(escape(text[cursor:])))
    return "".join(pieces)


def _scripts(escaped: str) -> str:
    escaped = _HEBREW.sub(
        lambda match: f'<span xml:lang="he" lang="he" dir="rtl">{match.group(0)}</span>',
        escaped,
    )
    return _GREEK.sub(
        lambda match: f'<span xml:lang="grc" lang="grc">{match.group(0)}</span>',
        escaped,
    )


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
[dir="rtl"],
span[lang="he"],
span[lang="grc"] {{
  unicode-bidi: isolate;
}}
.verse,
.word {{
  break-inside: avoid;
  page-break-inside: avoid;
}}
.verse {{
  background: {theme.cream};
  border-left: 4px solid {theme.accent};
  padding: 0.8rem 1rem;
  margin: 1.2rem 0;
  break-inside: avoid;
  page-break-inside: avoid;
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
  break-inside: avoid;
  page-break-inside: avoid;
}}
.orig {{
  font-size: 1.45rem;
  color: {theme.ink};
  margin: 0;
}}
.orig[dir="rtl"] {{ text-align: right; unicode-bidi: isolate; }}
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
span[lang="he"] {{ font-size: 1.05em; unicode-bidi: isolate; }}
span[lang="grc"] {{ unicode-bidi: isolate; }}
""".strip() + "\n"
