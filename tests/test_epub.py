"""EPUB 3 export: zip layout, package documents, and chapter XHTML."""

from __future__ import annotations

import struct
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from bible_mag import __version__
from bible_mag.cli import main
from bible_mag.errors import ComplianceError
from bible_mag.export_epub import export_project_to_epub
from bible_mag.load import load_project

from helpers import SAMPLE, write_book

OPF = "http://www.idpf.org/2007/opf"
DC = "http://purl.org/dc/elements/1.1/"
XHTML = "http://www.w3.org/1999/xhtml"


def test_package_version_is_2_4_0():
    assert __version__ == "2.4.0"


def test_sample_epub_archive_is_valid_epub3(tmp_path: Path, capsys):
    output = tmp_path / "covenant-blessing.epub"
    code = main(["export", str(SAMPLE), "--format", "epub", "-o", str(output)])
    assert code == 0
    assert f"Exported EPUB 3 to {output}" in capsys.readouterr().out

    _assert_mimetype_stored_first(output)
    with zipfile.ZipFile(output) as archive:
        names = archive.namelist()
        assert names[0] == "mimetype"
        assert archive.read("mimetype") == b"application/epub+zip"
        info = archive.getinfo("mimetype")
        assert info.compress_type == zipfile.ZIP_STORED
        assert info.file_size == 20
        assert info.compress_size == 20
        assert info.extra == b""

        for required in (
            "META-INF/container.xml",
            "OEBPS/content.opf",
            "OEBPS/nav.xhtml",
            "OEBPS/styles.css",
            "OEBPS/chapter-01.xhtml",
            "OEBPS/chapter-02.xhtml",
            "OEBPS/chapter-03.xhtml",
            "OEBPS/chapter-04.xhtml",
        ):
            assert required in names

        for name in names:
            if name.endswith((".xhtml", ".opf", ".xml")):
                ET.fromstring(archive.read(name))

        container = ET.fromstring(archive.read("META-INF/container.xml"))
        full_paths = [element.attrib["full-path"] for element in container.iter() if "full-path" in element.attrib]
        assert full_paths == ["OEBPS/content.opf"]

        package = ET.fromstring(archive.read("OEBPS/content.opf"))
        assert package.tag == f"{{{OPF}}}package"
        assert package.attrib["version"] == "3.0"
        metadata = package.find(f"{{{OPF}}}metadata")
        assert metadata is not None
        title = metadata.find(f"{{{DC}}}title")
        assert title is not None and title.text == "Covenant Blessing"
        language = metadata.find(f"{{{DC}}}language")
        assert language is not None and language.text == "en"
        identifier = metadata.find(f"{{{DC}}}identifier")
        assert identifier is not None and identifier.text.startswith("urn:uuid:")
        modified = [element for element in metadata if element.attrib.get("property") == "dcterms:modified"]
        assert modified and modified[0].text.endswith("Z")
        properties = [element.attrib.get("property") for element in metadata]
        assert "schema:accessMode" in properties
        assert "schema:accessibilityFeature" in properties
        assert "schema:accessibilityHazard" in properties

        manifest = package.find(f"{{{OPF}}}manifest")
        spine = package.find(f"{{{OPF}}}spine")
        assert manifest is not None and spine is not None
        items = list(manifest)
        hrefs = {item.attrib["href"]: item for item in items}
        assert "nav.xhtml" in hrefs
        assert hrefs["nav.xhtml"].attrib.get("properties") == "nav"
        assert hrefs["nav.xhtml"].attrib["media-type"] == "application/xhtml+xml"
        assert hrefs["styles.css"].attrib["media-type"] == "text/css"
        for item in items:
            assert f"OEBPS/{item.attrib['href']}" in names
        ids = {item.attrib["id"] for item in items}
        for itemref in spine:
            assert itemref.attrib["idref"] in ids

        nav = archive.read("OEBPS/nav.xhtml").decode("utf-8")
        assert 'epub:type="toc"' in nav
        assert "The Call before the Map" in nav
        assert "The Road Has a Benediction" in nav
        nav_root = ET.fromstring(archive.read("OEBPS/nav.xhtml"))
        assert nav_root.tag == f"{{{XHTML}}}html"
        assert any(element.tag == f"{{{XHTML}}}nav" for element in nav_root.iter())

        css = archive.read("OEBPS/styles.css").decode("utf-8")
        assert ".verse" in css
        assert ".word" in css
        assert ".takeaways" in css
        assert "unicode-bidi" not in css
        assert ".takeaways a" in css
        assert "page-break-inside: avoid" in css

        chapter_one = archive.read("OEBPS/chapter-01.xhtml").decode("utf-8")
        assert "Genesis 12:1-3" in chapter_one
        assert "בָּרַךְ" in chapter_one
        assert 'lang="he"' in chapter_one
        assert 'dir="rtl"' in chapter_one
        assert "barak" in chapter_one
        assert 'class="verse"' in chapter_one
        assert 'class="word"' in chapter_one
        assert 'class="takeaways"' in chapter_one
        assert "The call comes before the map" in chapter_one
        ET.fromstring(archive.read("OEBPS/chapter-01.xhtml"))

        greek = archive.read("OEBPS/chapter-03.xhtml").decode("utf-8") + archive.read("OEBPS/chapter-04.xhtml").decode("utf-8")
        assert "εὐλογέω" in greek
        assert 'lang="grc"' in greek
        assert 'lang="el"' not in greek


