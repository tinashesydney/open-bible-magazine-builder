"""Round 3 (v2.4.0): security, accessibility, performance, and JCS."""

from __future__ import annotations

import hashlib
import os
import socket
import zipfile

import yaml
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from bible_mag import __version__
from bible_mag.cli import main
from bible_mag.compliance import _over_word_percent, assess
from bible_mag.css import build_css, css_string
from bible_mag.errors import ProjectError
from bible_mag.export_epub import export_project_to_epub
from bible_mag.export_osf import EXPLORER_UTF8_LIMIT, export_project_to_osf
from bible_mag.jcs import canonicalize, content_hash
from bible_mag.load import book_resource_status, load_project
from bible_mag.markdown_render import render_markdown
from bible_mag.render import render_html
from bible_mag.renderers import WeasyPrintRenderer, fetch_publication_url
from bible_mag.sanitize import is_safe_image_src, is_safe_link, sanitize_fragment
from bible_mag.sanitize import sanitize_svg
from bible_mag.usfm import import_usfm_file, usfm_to_markdown
from bible_mag.themes import THEMES
from scripture_verify.jcs import canonical_dumps
from scripture_verify.profiles import PROFILES

from helpers import write_book

OPF = "http://www.idpf.org/2007/opf"
XHTML = "http://www.w3.org/1999/xhtml"

_JCS_VECTORS = [
    ("float-32", {"n": 32.0}, '{"n":32}'),
    ("neg-zero", {"n": -0.0}, '{"n":0}'),
    ("tiny-1e-7", {"n": 1e-07}, '{"n":1e-7}'),
    ("large-1e16", {"n": 1e16}, '{"n":10000000000000000}'),
    ("numeric-like-keys", {"2": 1, "10": 2}, '{"10":2,"2":1}'),
    (
        "astral-keys",
        {"a": 3, "\U0001f600": 1, "\uffff": 2},
        '{"a":3,"\U0001f600":1,"\uffff":2}',
    ),
    (
        "bundled-minimal-study",
        {
            "osf_version": "1.0",
            "id": "conformance-minimal",
            "title": "Conformance minimal study",
            "language": "en",
            "sources": [
                {"id": "nasb", "label": "NASB 2020", "type": "scripture", "license": "Permission"}
            ],
            "rights": {
                "scripture_translation": "NASB 2020",
                "publisher_profile": "lockman-nasb",
                "copyright_notice": (
                    "Scripture quotations taken from the NASB. "
                    "Copyright by The Lockman Foundation."
                ),
                "license": "MIT",
            },
            "passages": [
                {
                    "id": "gen-1-1",
                    "reference": "Genesis 1:1",
                    "book": "Genesis",
                    "text": "In the beginning.",
                }
            ],
            "word_studies": [],
            "rabbinic_notes": [],
        },
        (
            '{"id":"conformance-minimal","language":"en","osf_version":"1.0",'
            '"passages":[{"book":"Genesis","id":"gen-1-1","reference":"Genesis 1:1",'
            '"text":"In the beginning."}],"rabbinic_notes":[],'
            '"rights":{"copyright_notice":"Scripture quotations taken from the NASB. '
            'Copyright by The Lockman Foundation.","license":"MIT",'
            '"publisher_profile":"lockman-nasb","scripture_translation":"NASB 2020"},'
            '"sources":[{"id":"nasb","label":"NASB 2020","license":"Permission","type":"scripture"}],'
            '"title":"Conformance minimal study","word_studies":[]}'
        ),
    ),
]


def _channel(value: int) -> float:
    scaled = value / 255
    if scaled <= 0.04045:
        return scaled / 12.92
    return ((scaled + 0.055) / 1.055) ** 2.4


def _luminance(color: str) -> float:
    text = color.removeprefix("#")
    if len(text) == 3:
        text = "".join(char * 2 for char in text)
    red, green, blue = int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    return 0.2126 * _channel(red) + 0.7152 * _channel(green) + 0.0722 * _channel(blue)


