"""Round 4 (v2.5.0): provenance, atomic OSF bytes, PDF/UA, and toolchain checks."""

from __future__ import annotations

import json
import os
import shutil
import statistics
import subprocess
import time
import unicodedata
from pathlib import Path

import pytest
import yaml
from pypdf import PdfReader

from bible_mag import __version__
from bible_mag.build import build_pdf
from bible_mag.cli import main
from bible_mag.css import css_string
from bible_mag.doctor import doctor_report
from bible_mag.errors import ProjectError
from bible_mag.export_epub import heading_titles
from bible_mag.export_osf import (
    EXPLORER_UTF8_LIMIT,
    MIXED_SCRIPTURE_TRANSLATION,
    OSF_MAX_DEPTH,
    enforce_osf_payload,
    export_osf_bytes,
    export_project_to_osf,
    osf_container_depth,
    osf_document_bytes,
)
from bible_mag.jcs import _encode, content_hash
from bible_mag.load import load_project
from bible_mag.markdown_render import wrap_scripts
from bible_mag.render import render_html
from bible_mag.sanitize import strip_unsafe_html
from bible_mag.scaffold import _GITHUB_WORKFLOW, init_project
from bible_mag.usfm import usfm_to_markdown

from helpers import ROOT, SAMPLE, write_book

PIPELINE = ROOT / "tests" / "fixtures" / "pipeline"
PROSE = "Original teaching prose keeps the quotation in the minority. " * 20


def _run(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    local = str(Path.home() / ".local" / "bin")
    env["PATH"] = local + os.pathsep + env.get("PATH", "")
    return subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True)


def _decode_css_string(value: str) -> str:
    assert value.startswith('"') and value.endswith('"')
    body = value[1:-1]
    out: list[str] = []
    index = 0
    while index < len(body):
        if body[index] != "\\":
            out.append(body[index])
            index += 1
            continue
        index += 1
        hex_digits = ""
        while index < len(body) and len(hex_digits) < 6 and body[index] in "0123456789abcdefABCDEF":
            hex_digits += body[index]
            index += 1
        if hex_digits:
            if len(hex_digits) < 6 and index < len(body) and body[index].isspace():
                index += 1
            out.append(chr(int(hex_digits, 16)))
            continue
        out.append(body[index])
        index += 1
    return "".join(out)


def test_version_is_2_5():
    assert __version__ == "2.5.0"


def test_unknown_translation_names_the_line_and_is_not_public_domain(tmp_path: Path):
    chapter = "---\ntitle: One\n---\n\n:::verse John 1:1\nIn the beginning was the Word.\n:::\n"
    book = write_book(
        tmp_path,
        {"01.md": chapter},
        scripture={"verse_limit": 1000, "word_percent_limit": 50, "copyright_notice": "Notice."},
    )
    output = tmp_path / "study.osf.json"
    output.write_text("KEEP", encoding="utf-8")
    with pytest.raises(ProjectError, match=r"chapters/01.md:\d+") as caught:
        export_project_to_osf(load_project(book), skip_check=True)
    assert "unknown" in str(caught.value).lower()
    assert "Public Domain" not in str(caught.value).split("Refusing")[0]
    assert output.read_text(encoding="utf-8") == "KEEP"
    assert not list(tmp_path.glob(".study.osf.json.*.partial"))


def test_mixed_translations_are_recorded_per_passage(tmp_path: Path):
    first = PROSE + "\n:::verse Genesis 12:1 (ASV)\nNow Jehovah said.\n:::\n"
    second = PROSE + "\n:::verse John 1:1 (KJV)\nIn the beginning was the Word.\n:::\n"
    book = write_book(tmp_path, {"01.md": first, "02.md": second}, edition="Sample Edition")
    study = export_project_to_osf(load_project(book), skip_check=True)
    assert [item["translation"] for item in study["passages"]] == ["ASV", "KJV"]
    assert study["rights"]["scripture_translation"] == MIXED_SCRIPTURE_TRANSLATION
    assert "mixed" in study["rights"]["provenance"]
    assert [source["label"] for source in study["sources"]] == ["ASV", "KJV"]
    assert all("edition" not in source for source in study["sources"])
    assert study["content_hash"] == content_hash(study)
    assert "Public Domain" not in json.dumps(study["rights"])


def test_sample_rights_follow_the_passages_and_omit_rabbinic_editions():
    study = export_project_to_osf(load_project(SAMPLE))
    labels = {item["translation"] for item in study["passages"]}
    assert labels == {"ASV", "KJV"}
    assert study["rights"]["scripture_translation"] == "mixed"
    assert study["rabbinic_notes"]
    assert all("edition" not in note for note in study["rabbinic_notes"])
    assert all("edition" not in source for source in study["sources"])


