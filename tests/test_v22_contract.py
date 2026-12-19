"""Round 1 (v2.2.0) contracts: honest OSF evidence, shared preflight, EPUB links."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from bible_mag.css import build_css
from bible_mag.export_osf import _canonical_strongs, evidence_dimensions
from bible_mag.load import load_project
from bible_mag.preflight import atomic_publish
from bible_mag.render import render_html
from bible_mag.themes import NAVY_GOLD
from bible_mag.cli import main

from helpers import SAMPLE, write_book

PROSE = "The teaching around the quotation is the larger part of the page. " * 40


def _chapter(strongs: str | None, *, term: str = "λόγος", meaning: str = "word") -> str:
    lines = [
        PROSE,
        "",
        ":::verse John 1:1 (KJV)",
        "In the beginning was the Word.",
        ":::",
        "",
        ":::word-card",
        f"term: {term}",
        "transliteration: logos",
    ]
    if strongs is not None:
        lines.append(f"strongs: {strongs}")
    lines.extend([f"meaning: {meaning}", ":::", ""])
    return "\n".join(lines)


def test_fullmatch_does_not_repair_a_malformed_strongs_identifier():
    assert _canonical_strongs("G3056") == "G3056"
    assert _canonical_strongs("H01288") == "H1288"
    assert _canonical_strongs("G3056x") is None
    assert _canonical_strongs("see H1288") is None
    assert _canonical_strongs("") is None


def test_missing_strongs_is_not_replaced_with_h1(tmp_path: Path, capsys):
    book = write_book(tmp_path, {"01.md": _chapter(None)})
    output = tmp_path / "study.osf.json"
    output.write_text('{"strong": "H1"}', encoding="utf-8")
    code = main(["export", str(book), "--format", "osf", "-o", str(output)])
    captured = capsys.readouterr()
    assert code != 0
    assert output.read_text(encoding="utf-8") == '{"strong": "H1"}'
    assert "chapters/01.md:" in captured.err
    assert "no Strong's number" in captured.err
    assert "not replaced with H1" in captured.err


def test_denied_g2717_and_malformed_g3056x_preserve_failure(tmp_path: Path, capsys):
    denied = write_book(tmp_path / "denied", {"01.md": _chapter("G2717")})
    denied_out = tmp_path / "denied" / "study.osf.json"
    assert main(["export", str(denied), "--format", "osf", "-o", str(denied_out)]) == 1
    assert main(
        ["export", str(denied), "--format", "osf", "--allow-failing-evidence", "-o", str(denied_out)]
    ) == 0
    study = json.loads(denied_out.read_text(encoding="utf-8"))
    assert study["evidence"]["dimensions"]["lexical_occurrence"] == "fail"
    assert study["word_studies"][0]["steps"][0]["strong"] == "G2717"
    assert study["evidence"]["findings_summary"]["errors"] >= 1
    assert study["evidence"]["dimensions"]["quotation_match"] == "not_checked"
    assert study["evidence"]["dimensions"]["source_availability"] == "not_checked"

    malformed = write_book(tmp_path / "malformed", {"01.md": _chapter("G3056x")})
    malformed_out = tmp_path / "malformed" / "study.osf.json"
    malformed_out.write_text("KEEP", encoding="utf-8")
    code = main(["export", str(malformed), "--format", "osf", "-o", str(malformed_out)])
    captured = capsys.readouterr()
    assert code != 0
    assert malformed_out.read_text(encoding="utf-8") == "KEEP"
    assert "G3056x" in captured.err
    assert "chapters/01.md:" in captured.err


def test_explicit_license_is_copied_and_not_forced_to_mit(tmp_path: Path):
    book = write_book(tmp_path, {"01.md": _chapter("G3056")}, license="CC-BY-SA-4.0")
    output = tmp_path / "study.osf.json"
    assert main(["export", str(book), "--format", "osf", "-o", str(output)]) == 0
    study = json.loads(output.read_text(encoding="utf-8"))
    assert study["rights"]["license"] == "CC-BY-SA-4.0"
    assert study["word_studies"][0]["steps"][0]["strong"] == "G3056"
    assert study["evidence"]["dimensions"]["lexical_occurrence"] == "pass"


def test_evidence_dimensions_stay_not_checked_until_that_check_runs():
    class _Report:
        verses_ok = True
        words_ok = True
        copyright_notice_present = True
        verifier_findings = [{"code": "SV504", "severity": "warning", "message": "ai"}]

    dims = evidence_dimensions(_Report(), [], lexical_checked=False)
    assert dims["lexical_occurrence"] == "not_checked"
    assert dims["quotation_match"] == "not_checked"
    assert dims["source_availability"] == "not_checked"
    assert dims["permissions_status"] == "warn"
    assert dims["reference_exists"] == "pass"

    failed = evidence_dimensions(
        _Report(),
        [{"code": "SV304", "severity": "error", "message": "denied"}],
        lexical_checked=True,
    )
    assert failed["lexical_occurrence"] == "fail"
    from bible_mag.errors import ProjectError

    with pytest.raises(ProjectError, match="Uncoded diagnostic"):
        evidence_dimensions(
            _Report(),
            [{"code": "", "severity": "error", "message": "Malformed Strong's number 'G3056x'."}],
            lexical_checked=True,
        )
    with pytest.raises(ProjectError, match="empty code"):
        evidence_dimensions(
            _Report(),
            [{"code": None, "severity": "error", "message": "missing code"}],
            lexical_checked=True,
        )


def test_bundled_sample_round_trip_keeps_passages_words_and_both_translations(tmp_path: Path):
    output = tmp_path / "covenant-blessing.osf.json"
    assert main(["export", str(SAMPLE), "--format", "osf", "-o", str(output)]) == 0
    study = json.loads(output.read_text(encoding="utf-8"))
    assert len(study["passages"]) == 6
    assert len(study["word_studies"]) == 7
    strongs = [step["strong"] for study_item in study["word_studies"] for step in study_item["steps"]]
    assert strongs.count("G2127") == 2
    assert set(strongs) == {"H1288", "H1293", "H1471", "H539", "G2127", "H7965"}
    assert "H1" not in strongs
    labels = [source["label"] for source in study["sources"] if source["type"] == "scripture"]
    assert labels == ["ASV", "KJV"]
    assert "license" not in study["rights"]
    dimensions = study["evidence"]["dimensions"]
    assert dimensions["lexical_occurrence"] == "pass"
    assert dimensions["reference_exists"] == "pass"
    assert dimensions["quotation_match"] == "not_checked"
    assert dimensions["source_availability"] == "not_checked"
    assert study["content_hash"].startswith("sha256:")


def test_missing_chapter_fails_all_formats_without_clobbering(tmp_path: Path):
    book = write_book(tmp_path, {"01.md": "A real chapter of teaching prose. " * 30})
    listing = book.read_text(encoding="utf-8").replace(
        "- chapters/01.md",
        "- chapters/01.md\n- chapters/missing.md",
    )
    book.write_text(listing, encoding="utf-8")
    pdf = tmp_path / "out.pdf"
    epub = tmp_path / "out.epub"
    osf = tmp_path / "out.osf.json"
    pdf.write_bytes(b"%PDF-KEEP")
    epub.write_bytes(b"EPUB-KEEP")
    osf.write_text("OSF-KEEP", encoding="utf-8")
    assert main(["build", str(book), "-o", str(pdf)]) != 0
    assert main(["export", str(book), "--format", "epub", "-o", str(epub)]) != 0
    assert main(["export", str(book), "--format", "osf", "-o", str(osf)]) != 0
    assert pdf.read_bytes() == b"%PDF-KEEP"
    assert epub.read_bytes() == b"EPUB-KEEP"
    assert osf.read_text(encoding="utf-8") == "OSF-KEEP"


def test_unclosed_directive_fails_all_formats_without_clobbering(tmp_path: Path):
    book = write_book(tmp_path, {"01.md": ":::verse John 1:1 (KJV)\nIn the beginning was the Word.\n"})
    pdf = tmp_path / "out.pdf"
    epub = tmp_path / "out.epub"
    osf = tmp_path / "out.osf.json"
    pdf.write_bytes(b"%PDF-KEEP")
    epub.write_bytes(b"EPUB-KEEP")
    osf.write_text("OSF-KEEP", encoding="utf-8")
    assert main(["build", str(book), "-o", str(pdf)]) != 0
    assert main(["export", str(book), "--format", "epub", "-o", str(epub)]) != 0
    assert main(["export", str(book), "--format", "osf", "-o", str(osf)]) != 0
    assert pdf.read_bytes() == b"%PDF-KEEP"
    assert epub.read_bytes() == b"EPUB-KEEP"
    assert osf.read_text(encoding="utf-8") == "OSF-KEEP"


def test_atomic_publish_keeps_the_existing_file_when_writing_fails(tmp_path: Path):
    path = tmp_path / "book.pdf"
    path.write_bytes(b"OLD")

    def fail(temporary: Path) -> None:
        temporary.write_bytes(b"NEW")
        raise RuntimeError("renderer failed")

    try:
        atomic_publish(path, fail)
    except RuntimeError as exc:
        assert "renderer failed" in str(exc)
    else:
        raise AssertionError("atomic_publish should surface the writer failure")
    assert path.read_bytes() == b"OLD"
    assert not list(tmp_path.glob(".book.pdf.*.partial"))


def test_epub_resolves_cross_chapter_anchor_and_rejects_a_broken_one(tmp_path: Path):
    book = write_book(
        tmp_path,
        {
            "one.md": "Go [Next](two.md#grace) when the chapter is done.\n",
            "two.md": "## Grace\n\nThe word lands on a person.\n",
        },
    )
    output = tmp_path / "linked.epub"
    assert main(["export", str(book), "--format", "epub", "-o", str(output)]) == 0
    with zipfile.ZipFile(output) as archive:
        first = archive.read("OEBPS/chapter-01.xhtml").decode("utf-8")
        second = archive.read("OEBPS/chapter-02.xhtml").decode("utf-8")
    assert 'href="chapter-02.xhtml#grace"' in first
    assert 'id="grace"' in second

    broken = write_book(
        tmp_path / "broken",
        {
            "one.md": "Go [Next](two.md#missing) now.\n",
            "two.md": "## Grace\n\nHere.\n",
        },
    )
    broken_out = tmp_path / "broken" / "study.epub"
    broken_out.write_bytes(b"KEEP")
    assert main(["export", str(broken), "--format", "epub", "-o", str(broken_out)]) != 0
    assert broken_out.read_bytes() == b"KEEP"


def test_chapter_path_outside_the_book_is_rejected(tmp_path: Path):
    outside = tmp_path / "secret.md"
    outside.write_text("# Secret\n\nDo not read this file.\n", encoding="utf-8")
    project_dir = tmp_path / "book"
    book = write_book(project_dir, {"01.md": "Inside the book and long enough to publish. " * 20})
    listing = book.read_text(encoding="utf-8").replace(
        "- chapters/01.md",
        "- chapters/01.md\n- ../secret.md",
    )
    book.write_text(listing, encoding="utf-8")
    project = load_project(book)
    assert any("escapes the book directory" in error for error in project.structural_errors)
    assert all("Secret" not in chapter.title for chapter in project.chapters)
    joined = "\n".join(block.markdown for chapter in project.chapters for block in chapter.blocks if hasattr(block, "markdown"))
    assert "Do not read" not in joined
    output = project_dir / "book.epub"
    output.write_bytes(b"KEEP")
    assert main(["export", str(book), "--format", "epub", "-o", str(output)]) != 0
    assert output.read_bytes() == b"KEEP"


def test_unsafe_html_is_stripped_from_prose(tmp_path: Path):
    chapter = (
        "Hello <script>alert(1)</script> there.\n\n"
        "<iframe src=\"x\"></iframe>\n\n"
        "<object data=\"x\"></object>\n\n"
        "<link rel=\"stylesheet\" href=\"evil.css\">\n"
    )
    book = write_book(tmp_path, {"01.md": chapter})
    html = render_html(load_project(book)).lower()
    assert "<script" not in html
    assert "<iframe" not in html
    assert "<object" not in html
    assert "evil.css" not in html
    assert "alert(1)" not in html
    assert "hello" in html
    assert "there" in html

    output = tmp_path / "safe.epub"
    assert main(["export", str(book), "--format", "epub", "-o", str(output)]) == 0
    with zipfile.ZipFile(output) as archive:
        xhtml = archive.read("OEBPS/chapter-01.xhtml").decode("utf-8").lower()
    assert "<script" not in xhtml
    assert "evil.css" not in xhtml
    assert "hello" in xhtml


def test_print_css_isolates_bidi_and_avoids_splitting_verse_and_word():
    css = build_css(NAVY_GOLD, "Header", "Footer")
    assert "unicode-bidi: isolate" in css
    assert ".verse,\n.word {\n  break-inside: avoid;\n  page-break-inside: avoid;\n}" in css
    assert 'span[lang="grc"]' in css
