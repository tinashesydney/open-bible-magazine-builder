"""Round 2 (v2.3.0): EPUB accessibility, Markdown parity, reproducible builds."""

from __future__ import annotations

import hashlib
import json
import os
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from bible_mag.css import build_css
from bible_mag.cli import main
from bible_mag.export_epub import export_project_to_epub
from bible_mag.export_osf import _passage_identity, export_project_to_osf
from bible_mag.jcs import canonicalize, content_hash
from bible_mag.load import load_project
from bible_mag.markdown_render import render_markdown, wrap_scripts
from bible_mag.renderers import supported_pdf_variants
from bible_mag.themes import NAVY_GOLD
from bible_mag.usfm import usfm_to_markdown
from scripture_verify import compute_content_hash

from helpers import SAMPLE, write_book

XHTML = "http://www.w3.org/1999/xhtml"
PROSE = "The teaching around the quotation is the larger part of the page. " * 20

MARKDOWN = """\
#### Fourth heading

1. First
2. Second

> A quoted line

| Name | Note |
| --- | --- |
| Abram | called |

Psalm line  
break

A footnote lives here.[^1]

[^1]: The note under the line.
"""


def test_epub_is_well_formed_without_bidi_and_with_dpub_roles(tmp_path: Path):
    output = tmp_path / "study.epub"
    export_project_to_epub(load_project(SAMPLE), output)
    with zipfile.ZipFile(output) as archive:
        names = archive.namelist()
        css = archive.read("OEBPS/styles.css").decode("utf-8")
        assert "unicode-bidi" not in css
        assert ".takeaways a" in css
        assert "color: inherit" in css
        assert "text-decoration: underline" in css
        for name in names:
            if name.endswith((".xhtml", ".opf", ".xml")):
                ET.fromstring(archive.read(name))
        opf = archive.read("OEBPS/content.opf").decode("utf-8")
        assert "dcterms:conformsTo" not in opf
        nav = archive.read("OEBPS/nav.xhtml").decode("utf-8")
        assert '<nav epub:type="toc" role="doc-toc" id="toc">' in nav
        assert "aria-labelledby" not in nav.split('epub:type="toc"', 1)[0]
        assert '<nav epub:type="landmarks" hidden="hidden">' in nav
        assert 'epub:type="cover"' in nav
        assert 'epub:type="bodymatter"' in nav
        chapter = archive.read("OEBPS/chapter-01.xhtml").decode("utf-8")
        assert 'epub:type="chapter"' in chapter
        assert 'role="doc-chapter"' in chapter
        assert 'aria-labelledby="chapter-1-title"' in chapter
        assert 'id="chapter-1-title"' in chapter
        assert "<figure" in chapter and 'class="verse"' in chapter
        assert "<blockquote>" in chapter
        assert "<figcaption><cite>" in chapter
        assert 'dir="rtl"' in chapter


def test_takeaways_link_contrast_rule_and_configured_conformance(tmp_path: Path):
    book = write_book(
        tmp_path,
        {"01.md": PROSE + "\n:::verse John 1:1 (KJV)\nIn the beginning was the Word.\n:::\n"},
        conforms_to="http://www.idpf.org/epub/a11y/accessibility-20170105.html#wcag-aa",
    )
    output = tmp_path / "claim.epub"
    export_project_to_epub(load_project(book), output)
    with zipfile.ZipFile(output) as archive:
        opf = archive.read("OEBPS/content.opf").decode("utf-8")
    assert "dcterms:conformsTo" in opf
    assert "wcag-aa" in opf


def test_markdown_parity_for_lists_quotes_tables_headings_and_breaks():
    html = render_markdown(MARKDOWN, xhtml=False)
    xhtml = render_markdown(MARKDOWN, xhtml=True)
    for rendered in (html, xhtml):
        assert "<h4>" in rendered
        assert "<ol>" in rendered
        assert "<blockquote>" in rendered
        assert "<table>" in rendered
        assert "<br" in rendered
        assert "footnote" in rendered
        assert "<script" not in rendered
    ET.fromstring(f"<div>{xhtml}</div>")


def test_hebrew_runs_keep_joiner_and_presentation_forms():
    pointed = wrap_scripts("בָּרַךְ")
    assert pointed.count("<span") == 1
    assert 'dir="rtl"' in pointed
    joined = wrap_scripts("א\u034fב\u200cג\u200dד")
    assert joined.count("<span") == 1
    presentation = wrap_scripts("\ufb1d\u05b4")
    assert presentation.count("<span") == 1
    mixed = wrap_scripts("before א\u200dב after")
    assert mixed.count("<span") == 1
    assert mixed.startswith("before ")


