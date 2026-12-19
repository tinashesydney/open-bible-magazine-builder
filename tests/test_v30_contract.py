"""Round 5 (v3.0.0): quotation accounting, scaffolds, Strong's, and permissions."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest
from scripture_verify.cli import main as scripture_verify_main

from bible_mag import __version__
from bible_mag.compliance import assess, explicit_translation_labels
from bible_mag.errors import ComplianceError, ProjectError
from bible_mag.export_osf import _canonical_strongs, _omit_blank_optional_urls, evidence_dimensions, export_project_to_osf
from bible_mag.load import load_project
from bible_mag.markdown_render import wrap_scripts
from bible_mag.preflight import atomic_publish
from bible_mag.render import render_html
from bible_mag.scaffold import init_project
from bible_mag.cli import main
from bible_mag.doctor import _version_in_range

from helpers import ROOT, SAMPLE, write_book

PROSE = "The teaching around the quotation is the larger part of the page. " * 8
JOHN_1_1 = "In the beginning was the Word, and the Word was with God, and the Word was God."
JOHN_1_2 = "The same was in the beginning with God."
EPUBCHECK_SHA256 = "33350c61038e71dfb3d45a76aed04bf5481e6d5500cb780f6e98db8bbd15a28c"


def _policy(**overrides) -> dict:
    scripture = {
        "translation": "KJV",
        "verse_limit": 1000,
        "word_percent_limit": 100,
        "copyright_notice": "Scripture quotations marked KJV are from the King James Version.",
    }
    scripture.update(overrides)
    return scripture


def _quoted_chapter(*, prose_quote: str = "", verse: str | None = JOHN_1_1, reference: str = "John 1:1") -> str:
    parts = [PROSE, ""]
    if prose_quote:
        parts.extend([prose_quote, ""])
    if verse is not None:
        parts.extend([f":::verse {reference} (KJV)", verse, ":::", ""])
    return "\n".join(parts)


def test_package_metadata_is_3_0_0_and_accepts_scripture_verify_3():
    assert __version__ == "3.0.0"
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "3.0.0"' in pyproject
    assert "scripture-verify>=2.5.0,<4.0.0" in pyproject
    assert "setuptools>=78.1.1" in pyproject
    citation = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert 'version: "3.0.0"' in citation
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 3.0.0" in changelog
    assert _version_in_range("2.5.0")
    assert _version_in_range("3.0.0")
    assert _version_in_range("3.4.1")
    assert not _version_in_range("2.4.9")
    assert not _version_in_range("4.0.0")
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "scripture-verify>=2.5.0,<4.0.0" in workflow
    assert EPUBCHECK_SHA256 in workflow
    assert "sha256sum -c -" in workflow
    assert "persist-credentials: false" in workflow
    assert "0f5b9324629606a9fec6e2a20cd8514b2bc57f96" in workflow


def test_prose_quotations_count_toward_the_verse_limit(tmp_path: Path):
    both = write_book(
        tmp_path / "both",
        {
            "01.md": _quoted_chapter(
                prose_quote=f'As John continues, the next sentence is also quoted: "{JOHN_1_2}" (John 1:2)',
            )
        },
        scripture=_policy(verse_limit=1),
    )
    report = assess(load_project(both))
    assert report.verse_count == 2
    assert report.scripture_words == 25
    assert not report.verses_ok
    assert not report.ok

    only_prose = write_book(
        tmp_path / "prose",
        {"01.md": _quoted_chapter(prose_quote=f'"{JOHN_1_2}" (John 1:2)', verse=None)},
        scripture=_policy(verse_limit=1),
    )
    only_block = write_book(
        tmp_path / "block",
        {"01.md": _quoted_chapter(verse=JOHN_1_2, reference="John 1:2")},
        scripture=_policy(verse_limit=1),
    )
    prose_report = assess(load_project(only_prose))
    block_report = assess(load_project(only_block))
    assert prose_report.verse_count == block_report.verse_count == 1
    assert prose_report.verses_ok and block_report.verses_ok

    repeated = write_book(
        tmp_path / "twice",
        {
            "01.md": _quoted_chapter()
            + "\n"
            + _quoted_chapter(verse=JOHN_1_1, reference="John 1:1")
        },
        scripture=_policy(verse_limit=1),
    )
    assert assess(load_project(repeated)).verse_count == 2


def test_unrecognized_structured_references_cannot_pass(tmp_path: Path):
    for reference in ("Genessis 1:1", "1:1"):
        book = write_book(
            tmp_path / reference.replace(" ", "-").replace(":", ""),
            {"01.md": _quoted_chapter(reference=reference)},
            scripture=_policy(),
        )
        report = assess(load_project(book))
        assert report.verse_count == 0
        assert any(reference in error and "chapters/01.md:" in error for error in report.errors)
        assert report.dimensions["reference_exists"] == "fail"
        assert not report.allows_publication()
        output = book.parent / "study.osf.json"
        assert main(["export", str(book), "--format", "osf", "-o", str(output)]) == 1
        assert not output.exists()
        allowed = book.parent / "allowed.osf.json"
        assert main(
            ["export", str(book), "--format", "osf", "--allow-failing-evidence", "-o", str(allowed)]
        ) == 0
        study = json.loads(allowed.read_text(encoding="utf-8"))
        assert study["evidence"]["dimensions"]["reference_exists"] == "fail"

    compound = write_book(
        tmp_path / "compound",
        {"01.md": _quoted_chapter(reference="Genesis 12:1-3; 15:6", verse="A short quotation of the promise.")},
        scripture=_policy(),
    )
    compound_report = assess(load_project(compound))
    assert compound_report.verse_count == 4
    assert compound_report.dimensions["reference_exists"] == "pass"
    assert not any("Could not parse" in error for error in compound_report.errors)


def test_mixed_prose_translation_is_attributed(tmp_path: Path):
    book = write_book(
        tmp_path,
        {
            "01.md": _quoted_chapter(
                prose_quote=f'John 3:16 (NIV) "{JOHN_1_2}"',
            )
        },
        scripture=_policy(),
    )
    report = assess(load_project(book))
    assert "NIV" in report.translations
    assert "KJV" in report.translations
    study = export_project_to_osf(load_project(book))
    labels = [source["label"] for source in study["sources"] if source["type"] == "scripture"]
    assert labels == ["KJV", "NIV"]
    assert explicit_translation_labels("A sentence with no citation (NIV).") == []


def test_unfinished_scaffolds_cannot_publish(tmp_path: Path):
    for translation in ("NASB", "WEB", "NIV"):
        directory = tmp_path / translation
        book = init_project(directory, translation=translation, profile="lockman-nasb")
        text = book.read_text(encoding="utf-8")
        assert "does not assert permission" in text
        assert "public domain" not in text.lower()
        assert "included under the permission terms" not in text
        chapter = (directory / "chapters" / "01-the-opening.md").read_text(encoding="utf-8")
        assert "Replace this sentence" not in chapter
        assert ":::verse" in chapter
        project = load_project(book)
        assert project.structural_errors
        assert any("no quotation text" in error for error in project.structural_errors)
        assert main(["check", str(book)]) == 1
        assert main(["export", str(book), "--format", "osf", "-o", str(directory / "out.osf.json")]) == 1
        assert main(["export", str(book), "--format", "epub", "-o", str(directory / "out.epub")]) == 1
        assert main(["build", str(book), "-o", str(directory / "out.pdf"), "--skip-check", "--allow-failing-evidence"]) == 1
        with pytest.raises(ComplianceError):
            export_project_to_osf(project, skip_check=True, allow_failing_evidence=True)


def test_default_kjv_scaffold_passes_independent_verification(tmp_path: Path):
    book = init_project(tmp_path / "sample")
    chapter = (tmp_path / "sample" / "chapters" / "01-the-opening.md").read_text(encoding="utf-8")
    assert "In the beginning was the Word" in chapter
    assert "meaning: word" in chapter
    assert ":::rabbis" not in (tmp_path / "sample" / "chapters").joinpath("02-a-word-to-keep.md").read_text(encoding="utf-8")
    assert main(["check", str(book)]) == 0
    output = tmp_path / "sample.osf.json"
    assert main(["export", str(book), "--format", "osf", "-o", str(output)]) == 0
    study = json.loads(output.read_text(encoding="utf-8"))
    assert study["rabbinic_notes"] == []
    assert study["evidence"]["dimensions"]["lexical_occurrence"] == "pass"
    assert study["evidence"]["dimensions"]["reference_exists"] == "pass"
    assert scripture_verify_main(["osf", "validate", str(output), "--verify-hash", "--strict"]) == 0
    assert scripture_verify_main(["osf", "verify", str(output), "--offline", "--strict"]) == 0


def test_sample_book_survives_offline_verification(tmp_path: Path):
    output = tmp_path / "sample.osf.json"
    assert main(["export", str(SAMPLE), "--format", "osf", "-o", str(output)]) == 0
    study = json.loads(output.read_text(encoding="utf-8"))
    assert study["rabbinic_notes"] == []
    assert study["passages"]
    assert scripture_verify_main(["osf", "validate", str(output), "--verify-hash", "--strict"]) == 0
    assert scripture_verify_main(["osf", "verify", str(output), "--offline", "--strict"]) == 0


def test_strongs_commands_agree_on_malformed_cards(tmp_path: Path):
    assert _canonical_strongs("G27 17") is None
    assert _canonical_strongs("G999999") is None
    assert _canonical_strongs("G100000") is None
    assert _canonical_strongs("G2717") == "G2717"
    assert _canonical_strongs("H01288") == "H1288"

    for strongs in ("G27 17", "G999999", ""):
        label = strongs or "empty"
        book = write_book(tmp_path / label, {"01.md": _card_chapter(strongs)})
        assert main(["check", str(book)]) == 1
        output = book.parent / "study.osf.json"
        output.write_text("KEEP", encoding="utf-8")
        assert main(["export", str(book), "--format", "osf", "-o", str(output)]) != 0
        assert output.read_text(encoding="utf-8") == "KEEP"
        assert main(
            ["export", str(book), "--format", "osf", "--allow-failing-evidence", "-o", str(output)]
        ) != 0
        assert output.read_text(encoding="utf-8") == "KEEP"

    gloss = write_book(tmp_path / "gloss", {"01.md": _card_chapter("H1293", meaning="blessing, present, gift")})
    report = assess(load_project(gloss))
    assert any("SV302" in warning for warning in report.warnings)
    assert report.dimensions["lexical_occurrence"] == "warn"
    assert report.ok
    exported = export_project_to_osf(load_project(gloss))
    assert exported["word_studies"][0]["steps"][0]["gloss"] == "blessing, present, gift"
    assert exported["evidence"]["dimensions"]["lexical_occurrence"] == "warn"
    denied = write_book(tmp_path / "denied", {"01.md": _card_chapter("G2717")})
    denied_out = tmp_path / "denied.osf.json"
    assert main(["export", str(denied), "--format", "osf", "--allow-failing-evidence", "-o", str(denied_out)]) == 0
    denied_study = json.loads(denied_out.read_text(encoding="utf-8"))
    assert denied_study["evidence"]["dimensions"]["lexical_occurrence"] == "fail"
    summary = denied_study["evidence"]["findings_summary"]
    assert summary["errors"] == 1
    assert summary["warnings"] == 0


def test_empty_diagnostic_code_is_not_a_lexical_failure():
    class _Report:
        verses_ok = True
        words_ok = True
        copyright_notice_present = True
        verifier_findings = []

    for code in ("", None, "NOT-A-CODE"):
        with pytest.raises(ProjectError, match="Uncoded diagnostic"):
            evidence_dimensions(
                _Report(),
                [{"code": code, "severity": "error", "message": "wrapper"}],
                lexical_checked=True,
            )


def test_atomic_publish_keeps_private_modes(tmp_path: Path):
    previous = os.umask(0o077)
    try:
        private = tmp_path / "secret.pdf"
        private.write_bytes(b"OLD")
        private.chmod(0o600)
        atomic_publish(private, lambda path: path.write_bytes(b"NEW"))
        assert private.read_bytes() == b"NEW"
        assert stat.S_IMODE(private.stat().st_mode) == 0o600
        created = tmp_path / "created.pdf"
        atomic_publish(created, lambda path: path.write_bytes(b"X"))
        assert stat.S_IMODE(created.stat().st_mode) == 0o600

        def fail(path: Path) -> None:
            path.write_bytes(b"BROKEN")
            raise RuntimeError("renderer failed")

        try:
            atomic_publish(private, fail)
        except RuntimeError:
            pass
        else:
            raise AssertionError("failed publish should surface the writer error")
        assert private.read_bytes() == b"NEW"
        assert stat.S_IMODE(private.stat().st_mode) == 0o600
    finally:
        os.umask(previous)

    previous = os.umask(0o022)
    try:
        fresh = tmp_path / "fresh.pdf"
        atomic_publish(fresh, lambda path: path.write_bytes(b"Y"))
        assert stat.S_IMODE(fresh.stat().st_mode) == 0o644
        held = tmp_path / "held.pdf"
        held.write_bytes(b"OLD")
        held.chmod(0o600)
        atomic_publish(held, lambda path: path.write_bytes(b"Z"))
        assert stat.S_IMODE(held.stat().st_mode) == 0o600
    finally:
        os.umask(previous)


def test_blank_optional_urls_are_omitted_and_hebrew_marks_round_trip(tmp_path: Path):
    cleaned = _omit_blank_optional_urls(
        {
            "id": "ap1",
            "source_url": "",
            "url": "   ",
            "license_url": "https://example.com/license",
            "nested": [{"source_url": ""}],
        }
    )
    assert "source_url" not in cleaned
    assert "url" not in cleaned
    assert cleaned["license_url"] == "https://example.com/license"
    assert cleaned["nested"] == [{}]
    hebrew = "\u05d1\u05b8\u034f\u05bd"
    from bible_mag.export_osf import _nfc_tree

    assert _nfc_tree(hebrew) == hebrew
    wrapped = wrap_scripts(hebrew)
    assert "\u034f" in wrapped
    assert 'lang="he"' in wrapped and 'dir="rtl"' in wrapped
    html = render_html(
        load_project(
            write_book(
                tmp_path / "rabbi",
                {
                    "01.md": PROSE
                    + "\n:::verse John 1:1 (KJV)\nIn the beginning.\n:::\n"
                    + ":::rabbis\nsource: Shabbat 31a\nA real citation shape.\n:::\n"
                },
            )
        )
    )
    assert 'class="rabbi"' in html


def _card_chapter(strongs: str, *, meaning: str = "word") -> str:
    lines = [
        PROSE,
        "",
        ":::verse John 1:1 (KJV)",
        "In the beginning was the Word.",
        ":::",
        "",
        ":::word-card",
        "term: λόγος",
        "transliteration: logos",
    ]
    if strongs != "":
        lines.append(f"strongs: {strongs}")
    lines.extend([f"meaning: {meaning}", ":::", ""])
    return "\n".join(lines)
