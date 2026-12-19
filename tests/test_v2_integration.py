"""v2.0 integration tests: scripture-verify delegation and OSF v1 export."""

from __future__ import annotations

import builtins
import json
from pathlib import Path

import pytest

from bible_mag.cli import main
from bible_mag.compliance import assess
from bible_mag.errors import ProjectError
from bible_mag.export_osf import export_project_to_osf
from bible_mag.load import load_project
from scripture_verify.osf import validate_osf_data

from helpers import SAMPLE, write_book

PROSE = "The teaching around the quotation is the larger part of the page. " * 40


def test_assess_delegates_to_scripture_verify_with_profile():
    report = assess(load_project(SAMPLE), profile="crossway-esv-2025")
    assert report.engine == "scripture-verify"
    assert report.profile == "crossway-esv-2025"
    assert report.verse_limit == 500
    assert report.word_percent_limit == 25.0
    assert report.ok is True
    # scripture-verify 2.2.0 omits SV504. 2.3.0 restores it as a warning.
    # Either result is a pass; an SV504 error is not.
    assert not any("SV504" in item for item in report.errors)
    sv504 = [item for item in report.warnings if "SV504" in item]
    assert all(item.startswith("[SV504]") for item in sv504)


def test_assess_flags_invalid_scripture_reference_via_scripture_verify(tmp_path: Path):
    path = write_book(
        tmp_path,
        {"01.md": PROSE + "\n:::verse John 3:99 (KJV)\nFabricated verse.\n:::\n"},
    )
    report = assess(load_project(path))
    assert report.ok is False
    assert any("SV101" in err for err in report.errors)


def test_clean_fallback_error_when_scripture_verify_missing(monkeypatch):
    real_import = builtins.__import__

    def blocked_import(name, *args, **kwargs):
        if name.startswith("scripture_verify"):
            raise ImportError("No module named 'scripture_verify'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked_import)
    with pytest.raises(ProjectError, match="pip install scripture-verify"):
        assess(load_project(SAMPLE))


def test_export_osf_v1_validates_against_schema_and_hash(tmp_path: Path, capsys):
    out_file = tmp_path / "covenant-blessing.osf.json"
    code = main(["export", str(SAMPLE), "--format", "osf", "-o", str(out_file)])
    assert code == 0
    assert out_file.exists()

    study = json.loads(out_file.read_text(encoding="utf-8"))
    assert study["osf_version"] == "1.0"
    assert study["content_hash"].startswith("sha256:")
    assert len(study["passages"]) == 6
    assert len(study["word_studies"]) >= 1
    assert len(study["rabbinic_notes"]) >= 1

    findings = validate_osf_data(study, verify_hash=True)
    assert not any(f.severity == "error" for f in findings)


def test_export_osf_stdout(capsys):
    code = main(["export", str(SAMPLE), "--format", "osf"])
    assert code == 0
    study = json.loads(capsys.readouterr().out)
    assert study["id"] == "covenant-blessing"
    assert study["evidence"]["verifier"] == "scripture-verify"
