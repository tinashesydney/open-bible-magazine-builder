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
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

from bible_mag import __version__
from bible_mag.blocks import Graphic, Note, Prose, Takeaways, Verse, WordCards
from bible_mag.errors import ProjectError
from bible_mag.load import Project, book_resource_status
from bible_mag.markdown_render import render_markdown
from bible_mag.preflight import atomic_publish, preflight
from bible_mag.repro import source_stamp, zip_date_time
from bible_mag.sanitize import sanitize_svg, strip_unsafe_html
from bible_mag.themes import NAVY_GOLD, Theme

_MAX_IMAGE_BYTES = 8 * 1024 * 1024

_XHTML_NS = "http://www.w3.org/1999/xhtml"
_EPUB_NS = "http://www.idpf.org/2007/ops"
_OPF_NS = "http://www.idpf.org/2007/opf"
_DC_NS = "http://purl.org/dc/elements/1.1/"
_CONTAINER_NS = "urn:oasis:names:tc:opendocument:xmlns:container"

def _atx_title(line: str) -> str | None:
    """Heading text, or None. Closing hashes are stripped without backtracking."""

    hashes = 0
    while hashes < len(line) and hashes < 6 and line[hashes] == "#":
        hashes += 1
    if hashes == 0:
        return None
    rest = line[hashes:]
    if not rest or not rest[0].isspace():
        return None
    rest = rest.strip()
    if not rest or rest.startswith("#"):
        return None
    end = len(rest)
    while end and rest[end - 1] == "#":
        end -= 1
    while end and rest[end - 1].isspace():
        end -= 1
    title = rest[:end].strip()
    return title or None
_IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
}
_FENCE = re.compile(r"^[ ]{0,3}```")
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


def _unique_heading_id(text: str, used: set[str], cursors: dict[str, int]) -> str:
    """Return a unique heading id, remembering the next suffix for `slug`.

    A chapter that repeats one heading many times used to scan from ``-2``
    on every call. `cursors` stores the next suffix so each repeat is O(1)
    when the suffix is free.
    """

    slug = _slug_heading(text)
    if slug not in used:
        used.add(slug)
        cursors[slug] = 2
        return slug
    number = cursors.get(slug, 2)
    while f"{slug}-{number}" in used:
        number += 1
    ident = f"{slug}-{number}"
    used.add(ident)
    cursors[slug] = number + 1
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
        title = _atx_title(line)
        if title:
            titles.append(title)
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
        cursors: dict[str, int] = {}
        anchor_ids: list[str] = []
        for source in _prose_sources(chapter):
            for title in heading_titles(source):
                anchor_ids.append(_unique_heading_id(title, used, cursors))
        chapters.append(
            _ChapterTarget(
                filename=f"chapter-{index:02d}.xhtml",
                rel=chapter.path.as_posix(),
                title=chapter.title or f"Chapter {index}",
                anchor_ids=anchor_ids,
            )
        )
    return _LinkIndex(chapters)


@dataclass
class _ImageBin:
    """Local Markdown images copied into the EPUB."""

    items: list[tuple[str, str, Path, str]] = field(default_factory=list)
    by_source: dict[str, str] = field(default_factory=dict)
    used_names: set[str] = field(default_factory=set)

    def add(self, source: Path, *, properties: str = "") -> str:
        key = str(source.resolve())
        existing = self.by_source.get(key)
        if existing:
            return existing
        suffix = source.suffix.lower()
        media = _IMAGE_TYPES.get(suffix)
        if media is None:
            raise ProjectError(
                f"Markdown image {source.name!r} uses an unsupported type. "
                "Use png, jpeg, gif, svg, or webp."
            )
        stem = re.sub(r"[^a-z0-9]+", "-", source.stem.lower()).strip("-") or "image"
        filename = f"{stem}{suffix}"
        number = 2
        while filename in self.used_names:
            filename = f"{stem}-{number}{suffix}"
            number += 1
        self.used_names.add(filename)
        href = f"images/{filename}"
        self.items.append((href, media, source, properties))
        self.by_source[key] = href
        return href