def test_epub_packages_images_and_requires_alt_text(tmp_path: Path):
    image = tmp_path / "chapters" / "altar.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
        b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x00\x03\x00\x01\x00\x05\xfe\x02\xfe\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    book = write_book(
        tmp_path,
        {"01.md": PROSE + "\n\n![Altar of Abram](altar.png)\n"},
    )
    output = tmp_path / "images.epub"
    export_project_to_epub(load_project(book), output)
    with zipfile.ZipFile(output) as archive:
        names = archive.namelist()
        assert any(name.startswith("OEBPS/images/") and name.endswith(".png") for name in names)
        opf = archive.read("OEBPS/content.opf").decode("utf-8")
        assert "image/png" in opf
        chapter = archive.read("OEBPS/chapter-01.xhtml").decode("utf-8")
        assert 'alt="Altar of Abram"' in chapter

    missing_alt = write_book(tmp_path / "empty-alt", {"01.md": PROSE + "\n\n![](altar.png)\n"})
    (tmp_path / "empty-alt" / "chapters" / "altar.png").write_bytes(image.read_bytes())
    code = main(["export", str(missing_alt), "--format", "epub", "-o", str(tmp_path / "bad.epub")])
    assert code != 0


def test_reproducible_epub_pdf_and_osf(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1700000000")
    book = write_book(
        tmp_path,
        {"01.md": PROSE + "\n:::verse John 1:1 (KJV)\nIn the beginning was the Word.\n:::\n"},
    )
    epub_a = tmp_path / "a.epub"
    epub_b = tmp_path / "b.epub"
    osf_a = tmp_path / "a.osf.json"
    osf_b = tmp_path / "b.osf.json"
    pdf_a = tmp_path / "a.pdf"
    pdf_b = tmp_path / "b.pdf"
    assert main(["export", str(book), "--format", "epub", "-o", str(epub_a)]) == 0
    assert main(["export", str(book), "--format", "epub", "-o", str(epub_b)]) == 0
    assert main(["export", str(book), "--format", "osf", "-o", str(osf_a)]) == 0
    assert main(["export", str(book), "--format", "osf", "-o", str(osf_b)]) == 0
    assert main(["build", str(book), "-o", str(pdf_a), "--preset", "a5"]) == 0
    assert main(["build", str(book), "-o", str(pdf_b), "--preset", "a5"]) == 0
    assert _sha(epub_a) == _sha(epub_b)
    assert _sha(osf_a) == _sha(osf_b)
    assert _sha(pdf_a) == _sha(pdf_b)
    study = json.loads(osf_a.read_text(encoding="utf-8"))
    assert study["evidence"]["verified_at"] == "2023-11-14T22:13:20Z"
    with zipfile.ZipFile(epub_a) as archive:
        assert archive.getinfo("OEBPS/content.opf").date_time[:3] == (2023, 11, 14)
        modified = archive.read("OEBPS/content.opf").decode("utf-8")
        assert "2023-11-14T22:13:20Z" in modified
    assert os.environ["SOURCE_DATE_EPOCH"] == "1700000000"


def test_passage_ids_follow_the_reference_and_survive_reorder(tmp_path: Path):
    first = PROSE + "\n:::verse Genesis 12:1-3 (KJV)\nNow the LORD said.\n:::\n"
    second = PROSE + "\n:::verse John 1:1 (KJV)\nIn the beginning was the Word.\n:::\n"
    repeated = PROSE + "\n:::verse Genesis 12:1-3 (KJV)\nNow the LORD said again.\n:::\n"
    book = write_book(tmp_path, {"01.md": first, "02.md": second})
    original = export_project_to_osf(load_project(book), skip_check=True)
    ids = [passage["id"] for passage in original["passages"]]
    assert ids == ["gen-12-1-3", "john-1-1"]
    assert original["passages"][0]["osis"] == "Gen.12.1-Gen.12.3"
    assert original["passages"][0]["book_id"] == "Gen"
    swapped = tmp_path / "book.yaml"
    text = swapped.read_text(encoding="utf-8").replace(
        "chapters/01.md",
        "chapters/02.md",
    )
    # The replacement above rewrites both lines if not careful. Write an explicit order.
    del text
    swapped.write_text(
        swapped.read_text(encoding="utf-8").replace(
            "- chapters/01.md\n- chapters/02.md",
            "- chapters/02.md\n- chapters/01.md",
        ),
        encoding="utf-8",
    )
    reordered = export_project_to_osf(load_project(swapped), skip_check=True)
    assert [passage["id"] for passage in reordered["passages"]] == ["john-1-1", "gen-12-1-3"]
    duplicate = write_book(tmp_path / "dup", {"01.md": first, "02.md": repeated})
    doubled = export_project_to_osf(load_project(duplicate), skip_check=True)
    assert [passage["id"] for passage in doubled["passages"]] == ["gen-12-1-3", "gen-12-1-3-2"]
    assert _passage_identity("Genesis 12:1-3")["slug"] == "gen-12-1-3"


def test_jcs_hash_matches_scripture_verify_and_sorts_like_rfc8785():
    payload = {"b": 1, "a": {"d": "בָּ", "c": ["x", {"z": 2, "y": True}]}, "n": None}
    encoded = canonicalize(payload)
    assert encoded == '{"a":{"c":["x",{"y":true,"z":2}],"d":"בָּ"},"b":1,"n":null}'
    # UTF-16 code-unit order places U+10000 (surrogate D800) before U+E000.
    # Python code-point order would put U+E000 first.
    ordered = canonicalize({"\U00010000": 1, "\ue000": 2})
    assert ordered.index("\U00010000") < ordered.index("\ue000")
    study = export_project_to_osf(load_project(SAMPLE))
    assert study["content_hash"] == content_hash(study)
    assert study["content_hash"] == compute_content_hash(study)
    assert study["content_hash"].startswith("sha256:")


def test_print_presets_mirror_pages_and_record_bleed():
    kdp = build_css(NAVY_GOLD, "Header", "Footer", preset="kdp-6x9")
    ingram = build_css(NAVY_GOLD, "Header", "Footer", preset="ingram-6x9")
    letter = build_css(NAVY_GOLD, "Header", "Footer", preset="letter")
    for css in (kdp, ingram, letter):
        assert "@page :left" in css
        assert "@page :right" in css
        assert "counter(page)" in css
    assert "size: 6in 9in" in kdp
    assert "0.125in outer bleed and 0.25in added height" in kdp
    assert "bleed-top: 0.125in" in kdp
    assert "bleed-right: 0.125in" in kdp
    assert "bleed on three outer edges" in ingram
    assert "size: 8.5in 11in" in letter
    assert "pdf/x-1a" in supported_pdf_variants()
    assert "pdf/x-3" in supported_pdf_variants()
    assert "pdf/x-4" in supported_pdf_variants()


def test_init_flags_write_identity_gitignore_and_workflow(tmp_path: Path):
    target = tmp_path / "fresh"
    code = main(
        [
            "init",
            str(target),
            "--title",
            "Grace Notes",
            "--author",
            "Ada",
            "--translation",
            "KJV",
            "--profile",
            "lockman-nasb",
            "--preset",
            "a5",
            "--ci",
            "github",
        ]
    )
    assert code == 0
    text = (target / "book.yaml").read_text(encoding="utf-8")
    assert "id: grace-notes" in text
    assert "urn:uuid:" in text
    assert "authors:" in text
    assert "- Ada" in text
    assert "license: MIT" in text
    assert "preset: a5" in text
    assert "profile: lockman-nasb" in text
    assert "translation: KJV" in text
    assert (target / ".gitignore").is_file()
    workflow = (target / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "permissions:" in workflow
    assert "bible-mag check book.yaml" in workflow


def test_usfm_import_writes_verse_markdown(tmp_path: Path, capsys):
    source = tmp_path / "psalm.usfm"
    source.write_text(
        "\\id PSA\n\\c 23\n\\q1\n\\v 1 The LORD is my shepherd;\n\\q1\n\\v 2 He maketh me to lie down.\n",
        encoding="utf-8",
    )
    output = tmp_path / "psalm.md"
    assert main(["import", "usfm", str(source), "-o", str(output)]) == 0
    text = output.read_text(encoding="utf-8")
    assert ":::verse Psalm 23:1-2" in text or ":::verse Psalms 23:1-2" in text
    assert "The LORD is my shepherd;" in text
    assert "lie down." in text
    assert text.count(":::") >= 2
    again = usfm_to_markdown(source.read_text(encoding="utf-8"))
    assert "shepherd" in again


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