def _contrast(foreground: str, background: str) -> float:
    lighter, darker = sorted((_luminance(foreground), _luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def _quote_book(tmp_path: Path, *, scripture_words: int, total_words: int, **fields):
    overhead = 5  # title "Study" plus "John 3 16 KJV"
    prose_words = total_words - scripture_words - overhead
    assert prose_words >= 0
    quote = " ".join(["alpha"] * scripture_words)
    prose = " ".join(["beta"] * prose_words)
    chapter = (
        "---\n"
        "title: Study\n"
        "---\n\n"
        f"{prose}\n\n"
        f":::verse John 3:16 (KJV)\n{quote}\n:::\n"
    )
    return write_book(tmp_path, {"01.md": chapter}, **fields)


@pytest.mark.parametrize("profile_id", sorted(PROFILES))
def test_percent_boundaries_match_scripture_verify(tmp_path: Path, profile_id: str):
    profile = PROFILES[profile_id]
    limit = profile.max_percent
    # One word off a 10_000-word book is 0.01 percentage point.
    at = int(limit * 100)
    cases = {"below": at - 1, "at": at, "above": at + 1}
    for name, scripture_words in cases.items():
        book = _quote_book(tmp_path / name, scripture_words=scripture_words, total_words=10_000)
        report = assess(load_project(book), profile=profile_id)
        raw = report.scripture_words / report.total_words * 100
        if name == "below":
            assert raw < limit
        elif name == "at":
            assert raw == pytest.approx(limit)
        else:
            assert raw > limit
        assert report.words_ok is (not profile.is_over_percent(raw))
        assert report.words_ok is (
            not _over_word_percent(report.scripture_words, report.total_words, limit, profile.percent_operator)
        )
        assert report.to_json()["scripture"]["scripture_percent"] == round(raw, 2)


def test_rounding_does_not_move_a_book_across_the_threshold(tmp_path: Path):
    # 50.004% displays as 50.00 and is over a strict 50% cap.
    over = _quote_book(
        tmp_path / "over",
        scripture_words=50004,
        total_words=100_000,
        scripture={
            "translation": "KJV",
            "verse_limit": 1000,
            "word_percent_limit": 50,
            "copyright_notice": "Scripture quotations marked KJV are from the King James Version.",
        },
    )
    over_report = assess(load_project(over))
    assert round(over_report.scripture_percent, 2) == 50.0
    assert over_report.words_ok is False

    # 24.999% displays as 25.00 and is under a >= 25% cap.
    under = _quote_book(tmp_path / "under", scripture_words=24999, total_words=100_000)
    under_report = assess(load_project(under), profile="crossway-esv-2025")
    assert round(under_report.scripture_percent, 2) == 25.0
    assert under_report.words_ok is True


def test_epub_cover_is_in_the_spine_and_members_stay_inside(tmp_path: Path):
    book = write_book(
        tmp_path,
        {"01.md": "---\ntitle: One\n---\n\n## Grace\n\nSee [next](02.md#peace).\n", "02.md": "---\ntitle: Two\n---\n\n## Peace\n\nHere.\n"},
        language="he",
    )
    output = tmp_path / "study.epub"
    export_project_to_epub(load_project(book), output, skip_check=True)
    with zipfile.ZipFile(output) as archive:
        for name in archive.namelist():
            assert name == "mimetype" or name.startswith(("OEBPS/", "META-INF/"))
            assert ".." not in Path(name).parts
            assert not name.startswith("/")
        package = ET.fromstring(archive.read("OEBPS/content.opf"))
        manifest = {
            item.attrib["id"]: item.attrib["href"]
            for item in package.find(f"{{{OPF}}}manifest")
        }
        spine = [item.attrib for item in package.find(f"{{{OPF}}}spine")]
        assert spine[0]["idref"] == "cover"
        assert spine[0].get("linear") == "no"
        assert spine[1]["idref"] == "nav"
        spine_ids = {item["idref"] for item in spine}
        nav = ET.fromstring(archive.read("OEBPS/nav.xhtml"))
        assert nav.attrib.get("dir") == "rtl"
        for anchor in nav.iter(f"{{{XHTML}}}a"):
            href = anchor.attrib.get("href", "")
            path, _, _fragment = href.partition("#")
            if not path or path.startswith(("http://", "https://", "mailto:")):
                continue
            assert path in manifest.values()
            owner = next(item_id for item_id, item_href in manifest.items() if item_href == path)
            assert owner in spine_ids


def test_identical_epub_bytes_from_two_directories(tmp_path, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    chapter = "---\ntitle: One\n---\n\nA paragraph of teaching about the promise.\n"
    first = write_book(tmp_path / "one", {"01.md": chapter}, subtitle="Same", edition="1", language="en")
    second = write_book(tmp_path / "two", {"01.md": chapter}, subtitle="Same", edition="1", language="en")
    left = tmp_path / "one.epub"
    right = tmp_path / "two.epub"
    export_project_to_epub(load_project(first), left, skip_check=True)
    export_project_to_epub(load_project(second), right, skip_check=True)
    assert left.read_bytes() == right.read_bytes()
    assert hashlib.sha256(left.read_bytes()).hexdigest() == hashlib.sha256(right.read_bytes()).hexdigest()


def test_decomposed_greek_stays_in_one_run():
    import unicodedata

    word = unicodedata.normalize("NFD", "λόγος")
    assert "\u0301" in word
    rendered = render_markdown(word)
    assert f'<span xml:lang="grc" lang="grc" dir="ltr">{word}</span>' in rendered


def test_print_contrast_is_aa_for_every_theme():
    for theme in THEMES.values():
        css = build_css(theme, "Header", "Footer")
        vref = css.split("p.vref {", 1)[1].split("}", 1)[0]
        transliteration = css.split("div.word div.tr {", 1)[1].split("}", 1)[0]
        assert f"color: {theme.ink}" in vref
        assert f"color: {theme.ink}" in transliteration
        assert theme.accent not in vref
        assert theme.accent not in transliteration
        # Verse labels sit on the cream panel. Transliterations sit on white cards.
        assert _contrast(theme.ink, theme.cream) >= 4.5
        assert _contrast(theme.ink, "#FFFFFF") >= 4.5
        assert "border-left: 5px solid " + theme.accent in css


@pytest.mark.parametrize(
    ("name", "value", "canonical"),
    _JCS_VECTORS,
)
def test_rfc8785_vectors(name: str, value: dict, canonical: str):
    assert canonicalize(value) == canonical
    assert canonicalize(value) == canonical_dumps(value)
    assert name


def test_numeric_edges_and_subnormals_match_rfc8785():
    assert canonicalize({"n": 1e-7}) == '{"n":1e-7}'
    assert "9.9999999999999995e-8" not in canonicalize({"n": 1e-7})
    assert canonicalize({"n": 5e-324}) == '{"n":5e-324}'
    study = {
        "osf_version": "1.0",
        "id": "conformance-numeric",
        "title": "Numeric edges",
        "language": "en",
        "sources": [{"id": "nasb", "label": "NASB 2020", "type": "scripture", "license": "Permission"}],
        "rights": {
            "scripture_translation": "NASB 2020",
            "publisher_profile": "lockman-nasb",
            "copyright_notice": "Scripture quotations taken from the NASB. Copyright by The Lockman Foundation.",
            "license": "MIT",
        },
        "passages": [
            {"id": "gen-1-1", "reference": "Genesis 1:1", "book": "Genesis", "text": "In the beginning."}
        ],
        "word_studies": [],
        "rabbinic_notes": [],
        "numbers": {"whole": 32.0, "tiny": 1e-07, "large": 1e16, "negzero": -0.0},
    }
    assert content_hash(study) == "sha256:5de6265fb87b440558a838666286ddcb883d1ac0c58ba111a75a5e65c1e2818a"


@given(st.floats(allow_nan=False, allow_infinity=False, allow_subnormal=True))
@settings(max_examples=80, deadline=None)
def test_random_finite_doubles_match_scripture_verify(value: float):
    assert canonicalize({"n": value}) == canonical_dumps({"n": value})


def test_explorer_compatible_limit(tmp_path: Path, capsys):
    book = write_book(tmp_path, {"01.md": "A short teaching paragraph.\n\n:::verse John 1:1 (KJV)\nIn the beginning.\n:::\n"})
    output = tmp_path / "study.osf.json"
    assert main(["export", str(book), "--format", "osf", "--explorer-compatible", "-o", str(output)]) == 0
    assert output.stat().st_size < EXPLORER_UTF8_LIMIT
    huge = write_book(
        tmp_path / "huge",
        {"01.md": ":::verse John 1:1 (KJV)\n" + ("word " * (EXPLORER_UTF8_LIMIT // 4)) + "\n:::\n"},
    )
    with pytest.raises(ProjectError, match="5000000"):
        export_project_to_osf(load_project(huge), skip_check=True, explorer_compatible=True)
    assert __version__ == "2.5.0"


def test_yaml_caps_and_symlink_escape(tmp_path: Path):
    book = write_book(tmp_path / "ok", {"01.md": "---\n[: \n---\n\nTeaching.\n"})
    project = load_project(book)
    assert any("frontmatter" in error.lower() for error in project.structural_errors)

    huge = tmp_path / "huge"
    huge.mkdir()
    (huge / "book.yaml").write_bytes(b"title: " + b"A" * (64 * 1024))
    with pytest.raises(ProjectError, match="65536"):
        load_project(huge / "book.yaml")

    outside = tmp_path / "secret.md"
    outside.write_text("# Secret\n\nDo not read this file.\n", encoding="utf-8")
    linked = tmp_path / "linked"
    book = write_book(linked, {"01.md": "Inside the book and long enough to publish. " * 20})
    link = linked / "chapters" / "escape.md"
    link.symlink_to(outside)
    listing = book.read_text(encoding="utf-8") + "- chapters/escape.md\n"
    book.write_text(listing, encoding="utf-8")
    project = load_project(book)
    assert any("escapes the book directory" in error for error in project.structural_errors)
    status, resolved = book_resource_status(link, linked)
    assert status == "escape"
    assert resolved is None


def test_svg_drops_active_content_and_external_refs():
    raw = b"""<?xml version="1.0"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">
  <script>alert(1)</script>
  <a href="https://evil.test/x" xlink:href="https://evil.test/y"><text>Hi</text></a>
  <rect onclick="alert(1)" />
  <foreignObject><p>no</p></foreignObject>
</svg>
"""
    cleaned = sanitize_svg(raw).decode("utf-8").lower()
    assert "<script" not in cleaned
    assert "foreignobject" not in cleaned
    assert "onclick" not in cleaned
    assert "https://evil.test" not in cleaned
    assert "alert" not in cleaned
    with pytest.raises(ValueError, match="DTD"):
        sanitize_svg(b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY x "y">]><svg>&x;</svg>')


def test_link_and_image_policies_strip_controls():
    assert is_safe_link("https://example.test/a")
    assert is_safe_link("http://example.test/a")
    assert is_safe_link("mailto:reader@example.test")
    assert is_safe_link("#grace")
    assert is_safe_link("chapters/02.md#peace")
    assert not is_safe_link("java\tscript:alert(1)")
    assert not is_safe_link("file:///etc/passwd")
    assert not is_safe_link("smb://server/share")
    assert not is_safe_link("//server/share")
    assert not is_safe_image_src("https://example.test/a.png")
    assert not is_safe_image_src("java\nscript:alert(1)")
    assert not is_safe_image_src("file:///etc/passwd")
    assert is_safe_image_src("images/fig.png")


@settings(max_examples=20, deadline=None)
@given(
    kind=st.sampled_from(
        [
            "https://evil.test/a.png",
            "http://evil.test/a.png",
            "file:///etc/passwd",
            "ftp://evil.test/a.png",
            "data:text/html,<script>",
        ]
    )
)
def test_fetcher_rejects_remote_and_foreign_reads(kind: str):
    import tempfile

    opened: list[str] = []
    real_open = os.open

    def spy(path, flags, *args, **kwargs):
        text = os.fsdecode(path) if isinstance(path, (str, bytes, os.PathLike)) else ""
        opened.append(text)
        if text == "/etc/passwd" or text.endswith("/etc/passwd"):
            raise AssertionError(text)
        return real_open(path, flags, *args, **kwargs)

    attempts: list[object] = []
    real_connect = socket.socket.connect

    def refuse_connect(self, address):
        attempts.append(address)
        return real_connect(self, address)

    os.open = spy
    socket.socket.connect = refuse_connect
    try:
        with tempfile.TemporaryDirectory() as directory:
            with pytest.raises(ValueError):
                fetch_publication_url(kind, Path(directory))
    finally:
        os.open = real_open
        socket.socket.connect = real_connect
    assert attempts == []
    assert not any(item == "/etc/passwd" or item.endswith("/etc/passwd") for item in opened)


_BREAKOUT = "</style><link rel=attachment href=file:///etc/passwd>"


def test_running_header_cannot_break_out_of_style(tmp_path: Path):
    escaped = css_string(_BREAKOUT)
    assert "</style>" not in escaped
    assert "\\00003c" in escaped
    assert "\\00003e" in escaped
    assert "<" not in escaped and ">" not in escaped
    for fields in (
        {"header": _BREAKOUT},
        {"footer": _BREAKOUT},
        {"title": _BREAKOUT},
        {"series": _BREAKOUT},
    ):
        book = write_book(
            tmp_path / next(iter(fields)),
            {"01.md": "A paragraph of teaching that stays inside the book. " * 5},
            **fields,
        )
        html = render_html(load_project(book))
        assert html.lower().count("</style>") == 1
        style = html.split("<style>", 1)[1].split("</style>", 1)[0]
        assert "</style>" not in style
        assert "<link" not in style
        assert "<" not in style


def test_sanitizer_keeps_text_after_void_tags_and_blocks_disguised_urls():
    kept = sanitize_fragment(
        '<meta http-equiv="refresh" content="0"><p>kept</p>'
        '<link rel="stylesheet" href="file:///etc/passwd"><em>still</em>'
    )
    assert "kept" in kept
    assert "still" in kept
    assert "<meta" not in kept.lower()
    assert "<link" not in kept.lower()
    disguised = sanitize_fragment('<a href="java&#9;script:alert(1)">x</a>')
    assert "javascript" not in disguised.lower()
    assert "alert" not in disguised.lower()
    for href in ("file:///etc/passwd", "smb://server/share", "\\\\server\\share"):
        cleaned = sanitize_fragment(f'<a href="{href}">x</a>')
        assert "href" not in cleaned.lower()
    allowed = sanitize_fragment('<a href="https://example.test/a">x</a><a href="http://example.test/b">y</a>')
    assert "https://example.test/a" in allowed
    assert "http://example.test/b" in allowed


def test_epub_rejects_remote_images(tmp_path: Path):
    book = write_book(
        tmp_path,
        {"01.md": 'See ![beacon](https://evil.test/pixel.png) now.\n'},
    )
    output = tmp_path / "study.epub"
    output.write_bytes(b"KEEP")
    with pytest.raises(ProjectError, match="Remote image"):
        export_project_to_epub(load_project(book), output, skip_check=True)
    assert output.read_bytes() == b"KEEP"


def test_usfm_import_cannot_inject_directives_or_yaml(tmp_path: Path):
    markdown = usfm_to_markdown(
        "\\id [X\n\\c 1\n\\v 1 :::verse Genesis 1:1\n*injected*\n"
    )
    assert 'title: "[X 1"' in markdown
    header = markdown.split("---", 2)[1]
    assert yaml.safe_load(header)["title"] == "[X 1"
    assert "\\:::verse Genesis 1:1" in markdown
    assert "\\*injected\\*" in markdown
    body = markdown.split(":::verse ", 1)[1]
    assert "\n:::verse" not in body.split("\n:::", 1)[0]
    source = tmp_path / "bom.usfm"
    source.write_bytes(
        b"\xef\xbb\xbf\\id GEN\n\\c 1\n\\v 1 In the beginning.\n"
    )
    imported = import_usfm_file(source)
    assert not imported.startswith("\ufeff")
    assert "In the beginning." in imported


def test_yaml_alias_collection_and_overflow_are_chapter_errors(tmp_path: Path):
    listed = tmp_path / "listed"
    book = write_book(listed, {"01.md": "Teaching prose enough to load. " * 5})
    text = book.read_text(encoding="utf-8")
    text = "title: &chain [injected, yaml]\n" + "\n".join(
        line for line in text.splitlines() if not line.startswith("title:")
    )
    book.write_text(text + "\n", encoding="utf-8")
    project = load_project(book)
    assert any("title" in error.lower() for error in project.structural_errors)
    assert all("injected" not in error for error in project.structural_errors)

    numbered = write_book(
        tmp_path / "inf",
        {"01.md": "---\nnumber: .inf\n---\n\nA chapter of teaching prose.\n"},
    )
    project = load_project(numbered)
    assert any("positive integer" in error or "frontmatter" in error.lower() for error in project.structural_errors)


def test_weasyprint_render_makes_no_network_or_passwd_read(tmp_path: Path, monkeypatch):
    opened: list[str] = []
    real_open = os.open

    def spy(path, flags, *args, **kwargs):
        text = os.fsdecode(path) if isinstance(path, (str, bytes, os.PathLike)) else ""
        opened.append(text)
        return real_open(path, flags, *args, **kwargs)

    attempts: list[object] = []

    def refuse_connect(self, address):
        attempts.append(address)
        raise OSError("network blocked")

    monkeypatch.setattr(os, "open", spy)
    monkeypatch.setattr(socket.socket, "connect", refuse_connect)
    html = """<!DOCTYPE html><html><head><style>
      body { background-image: url("https://evil.test/a.png"); }
      p { background-image: url("file:///etc/passwd"); }
    </style></head><body>
      <img src="https://evil.test/b.png" alt="remote">
      <img src="file:///etc/passwd" alt="passwd">
      <p>Local teaching.</p>
    </body></html>"""
    output = tmp_path / "out.pdf"
    WeasyPrintRenderer().render(html, output, base_url=tmp_path)
    assert output.stat().st_size > 0
    assert attempts == []
    assert not any(item == "/etc/passwd" or str(item).endswith("/etc/passwd") for item in opened)