def export_project_to_epub(
    project: Project,
    output: Path,
    *,
    profile: str | None = None,
    skip_check: bool = False,
    allow_failing_evidence: bool = False,
) -> Path:
    """Write an EPUB 3 archive for `project`. Returns the output path."""

    chosen_profile = profile or project.book.profile or None
    preflight(
        project,
        profile=chosen_profile,
        skip_check=skip_check,
        allow_failing_evidence=allow_failing_evidence,
    )
    if not project.chapters:
        raise ProjectError("Cannot export EPUB 3: the book has no chapters.")

    output = Path(output)

    def publish(temporary: Path) -> None:
        _write_epub_stream(temporary, project)

    atomic_publish(output, publish)
    return output


def _assert_well_formed(name: str, document: str) -> None:
    """Refuse to pack an XHTML or OPF document that is not XML."""

    if not name.endswith((".xhtml", ".opf", ".xml")):
        return
    try:
        ET.fromstring(document.encode("utf-8"))
    except ET.ParseError as exc:
        raise ProjectError(f"{name} is not well-formed XML: {exc}") from exc


def _write_epub_stream(path: Path, project: Project) -> None:
    """Write the EPUB, streaming each chapter and image into the archive.

    The package document is written after the chapters because their image
    list is known only once each chapter has been rendered. ``mimetype`` is
    still the first entry. ``atomic_publish`` swaps the finished file into
    place, so a failure leaves any previous archive untouched.
    """

    language = project.book.language or "en"
    images = _ImageBin()
    _add_cover_image(project, images)
    index = _link_index(project)
    nav_name = "nav.xhtml"
    cover_name = "cover.xhtml"
    css_name = "styles.css"
    opf_name = "content.opf"
    stamp = zip_date_time()
    listed: list[tuple[str, str]] = []
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        _put(archive, "mimetype", b"application/epub+zip", zipfile.ZIP_STORED, stamp)
        _put(
            archive,
            "META-INF/container.xml",
            _container_document().encode("utf-8"),
            zipfile.ZIP_DEFLATED,
            stamp,
        )
        _put_xml(archive, f"OEBPS/{cover_name}", _cover_document(project, images), stamp)
        _put_xml(archive, f"OEBPS/{css_name}", _stylesheet(project), stamp)
        for number, (chapter, target) in enumerate(zip(project.chapters, index.chapters), start=1):
            document = _chapter_document(
                chapter,
                number,
                language,
                target,
                index,
                images,
                book_root=project.book.root,
            )
            _put_xml(archive, f"OEBPS/{target.filename}", document, stamp)
            listed.append((target.filename, target.title))
        _put_xml(archive, f"OEBPS/{nav_name}", _nav_document(project, listed, images), stamp)
        for href, _media, source, _properties in images.items:
            _put(archive, f"OEBPS/{href}", _read_image(source), zipfile.ZIP_DEFLATED, stamp)
        opf = _package_document(
            project,
            nav_name=nav_name,
            cover_name=cover_name,
            css_name=css_name,
            chapters=listed,
            images=images,
        )
        _put_xml(archive, f"OEBPS/{opf_name}", opf, stamp)


def _put_xml(archive: zipfile.ZipFile, name: str, document: str, stamp: tuple[int, ...]) -> None:
    _assert_well_formed(name, document)
    _put(archive, name, document.encode("utf-8"), zipfile.ZIP_DEFLATED, stamp)


def _put(
    archive: zipfile.ZipFile,
    name: str,
    data: bytes,
    method: int,
    stamp: tuple[int, ...],
) -> None:
    if name != "mimetype" and (name.startswith("/") or ".." in PurePosixPath(name).parts):
        raise ProjectError(f"EPUB member {name!r} is not a relative path inside the archive.")
    info = zipfile.ZipInfo(filename=name, date_time=stamp)
    info.compress_type = method
    info.external_attr = 0o644 << 16
    info.extra = b""
    info.file_size = len(data)
    info.create_system = 0
    info.flag_bits = 0x800 if method == zipfile.ZIP_DEFLATED else 0
    archive.writestr(info, data)