def test_epub_escapes_markup_and_round_trips_panels(tmp_path: Path):
    book = write_book(
        tmp_path,
        {
            "01.md": (
                "---\n"
                "title: Bread & Wine\n"
                "deck: A table *and* a promise\n"
                "---\n\n"
                "Teaching keeps the & visible.\n\n"
                "## The cup\n\n"
                "A *goy* is a people.\n\n"
                ":::verse John 1:1 (KJV)\n"
                "In the beginning was the Word & the life.\n"
                ":::\n\n"
                ":::word-card\n"
                "term: בָּרַךְ\n"
                "transliteration: barak\n"
                "strongs: H1288\n"
                "meaning: to bless\n"
                "---\n"
                "term: εὐλογέω\n"
                "transliteration: eulogeo\n"
                "strongs: G2127\n"
                "meaning: I bless\n"
                ":::\n\n"
                ":::takeaways\n"
                "- Keep the & in the teaching.\n"
                ":::\n"
            )
        },
        title="Bread & Wine",
    )
    output = tmp_path / "nested" / "study.epub"
    export_project_to_epub(load_project(book), output)
    with zipfile.ZipFile(output) as archive:
        opf = ET.fromstring(archive.read("OEBPS/content.opf"))
        title = opf.find(f"{{{OPF}}}metadata/{{{DC}}}title")
        assert title is not None and title.text == "Bread & Wine"
        chapter = archive.read("OEBPS/chapter-01.xhtml")
        root = ET.fromstring(chapter)
        text = "".join(root.itertext())
        assert "Bread & Wine" in text
        assert "In the beginning was the Word & the life." in text
        assert "Keep the & in the teaching." in text
        assert "בָּרַךְ" in text
        assert "εὐλογέω" in text
        assert "to bless" in text
        assert "The cup" in text
        assert "goy" in text
        assert "&amp;" in chapter.decode("utf-8")
        assert "<em>goy</em>" in chapter.decode("utf-8") or "<em>and</em>" in chapter.decode("utf-8")


def test_epub_defaults_beside_the_book(tmp_path: Path, capsys):
    book = write_book(tmp_path, {"01.md": "A paragraph of teaching.\n"})
    assert main(["export", str(book), "--format", "epub"]) == 0
    output = tmp_path / "book.epub"
    assert output.is_file()
    captured = capsys.readouterr()
    assert "Exported EPUB 3" in captured.out
    assert "PK" not in captured.out
    _assert_mimetype_stored_first(output)


def test_epub_requires_chapters(tmp_path: Path):
    book = write_book(tmp_path, {})
    output = tmp_path / "empty.epub"
    with pytest.raises(ComplianceError) as caught:
        export_project_to_epub(load_project(book), output)
    assert any("chapter" in error.lower() for error in caught.value.report.errors)
    assert not output.exists()


def test_exporter_uses_the_stdlib_zipfile():
    source = Path(__file__).resolve().parents[1].joinpath("src/bible_mag/export_epub.py").read_text(encoding="utf-8")
    assert "import zipfile" in source
    assert "import ebooklib" not in source
    assert "from ebooklib" not in source


def _assert_mimetype_stored_first(path: Path) -> None:
    raw = path.read_bytes()
    assert raw[:4] == b"PK\x03\x04"
    method, name_len, extra_len = struct.unpack_from("<HHH", raw, 8)[0], struct.unpack_from("<H", raw, 26)[0], struct.unpack_from("<H", raw, 28)[0]
    assert method == zipfile.ZIP_STORED
    assert extra_len == 0
    assert raw[30 : 30 + name_len] == b"mimetype"
    payload = raw[30 + name_len : 30 + name_len + 20]
    assert payload == b"application/epub+zip"