def test_explicit_rabbinic_edition_is_kept(tmp_path: Path):
    chapter = (
        PROSE
        + "\n:::verse John 1:1 (KJV)\nIn the beginning was the Word.\n:::\n\n"
        + ":::rabbis\nsource: Shabbat 31a\nedition: Vilna\nA study note.\n:::\n"
    )
    book = write_book(tmp_path, {"01.md": chapter}, edition="Draft")
    study = export_project_to_osf(load_project(book), skip_check=True)
    assert study["rabbinic_notes"][0]["edition"] == "Vilna"
    assert study["rabbinic_notes"][0]["edition"] != "Draft"


def test_nfd_hebrew_is_normalized_before_the_hash(tmp_path: Path):
    disordered = "\u05d1\u05bc\u05b8"
    presentation = "\ufb1d"
    nfc = unicodedata.normalize("NFC", disordered + presentation)
    assert nfc != disordered + presentation
    chapter = PROSE + f"\n:::verse Genesis 1:1 (KJV)\n{disordered}{presentation}\n:::\n"
    book = write_book(tmp_path, {"01.md": chapter})
    payload = export_osf_bytes(load_project(book), skip_check=True)
    study = json.loads(payload)
    assert study["passages"][0]["text"] == nfc
    assert disordered.encode("utf-8") not in payload
    assert presentation.encode("utf-8") not in payload
    assert study["content_hash"] == content_hash(study)
    assert payload == osf_document_bytes(study)


def test_byte_limit_counts_utf8_including_hebrew(tmp_path: Path):
    """A Hebrew letter is two UTF-8 bytes. Passage text is capped at 65,536, so the pad is bibliography."""

    from scripture_verify import validate_osf_data

    book = write_book(
        tmp_path,
        {"01.md": PROSE + "\n:::verse John 1:1 (KJV)\nIn the beginning.\n:::\n"},
    )
    study = export_project_to_osf(load_project(book), skip_check=True)

    def packed(alefs: int, tail: str = "") -> bytes:
        chunks: list[str] = []
        remaining = alefs
        while remaining:
            take = min(60_000, remaining)
            chunks.append("א" * take)
            remaining -= take
        if tail:
            if chunks and len(chunks[-1]) + len(tail) <= 60_000:
                chunks[-1] += tail
            else:
                chunks.append(tail)
        body = dict(study)
        body["bibliography"] = chunks
        body["content_hash"] = content_hash(body)
        return osf_document_bytes(body)

    assert len(packed(2)) - len(packed(1)) == 2
    low, high = 0, EXPLORER_UTF8_LIMIT
    while low < high:
        mid = (low + high + 1) // 2
        if len(packed(mid)) <= EXPLORER_UTF8_LIMIT:
            low = mid
        else:
            high = mid - 1
    gap = EXPLORER_UTF8_LIMIT - len(packed(low))
    exact = packed(low, "x" * gap)
    assert len(exact) == EXPLORER_UTF8_LIMIT
    enforce_osf_payload(exact)
    problems = [
        finding
        for finding in validate_osf_data(json.loads(exact), verify_hash=True)
        if str(getattr(finding, "severity", "")) == "error"
    ]
    assert problems == []
    with pytest.raises(ProjectError, match="5000001"):
        enforce_osf_payload(packed(low, "x" * gap + "y"))


def test_nesting_limit_is_counted_on_the_json_text():
    inside = OSF_MAX_DEPTH
    assert osf_container_depth("{" * inside + "}" * inside) == inside
    enforce_osf_payload(("{" * inside + "}" * inside).encode("utf-8"))
    with pytest.raises(ProjectError, match="32"):
        enforce_osf_payload(("{" * (inside + 1) + "}" * (inside + 1)).encode("utf-8"))


def test_actions_are_pinned_to_commits():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    scaffold = _GITHUB_WORKFLOW
    for text in (workflow, scaffold):
        assert _unpinned_uses(text) == []
    assert "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1" in workflow
    assert "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0" in workflow
    assert "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2" in workflow
    assert "node20" not in workflow
    dependabot = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    parsed = yaml.safe_load(dependabot)
    ecosystems = [item["package-ecosystem"] for item in parsed["updates"]]
    assert "github-actions" in ecosystems
    assert any(item["schedule"]["interval"] == "weekly" for item in parsed["updates"])