def _read_image(source: Path) -> bytes:
    try:
        size = source.stat().st_size
    except OSError as exc:
        raise ProjectError(f"Could not read image {source}: {exc}") from exc
    if size > _MAX_IMAGE_BYTES:
        raise ProjectError(f"Image {source.name} exceeds the {_MAX_IMAGE_BYTES} byte cap.")
    try:
        data = source.read_bytes()
    except OSError as exc:
        raise ProjectError(f"Could not read image {source}: {exc}") from exc
    if source.suffix.lower() == ".svg":
        try:
            return sanitize_svg(data)
        except ValueError as exc:
            raise ProjectError(f"Image {source.name} is not a safe SVG: {exc}") from exc
    return data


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
    cover_name: str,
    css_name: str,
    chapters: list[tuple[str, str]],
    images: _ImageBin,
) -> str:
    book = project.book
    language = book.language or "en"
    identifier = book.identifier or ("urn:uuid:" + str(_book_uuid(project)))
    modified = source_stamp()
    direction = "rtl" if language.lower().startswith(("he", "ar", "fa")) else "ltr"

    metadata = [
        f'<dc:identifier id="pub-id">{escape(identifier)}</dc:identifier>',
        f"<dc:title>{escape(book.title)}</dc:title>",
        f"<dc:language>{escape(language)}</dc:language>",
        f'<meta property="dcterms:modified">{modified}</meta>',
    ]
    if book.date:
        metadata.append(f"<dc:date>{escape(book.date)}</dc:date>")
    if book.subtitle:
        metadata.append(f"<dc:description>{escape(book.subtitle)}</dc:description>")
    creators = book.authors or ([book.byline] if book.byline else [])
    for creator in creators:
        metadata.append(f"<dc:creator>{escape(creator)}</dc:creator>")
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
    # WCAG conformance is recorded only when book.yaml sets conforms_to.
    if book.conforms_to:
        metadata.append(f'<meta property="dcterms:conformsTo">{escape(book.conforms_to)}</meta>')

    manifest = [
        f'<item id="cover" href="{escape(cover_name)}" media-type="application/xhtml+xml"/>',
        f'<item id="nav" href="{escape(nav_name)}" media-type="application/xhtml+xml" properties="nav"/>',
        f'<item id="css" href="{escape(css_name)}" media-type="text/css"/>',
    ]
    for index, (href, media, _data, properties) in enumerate(images.items, start=1):
        extra = f' properties="{escape(properties)}"' if properties else ""
        manifest.append(
            f'<item id="img-{index:02d}" href="{escape(href)}" media-type="{escape(media)}"{extra}/>'
        )
    spine = ['<itemref idref="cover" linear="no"/>', '<itemref idref="nav"/>']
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
    """UUIDv5 of the book's identity fields.

    The directory that holds the book is not part of the seed, so two copies
    of the same book produce the same identifier. An explicit ``identifier``
    in book.yaml is used by the package document instead of this value.
    """

    book = project.book
    seed = "\n".join((book.title, book.subtitle, book.edition, book.language or "en"))
    return uuid.uuid5(uuid.NAMESPACE_URL, _EPUB_UUID_URL + seed)


