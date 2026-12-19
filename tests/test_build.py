from pypdf import PdfReader

from bible_mag.cli import main
from bible_mag.errors import ComplianceError
from bible_mag.build import build_pdf

from helpers import SAMPLE, write_book

PROSE = "A paragraph of original teaching sits beside a short quotation. " * 25


def test_sample_pdf_builds(tmp_path):
    output = tmp_path / "covenant-blessing.pdf"
    report = build_pdf(SAMPLE, output)
    assert report.ok
    data = output.read_bytes()
    assert data.startswith(b"%PDF")
    reader = PdfReader(output)
    assert len(reader.pages) >= 6
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Covenant Blessing" in text
    assert "Genesis 12" in text
    assert "berakhah" in text.lower()


def test_build_refuses_a_noncompliant_book(tmp_path):
    book = write_book(
        tmp_path,
        {"01.md": ":::verse John 1:1-5 (KJV)\nIn the beginning was the Word.\n:::\n"},
        scripture={
            "translation": "KJV",
            "verse_limit": 1,
            "word_percent_limit": 100,
            "copyright_notice": "Scripture quotations marked KJV are from the King James Version.",
        },
    )
    output = tmp_path / "nope.pdf"
    try:
        build_pdf(book, output)
    except ComplianceError as exc:
        assert exc.report.ok is False
    else:
        raise AssertionError("expected the build to fail compliance")
    assert not output.exists()


def test_skip_check_still_refuses_a_broken_directive(tmp_path):
    book = write_book(tmp_path, {"01.md": ":::verse\nNo reference here.\n:::\n"})
    output = tmp_path / "broken.pdf"
    try:
        build_pdf(book, output, skip_check=True)
    except ComplianceError:
        pass
    else:
        raise AssertionError("broken directives must stop the build")
    assert not output.exists()


def test_cli_builds_an_initialised_emerald_book(tmp_path):
    project = tmp_path / "study"
    assert main(["init", str(project), "--theme", "emerald-ivory"]) == 0
    output = tmp_path / "study.pdf"
    html = tmp_path / "study.html"
    assert main(["build", str(project / "book.yaml"), "-o", str(output), "--html", str(html)]) == 0
    assert output.read_bytes().startswith(b"%PDF")
    assert "emerald" in html.read_text(encoding="utf-8").lower() or "#0E3B34" in html.read_text(encoding="utf-8")
    assert len(PdfReader(output).pages) >= 3
