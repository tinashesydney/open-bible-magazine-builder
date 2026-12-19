from bible_mag.compliance import assess, format_report
from bible_mag.load import load_project

from helpers import SAMPLE, write_book

PROSE = "The teaching around the quotation is the larger part of the page. " * 40


def test_sample_book_passes():
    report = assess(load_project(SAMPLE))
    assert report.errors == []
    assert report.ok
    assert report.verse_count == 367
    assert report.verse_limit == 1000
    assert report.scripture_percent < 50
    assert report.copyright_notice_present
    assert report.blocks["verse"] == 6
    assert report.blocks["word-card"] == 4
    assert report.blocks["infographic"] == 4
    assert report.blocks["rabbis"] == 0
    assert report.blocks["teachers"] == 3
    assert report.blocks["takeaways"] == 4
    assert "PASS" in format_report(report)
    assert "FAIL" not in format_report(report)


def test_verse_cap_fails(tmp_path):
    path = write_book(
        tmp_path,
        {"01.md": PROSE + "\n:::verse Psalm 119:1-10 (KJV)\nBlessed are the undefiled.\n:::\n"},
        scripture={
            "translation": "KJV",
            "verse_limit": 5,
            "word_percent_limit": 100,
            "copyright_notice": "King James Version, public domain.",
        },
    )
    report = assess(load_project(path))
    assert report.verse_count == 10
    assert not report.verses_ok
    assert report.words_ok
    assert not report.ok
    assert any("exceeds the limit" in error for error in report.errors)


def test_percentage_cap_fails(tmp_path):
    path = write_book(
        tmp_path,
        {"01.md": ":::verse John 3:16 (KJV)\nFor God so loved the world that he gave his only begotten Son.\n:::\n"},
    )
    report = assess(load_project(path))
    assert report.scripture_percent > 50
    assert not report.words_ok
    assert any("above the 50% cap" in error for error in report.errors)


def test_missing_copyright_fails(tmp_path):
    path = write_book(
        tmp_path,
        {"01.md": PROSE},
        scripture={"translation": "KJV", "verse_limit": 1000, "word_percent_limit": 50},
    )
    report = assess(load_project(path))
    assert not report.copyright_notice_present
    assert any("copyright notice" in error.lower() for error in report.errors)


def test_translation_warning(tmp_path):
    path = write_book(
        tmp_path,
        {"01.md": PROSE + "\n:::verse John 3:16 (ASV)\nFor God so loved the world.\n:::\n"},
    )
    report = assess(load_project(path))
    assert report.ok
    assert any("ASV" in warning for warning in report.warnings)


def test_json_shape(tmp_path):
    path = write_book(tmp_path, {"01.md": PROSE})
    payload = assess(load_project(path)).to_json()
    assert payload["ok"] is True
    assert payload["scripture"]["verse_count"] == 0
    assert set(payload["blocks"]) == {"verse", "word-card", "rabbis", "teachers", "takeaways", "infographic"}