def _nav_document(project: Project, chapters: list[tuple[str, str]], images: _ImageBin) -> str:
    book = project.book
    items = "\n".join(
        f"      <li><a href={quoteattr(filename)}>{escape(title)}</a></li>"
        for filename, title in chapters
    )
    credit = book.byline or ", ".join(book.authors)
    header_bits = ['<header class="titlepage">']
    if book.series:
        header_bits.append(f'<p class="series">{escape(book.series)}</p>')
    if book.edition:
        header_bits.append(f'<p class="edition">{escape(book.edition)}</p>')
    header_bits.append(f"<h1>{escape(book.title)}</h1>")
    if book.subtitle:
        header_bits.append(f'<p class="subtitle">{escape(book.subtitle)}</p>')
    if credit:
        header_bits.append(f'<p class="byline">{escape(credit)}</p>')
    header_bits.append("</header>")

    rights_blocks: list[str] = []
    for text in (book.scripture.copyright_notice, book.copyright):
        rendered = prose_to_xhtml(
            text,
            images=images,
            base_dir=book.root,
            book_root=book.root,
        )
        if rendered:
            rights_blocks.append(rendered)
    rights = ""
    if rights_blocks:
        rights = '<section class="rights" epub:type="copyright-page"><h2>Rights</h2>' + "".join(rights_blocks) + "</section>"

    first = chapters[0][0] if chapters else "cover.xhtml"
    # The toc nav deliberately has no aria-labelledby: EPUBCheck reports RSC-005 for it.
    body = (
        "\n".join(header_bits)
        + "\n"
        + '<nav epub:type="toc" role="doc-toc" id="toc">\n'
        + "  <h2>Contents</h2>\n"
        + "  <ol>\n"
        + f"{items}\n"
        + "  </ol>\n"
        + "</nav>\n"
        + '<nav epub:type="landmarks" hidden="hidden">\n'
        + "  <ol>\n"
        + '    <li><a epub:type="cover" href="cover.xhtml">Cover</a></li>\n'
        + '    <li><a epub:type="toc" href="#toc">Table of Contents</a></li>\n'
        + f'    <li><a epub:type="bodymatter" href={quoteattr(first)}>Body Matter</a></li>\n'
        + "  </ol>\n"
        + "</nav>\n"
        + rights
    )
    return _xhtml_document(f"{book.title} — Contents" if book.title else "Contents", book.language, body)


def _cover_document(project: Project, images: _ImageBin) -> str:
    book = project.book
    image = ""
    for href, _media, _data, properties in images.items:
        if properties == "cover-image":
            image = f'<img src={quoteattr(href)} alt={quoteattr(book.title or "Cover")}/>'
            break
    credit = book.byline or ", ".join(book.authors)
    bits = ['<section class="cover" epub:type="cover">']
    if image:
        bits.append(image)
    if book.series:
        bits.append(f'<p class="series">{escape(book.series)}</p>')
    bits.append(f"<h1>{escape(book.title)}</h1>")
    if book.subtitle:
        bits.append(f'<p class="subtitle">{escape(book.subtitle)}</p>')
    if credit:
        bits.append(f'<p class="byline">{escape(credit)}</p>')
    bits.append("</section>")
    return _xhtml_document(book.title or "Cover", book.language, "\n".join(bits))


def _add_cover_image(project: Project, images: _ImageBin) -> None:
    cover = (project.book.cover or "").strip()
    if not cover:
        return
    status, resolved = book_resource_status(Path(cover), project.book.root)
    if status != "ok" or resolved is None:
        raise ProjectError(f"Cover image not found: {cover}")
    images.add(resolved, properties="cover-image")


def _chapter_document(
    chapter,
    index: int,
    language: str,
    target: _ChapterTarget,
    index_map: _LinkIndex,
    images: _ImageBin,
    *,
    book_root: Path,
) -> str:
    chunks: list[str] = []
    anchors = list(target.anchor_ids)
    chapter_path = chapter.path if chapter.path.is_absolute() else book_root / chapter.path

    def resolve_link(href: str) -> str | None:
        return index_map.rewrite(target, href)

    context = _RenderContext(
        anchors=anchors,
        resolve_link=resolve_link,
        images=images,
        base_dir=chapter_path.parent,
        book_root=book_root,
    )

    for block in chapter.blocks:
        rendered = _render_block(block, context)
        if rendered:
            chunks.append(rendered)
    deck = f'<p class="deck">{escape(chapter.deck)}</p>' if chapter.deck else ""
    title = chapter.title or f"Chapter {index}"
    title_id = f"chapter-{index}-title"
    body = (
        f'<section class="chapter" id="chapter-{index}" epub:type="chapter" '
        f'role="doc-chapter" aria-labelledby="{title_id}">\n'
        "<header>\n"
        f'<p class="chapter-number">{chapter.number:02d}</p>\n'
        f'<h1 id="{title_id}">{escape(title)}</h1>\n'
        f"{deck}\n"
        "</header>\n"
        + "\n".join(chunks)
        + "\n</section>"
    )
    if anchors:
        raise ProjectError(
            f"{chapter.path.as_posix()}: {len(anchors)} heading link target(s) were not written into the chapter."
        )
    return _xhtml_document(title, language, body)