def test_generated_scaffold_workflow_is_pinned(tmp_path: Path):
    book = init_project(tmp_path / "fresh", ci="github", title="A Study: Grace", author="On")
    workflow = (book.parent / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert _unpinned_uses(workflow) == []
    assert "@v4" not in workflow
    assert "@v5" not in workflow


def _unpinned_uses(text: str) -> list[str]:
    found: list[str] = []
    for raw in text.splitlines():
        code = raw.split("#", 1)[0]
        marker = "uses:"
        if marker not in code:
            continue
        ref = code.split(marker, 1)[1].strip().strip("\"'")
        if not ref or ref.startswith("./"):
            continue
        revision = ref.rsplit("@", 1)[1] if "@" in ref else ""
        if len(revision) == 40 and all(char in "0123456789abcdef" for char in revision):
            continue
        found.append(ref)
    return found


def test_offline_pipeline_accepts_the_lock_and_rejects_a_missing_entry(tmp_path: Path):
    work = tmp_path / "pipeline"
    shutil.copytree(PIPELINE, work)
    positive = _run(
        ["scripture-verify", "audit", "study.md", "--offline", "--strict", "--lock", "sefaria.lock.json"],
        work,
    )
    assert positive.returncode == 0, positive.stderr + positive.stdout
    exported = _run(
        ["bible-mag", "export", "book.yaml", "--format", "osf", "--explorer-compatible", "-o", "study.osf.json"],
        work,
    )
    assert exported.returncode == 0, exported.stderr
    validated = _run(
        [
            "scripture-verify",
            "osf",
            "validate",
            "study.osf.json",
            "--verify-hash",
            "--strict",
            "--format",
            "json",
        ],
        work,
    )
    assert validated.returncode == 0, validated.stderr + validated.stdout
    assert "--offline" not in " ".join(validated.args)
    lock = json.loads((work / "sefaria.lock.json").read_text(encoding="utf-8"))
    del lock["entries"]["shabbat 31a"]
    (work / "sefaria.lock.json").write_text(json.dumps(lock), encoding="utf-8")
    negative = _run(
        ["scripture-verify", "audit", "study.md", "--offline", "--strict", "--lock", "sefaria.lock.json"],
        work,
    )
    assert negative.returncode != 0
    assert "SV404" in negative.stdout + negative.stderr
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "scripture-verify audit study.md --offline --strict --lock sefaria.lock.json" in ci
    assert "bible-mag export book.yaml --format osf --explorer-compatible -o study.osf.json" in ci
    assert "scripture-verify osf validate study.osf.json --verify-hash --strict --format json" in ci
    command_lines = [line for line in ci.splitlines() if "osf validate" in line and not line.strip().startswith("#")]
    assert command_lines
    assert all("--offline" not in line for line in command_lines)


def test_init_quotes_yaml_scalars_and_matches_asv(tmp_path: Path):
    target = tmp_path / "study"
    assert main(["init", str(target), "--title", "A Study: Grace", "--author", "On", "--translation", "ASV"]) == 0
    text = (target / "book.yaml").read_text(encoding="utf-8")
    loaded = yaml.safe_load(text)
    assert loaded["title"] == "A Study: Grace"
    assert loaded["byline"] == "On"
    assert loaded["authors"] == ["On"]
    assert isinstance(loaded["date"], str)
    assert loaded["scripture"]["translation"] == "ASV"
    opening = (target / "chapters" / "01-the-opening.md").read_text(encoding="utf-8")
    psalm = (target / "chapters" / "02-a-word-to-keep.md").read_text(encoding="utf-8")
    assert ":::verse John 1:1-3 (ASV)" in opening
    assert "made through him" in opening
    assert "any thing" not in opening
    assert ":::verse Psalm 23:1-2 | ASV" in psalm
    assert "Jehovah is my shepherd" in psalm
    for bare in ("Yes", "No", "2026"):
        other = tmp_path / bare
        init_project(other, title=bare, author=bare, force=True)
        parsed = yaml.safe_load((other / "book.yaml").read_text(encoding="utf-8"))
        assert parsed["title"] == bare
        assert parsed["byline"] == bare
    output = tmp_path / "study.osf.json"
    assert main(["export", str(target / "book.yaml"), "--format", "osf", "-o", str(output)]) == 0
    study = json.loads(output.read_text(encoding="utf-8"))
    assert study["date"] == loaded["date"]
    assert study["rights"]["scripture_translation"] == "ASV"


def test_unquoted_yaml_date_is_carried_into_osf(tmp_path: Path):
    book = write_book(tmp_path, {"01.md": PROSE + "\n:::verse John 1:1 (KJV)\nIn the beginning.\n:::\n"})
    text = book.read_text(encoding="utf-8")
    book.write_text("date: 2026-12-19\n" + text, encoding="utf-8")
    study = export_project_to_osf(load_project(book), skip_check=True)
    assert study["date"] == "2026-12-19"


def test_pdf_ua_bookmarks_language_and_image_alt(tmp_path: Path):
    chapter = PROSE + "\n## Peace\n\nA section under the chapter heading.\n\n:::verse John 1:1 (KJV)\nIn the beginning was the Word.\n:::\n"
    book = write_book(tmp_path, {"01.md": chapter}, language="en", title="Grace")
    html = render_html(load_project(book))
    assert '<h1 class="optitle">' in html
    assert 'class="optitle"' in html
    assert 'lang="en"' in html
    assert "bookmark-level: 1" in html
    assert "bookmark-level: 2" in html
    output = tmp_path / "study.pdf"
    build_pdf(book, output, skip_check=True)
    reader = PdfReader(output)
    root = reader.trailer["/Root"]
    marked = root["/MarkInfo"]["/Marked"]
    assert marked is True or str(marked) == "True"
    lang = str(root["/Lang"]).lstrip("/")
    assert lang.lower().startswith("en")
    assert "/Outlines" in root
    assert "/StructTreeRoot" in root
    assert reader.outline

    decorative = write_book(
        tmp_path / "decorative",
        {"01.md": PROSE + '\n\n<img src="mark.png" alt="">\n'},
    )
    rendered = render_html(load_project(decorative))
    assert 'alt=""' in rendered
    missing = write_book(tmp_path / "missing", {"01.md": PROSE + '\n\n<img src="mark.png">\n'})
    with pytest.raises(ProjectError, match="alt"):
        render_html(load_project(missing))


@pytest.mark.parametrize("suffix", ["a", "0", " ", '"', "\\", "</style>"])
def test_css_hex_escapes_do_not_swallow_the_next_character(suffix: str):
    raw = "é" + suffix
    escaped = css_string(raw)
    assert _decode_css_string(escaped) == raw
    assert "<" not in escaped and ">" not in escaped
    if suffix == "a":
        assert "\\0000e9a" in escaped
    if suffix == "0":
        assert "\\0000e90" in escaped


def test_linear_parsers_stay_near_linear_and_unclosed_footnotes_finish():
    def median(function, text: str) -> float:
        samples = []
        for _ in range(3):
            started = time.perf_counter()
            function(text)
            samples.append(time.perf_counter() - started)
        return statistics.median(samples)

    heading = "# " + ("a" * 80_000)
    doubled = "# " + ("a" * 160_000)
    from bible_mag.blocks import parse_chapter

    def parse(text: str) -> None:
        parse_chapter(Path("chapter.md"), text, number=1)

    first = median(parse, heading + "\n")
    second = median(parse, doubled + "\n")
    assert second < first * 3

    greek = "λόγος " * 20_000
    wrap_first = median(wrap_scripts, greek)
    wrap_second = median(wrap_scripts, greek * 2)
    assert wrap_second < max(wrap_first, 0.001) * 3

    messy = "<script>" + ("<" * 80_000)
    strip_first = median(strip_unsafe_html, messy)
    strip_second = median(strip_unsafe_html, messy + ("<" * 80_000))
    assert strip_second < max(strip_first, 0.001) * 3

    footnote = "\\id GEN\n\\c 1\n\\v 1 Hello \\f " + ("a" * 50_000)
    started = time.perf_counter()
    usfm_to_markdown(footnote)
    assert time.perf_counter() - started < 0.5


def test_failing_lexical_evidence_blocks_every_command(tmp_path: Path):
    chapter = (
        PROSE
        + "\n:::verse John 1:1 (KJV)\nIn the beginning was the Word.\n:::\n\n"
        + ":::word-card\nterm: logos\ntransliteration: logos\nstrongs: G99999\nmeaning: not a real number\n:::\n"
    )
    book = write_book(tmp_path, {"01.md": chapter})
    assert main(["check", str(book)]) == 1
    assert main(["export", str(book), "--format", "epub", "-o", str(tmp_path / "b.epub")]) == 1
    assert main(["export", str(book), "--format", "osf", "-o", str(tmp_path / "b.osf.json")]) == 1
    assert main(["build", str(book), "-o", str(tmp_path / "b.pdf")]) == 1
    assert main(["check", str(book), "--allow-failing-evidence"]) == 0
    assert main(["export", str(book), "--format", "osf", "--allow-failing-evidence", "-o", str(tmp_path / "ok.osf.json")]) == 0
    study = json.loads((tmp_path / "ok.osf.json").read_text(encoding="utf-8"))
    assert study["evidence"]["dimensions"]["lexical_occurrence"] == "fail"
    report = __import__("bible_mag.compliance", fromlist=["assess"]).assess(load_project(book))
    assert any(": [" in error and "G99999" in error for error in report.errors)


def test_sv103_does_not_warn_the_reference_dimension():
    from bible_mag.export_osf import evidence_dimensions

    class _Report:
        verses_ok = True
        words_ok = True
        copyright_notice_present = True
        verifier_findings = [{"code": "SV103", "severity": "warning", "message": "chapter only"}]

    dims = evidence_dimensions(_Report(), [], lexical_checked=False)
    assert dims["reference_exists"] == "pass"


def test_nested_directive_is_rejected(tmp_path: Path):
    chapter = ":::verse John 1:1 (KJV)\nIn the beginning\n:::word-card\nterm: logos\nstrongs: G3056\nmeaning: word\n:::\n"
    book = write_book(tmp_path, {"01.md": PROSE + "\n" + chapter})
    project = load_project(book)
    assert any("nested" in error for error in project.structural_errors)
    assert main(["check", str(book)]) == 1


def test_missing_rights_are_not_invented(tmp_path: Path):
    verse = PROSE + "\n:::verse John 1:1 (KJV)\nIn the beginning was the Word.\n:::\n"
    book = write_book(
        tmp_path,
        {"01.md": verse},
        scripture={"translation": "KJV", "verse_limit": 1000, "word_percent_limit": 50, "copyright_notice": ""},
    )
    with pytest.raises(ProjectError, match="copyright_notice"):
        export_project_to_osf(load_project(book), skip_check=True, allow_failing_evidence=True)
    note = verse + ":::rabbis\nA note with no source.\n:::\n"
    sourced = write_book(tmp_path / "note", {"01.md": note})
    with pytest.raises(ProjectError, match="no source"):
        export_project_to_osf(load_project(sourced), skip_check=True, allow_failing_evidence=True)


def test_heading_scan_budget_and_local_jcs_matches():
    from scripture_verify.jcs import canonical_dumps

    line = "## a" + (" " * 4000) + "b"
    started = time.perf_counter()
    from bible_mag.blocks import _heading_level

    assert _heading_level(line, 2)
    assert heading_titles(line) == [_heading_level(line, 2)]
    assert time.perf_counter() - started < 0.05
    payload = {"n": 1e-7, "title": "בָּ"}
    assert _encode(payload) == canonical_dumps(payload)


def test_contents_is_a_navigation_list_and_figures_are_labelled(tmp_path: Path):
    chapter = PROSE + "\n## Peace\n\nA section.\n\n:::infographic chain\ntitle: How a page teaches\n- Read | The text\n- Pause | One word\n:::\n"
    book = write_book(tmp_path, {"01.md": chapter})
    html = render_html(load_project(book))
    assert "<table" not in html.split("<section class=\"contents\">", 1)[1].split("</section>", 1)[0]
    assert '<nav class="toc"' in html
    assert 'aria-label="How a page teaches"' in html


def test_doctor_reports_the_toolchain():
    report = doctor_report()
    assert report["ok"] is True
    names = {item["name"] for item in report["checks"]}
    assert names == {"weasyprint", "hebrew_font", "greek_font", "scripture_verify"}
    captured = main(["doctor", "--json"])
    assert captured == 0


def test_manifest_error_includes_location_and_check_suggests_a_command(tmp_path: Path, capsys):
    book = tmp_path / "book.yaml"
    book.write_text("title: A Study: Grace\nchapters:\n  - chapters/01.md\n", encoding="utf-8")
    code = main(["check", str(book), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 2
    assert payload["ok"] is False
    assert any(":" in error and "Suggestion:" in error for error in payload["errors"])
    assert payload["next"].startswith("bible-mag check ")


def test_export_failure_suggests_check(tmp_path: Path, capsys):
    book = write_book(tmp_path, {"01.md": ":::verse John 1:1\nWords.\n:::\n"})
    # Drop the default translation so provenance is unknown.
    text = book.read_text(encoding="utf-8").replace("translation: KJV\n", "")
    book.write_text(text, encoding="utf-8")
    code = main(["export", str(book), "--format", "osf", "-o", str(tmp_path / "out.osf.json")])
    error = capsys.readouterr().err
    assert code == 2
    assert "Next: bible-mag check " in error
    assert not (tmp_path / "out.osf.json").exists()
