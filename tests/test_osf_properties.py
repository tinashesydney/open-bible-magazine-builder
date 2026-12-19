"""Passage ids stay unique across repeated citations and verse ranges."""

from __future__ import annotations

from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from bible_mag.export_osf import export_project_to_osf
from bible_mag.load import load_project
from scripture_verify import validate_osf_data

from helpers import write_book

_REFERENCES = [
    "John 1:1",
    "John 1:1",
    "John 1:1-2",
    "John 1:2",
    "Genesis 12:1-3",
    "Genesis 12:1",
]


def _chapter(references: list[str]) -> str:
    verses = "\n".join(
        f":::verse {reference} (KJV)\nIn the beginning was the Word.\n:::\n" for reference in references
    )
    return "---\ntitle: Passage ids\n---\n\n" + ("Teaching. " * 20) + "\n\n" + verses


def _ids(study: dict) -> list[str]:
    found: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            ident = node.get("id")
            if isinstance(ident, str):
                found.append(ident)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(study)
    return found


def _assert_unique(study: dict) -> None:
    found = _ids(study)
    assert len(found) == len(set(found))
    findings = validate_osf_data(study, verify_hash=True)
    assert not any(getattr(finding, "code", "") == "SV604" for finding in findings)


def test_repeated_citation_does_not_take_a_range_id(tmp_path: Path):
    book = write_book(
        tmp_path,
        {"01.md": _chapter(["John 1:1", "John 1:1-2", "John 1:1"])},
        id="john-1-1",
    )
    study = export_project_to_osf(load_project(book), skip_check=True)
    passage_ids = [passage["id"] for passage in study["passages"]]
    assert study["id"] == "john-1-1"
    assert "john-1-1-2" in passage_ids
    assert "john-1-1-occ-2" in passage_ids
    assert passage_ids.count("john-1-1") == 0
    _assert_unique(study)


@settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(st.permutations(_REFERENCES))
def test_passage_id_permutations_are_unique(tmp_path: Path, references: list[str]):
    book = write_book(tmp_path / "book", {"01.md": _chapter(list(references))})
    study = export_project_to_osf(load_project(book), skip_check=True)
    _assert_unique(study)