@dataclass
class _RenderContext:
    anchors: list[str]
    resolve_link: object
    images: _ImageBin
    base_dir: Path
    book_root: Path


def _render_block(block, context: _RenderContext) -> str:
    if isinstance(block, Prose):
        return prose_to_xhtml(block.markdown, context=context)
    if isinstance(block, Verse):
        return _verse(block, context)
    if isinstance(block, WordCards):
        return _word_cards(block)
    if isinstance(block, Takeaways):
        return _takeaways(block, context)
    if isinstance(block, Note):
        return _note(block, context)
    if isinstance(block, Graphic):
        return _graphic(block)
    return ""


def _verse(block: Verse, context: _RenderContext) -> str:
    label = block.reference
    if block.translation:
        label = f"{label} · {block.translation}"
    body = prose_to_xhtml(block.text, context=context) or f"<p>{escape(block.text)}</p>"
    return (
        '<figure class="verse">'
        f"<blockquote>{body}</blockquote>"
        f"<figcaption><cite>{escape(label)}</cite></figcaption>"
        "</figure>"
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


def _takeaways(block: Takeaways, context: _RenderContext) -> str:
    items = "".join(f"<li>{_inline_xhtml(item, context)}</li>" for item in block.items)
    return (
        '<section class="takeaways">'
        f"<h2>{escape(block.heading)}</h2>"
        f"<ul>{items}</ul>"
        "</section>"
    )


def _note(block: Note, context: _RenderContext) -> str:
    kind = "rabbis" if block.kind == "rabbis" else "teachers"
    source = f'<p class="source">{escape(block.source)}</p>' if block.source else ""
    body = prose_to_xhtml(block.body, context=context)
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


def prose_to_xhtml(
    markdown: str,
    *,
    anchors: list[str] | None = None,
    resolve_link=None,
    context: _RenderContext | None = None,
    images: _ImageBin | None = None,
    base_dir: Path | None = None,
    book_root: Path | None = None,
) -> str:
    """Convert a Markdown fragment with the shared XHTML Markdown configuration."""

    if context is None:
        context = _RenderContext(
            anchors=anchors if anchors is not None else [],
            resolve_link=resolve_link,
            images=images or _ImageBin(),
            base_dir=base_dir or Path(),
            book_root=book_root or base_dir or Path(),
        )
    elif anchors is not None:
        context.anchors = anchors
    _reject_remote_markdown_images(markdown or "")
    rendered = render_markdown(markdown or "", xhtml=True)
    if not rendered.strip():
        return ""
    return _postprocess_fragment(rendered, context)


def _inline_xhtml(text: str, context: _RenderContext) -> str:
    rendered = prose_to_xhtml(text, context=context)
    match = re.fullmatch(r"<p>(.*)</p>", rendered, flags=re.S)
    return match.group(1) if match else rendered


def _postprocess_fragment(fragment: str, context: _RenderContext) -> str:
    try:
        root = ET.fromstring(f"<div>{fragment}</div>")
    except ET.ParseError as exc:
        raise ProjectError(f"Markdown did not become well-formed XHTML: {exc}") from exc
    _rewrite_tree(root, context)
    return _inner_xml(root)


def _rewrite_tree(parent: ET.Element, context: _RenderContext) -> None:
    for child in list(parent):
        _rewrite_tree(child, context)
        if child.tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            if context.anchors:
                child.set("id", context.anchors.pop(0))
            elif not child.get("id"):
                child.set("id", _slug_heading("".join(child.itertext())))
        elif child.tag == "a":
            href = child.get("href") or ""
            if not href:
                _unwrap(parent, child)
                continue
            if href.startswith("#"):
                if not _safe_fragment(href):
                    _unwrap(parent, child)
                continue
            if context.resolve_link is not None and not href.lower().startswith(("http://", "https://", "mailto:")):
                resolved = context.resolve_link(href)
                if resolved:
                    child.set("href", resolved)
                else:
                    _unwrap(parent, child)
            elif not _safe_href(href):
                _unwrap(parent, child)
        elif child.tag == "img":
            _rewrite_image(parent, child, context)


_REMOTE_IMAGE = re.compile(
    r"(?:!\[[^\]]*\]\(\s*|<img\b[^>]*\bsrc\s*=\s*[\"']?\s*)(https?://[^)\"'\s>]+)",
    re.IGNORECASE,
)


def _reject_remote_image(src: str) -> None:
    cleaned = (src or "").strip()
    if cleaned.lower().startswith(("http://", "https://")):
        raise ProjectError(
            f"Remote image {cleaned!r} is not allowed. "
            "EPUB 3 cannot ship an unmanifested network image."
        )


def _reject_remote_markdown_images(markdown: str) -> None:
    match = _REMOTE_IMAGE.search(markdown or "")
    if match:
        _reject_remote_image(match.group(1))


def _rewrite_image(parent: ET.Element, child: ET.Element, context: _RenderContext) -> None:
    src = (child.get("src") or "").strip()
    alt = (child.get("alt") or "").strip()
    if not alt:
        raise ProjectError(
            f"Markdown image {src or '(missing source)'!r} needs non-empty alt text."
        )
    _reject_remote_image(src)
    source = _locate_image(src, context.base_dir, context.book_root)
    child.set("src", context.images.add(source))
    child.set("alt", alt)


def _locate_image(src: str, base_dir: Path, book_root: Path) -> Path:
    raw = Path(src)
    candidates = [raw] if raw.is_absolute() else [base_dir / raw, book_root / raw]
    saw_escape = False
    for candidate in candidates:
        status, resolved = book_resource_status(candidate, book_root)
        if status == "ok" and resolved is not None:
            return resolved
        if status == "escape":
            saw_escape = True
    if saw_escape:
        raise ProjectError(f"Markdown image {src!r} resolves outside the book.")
    raise ProjectError(f"Markdown image {src!r} was not found in the book.")


def _unwrap(parent: ET.Element, child: ET.Element) -> None:
    index = list(parent).index(child)
    text = child.text or ""
    tail = child.tail or ""
    grandchildren = list(child)
    parent.remove(child)
    if text:
        if index == 0:
            parent.text = (parent.text or "") + text
        else:
            previous = parent[index - 1]
            previous.tail = (previous.tail or "") + text
    for offset, grandchild in enumerate(grandchildren):
        parent.insert(index + offset, grandchild)
    if grandchildren:
        grandchildren[-1].tail = (grandchildren[-1].tail or "") + tail
    elif index == 0:
        parent.text = (parent.text or "") + tail
    else:
        previous = parent[index - 1]
        previous.tail = (previous.tail or "") + tail


def _inner_xml(element: ET.Element) -> str:
    parts: list[str] = []
    if element.text:
        parts.append(escape(element.text))
    for child in element:
        parts.append(ET.tostring(child, encoding="unicode", short_empty_elements=True))
        if child.tail:
            parts.append(escape(child.tail))
    return "".join(parts)


def _safe_fragment(url: str) -> bool:
    fragment = url[1:]
    if not fragment or any(char in fragment for char in (' ', '"', "'", "<", ">", "\\")):
        return False
    return True


def _safe_href(url: str) -> bool:
    lowered = url.strip().lower()
    if not lowered or any(char in url for char in (' ', '"', "'", "<", ">", "\\")):
        return False
    if lowered.startswith(("http://", "https://", "mailto:")):
        return True
    if ":" in lowered:
        return False
    return True


def _text_direction(language: str) -> str:
    return "rtl" if (language or "en").lower().startswith(("he", "ar", "fa")) else "ltr"


def _xhtml_document(title: str, language: str, body: str) -> str:
    lang = escape(language or "en")
    direction = _text_direction(language or "en")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<html "
        f'xmlns="{_XHTML_NS}" xmlns:epub="{_EPUB_NS}" '
        f'lang="{lang}" xml:lang="{lang}" dir="{direction}">\n'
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
span[lang="he"] {{
  font-size: 1.05em;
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
.takeaways a {{ color: inherit; text-decoration: underline; }}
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
span[dir="rtl"] {{ text-align: start; }}
""".strip() + "\n"
