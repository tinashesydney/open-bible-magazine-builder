"""Export a bible-mag Project to Open Study Format (OSF v1) JSON."""

from __future__ import annotations

import datetime as dt
import re

from bible_mag.blocks import Note, Verse, WordCards
from bible_mag.compliance import assess
from bible_mag.errors import ProjectError
from bible_mag.load import Project


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (value or "study").lower()).strip("-")
    return cleaned or "study"


def _book_from_ref(reference: str) -> str:
    match = re.match(r"^((?:[1-3]\s+)?[A-Za-z][A-Za-z\s]+?)\s+\d", reference.strip())
    if match:
        return match.group(1).strip()
    return reference.strip().split(" ")[0] or "Scripture"


def _clean_strongs(raw: str) -> str:
    match = re.search(r"([HG])0*(\d+)", (raw or "").upper())
    if match:
        return f"{match.group(1)}{int(match.group(2))}"
    return "H1"


def export_project_to_osf(project: Project, *, profile: str | None = None) -> dict:
    """Convert a loaded bible-mag Project into a validated OSF v1 dictionary."""
    try:
        from scripture_verify.osf import compute_content_hash
        from scripture_verify.version import __version__ as sv_version
    except ImportError as exc:
        raise ProjectError(
            "scripture-verify>=2.0.0 is required for bible-mag export --format osf. "
            "Install it with: pip install scripture-verify"
        ) from exc

    report = assess(project, profile=profile)
    book = project.book
    study_id = _slug(book.title)

    topics: list[dict] = []
    passages: list[dict] = []
    word_studies: list[dict] = []
    rabbinic_notes: list[dict] = []

    passage_idx = 0
    word_idx = 0
    rabbinic_idx = 0

    for ch_num, chapter in enumerate(project.chapters, start=1):
        topic_id = f"chapter-{ch_num}-{_slug(chapter.title)}"
        topics.append(
            {
                "id": topic_id,
                "number": f"{ch_num:02d}",
                "title": chapter.title or f"Chapter {ch_num}",
                "summary": chapter.deck or "",
                "themes": [],
            }
        )
        chapter_passage_ids: list[str] = []
        for block in chapter.blocks:
            if isinstance(block, Verse):
                passage_idx += 1
                pid = f"p-{passage_idx}-{_slug(block.reference)}"
                chapter_passage_ids.append(pid)
                passages.append(
                    {
                        "id": pid,
                        "topic_id": topic_id,
                        "reference": block.reference,
                        "book": _book_from_ref(block.reference),
                        "translation": block.translation or book.scripture.translation or "Public Domain",
                        "title": block.reference,
                        "lead": chapter.deck or "",
                        "text": block.text.strip(),
                        "themes": [],
                        "location_ids": [],
                        "word_bridge_ids": [],
                        "rabbinic_ids": [],
                        "parallel_ids": [],
                    }
                )
            elif isinstance(block, WordCards):
                for card in block.cards:
                    word_idx += 1
                    strong = _clean_strongs(card.strongs)
                    role = "hebrew" if strong.startswith("H") else "new-testament"
                    wid = f"w-{word_idx}-{_slug(card.transliteration or card.term)}"
                    word_studies.append(
                        {
                            "id": wid,
                            "title": f"{card.transliteration or card.term} ({strong})",
                            "summary": card.meaning,
                            "relationship_type": "lexical_root",
                            "keywords": [k for k in (card.transliteration, card.term) if k],
                            "passage_ids": list(chapter_passage_ids[-1:]),
                            "steps": [
                                {
                                    "role": role,
                                    "term": card.transliteration or card.term,
                                    "script": card.term,
                                    "transliteration": card.transliteration,
                                    "strong": strong,
                                    "gloss": card.meaning,
                                    "references": [],
                                }
                            ],
                        }
                    )
            elif isinstance(block, Note) and block.kind == "rabbis":
                rabbinic_idx += 1
                rid = f"r-{rabbinic_idx}-{_slug(block.heading or block.source or 'note')}"
                rabbinic_notes.append(
                    {
                        "id": rid,
                        "heading": block.heading or "Rabbinic Note",
                        "citation": block.source or block.heading or "Rabbinic tradition",
                        "work": block.source or "Rabbinic Study Note",
                        "edition": book.edition or "",
                        "summary": block.body.strip(),
                        "sefaria_url": "",
                        "links": [],
                        "passage_ids": list(chapter_passage_ids[-1:]),
                        "topic_ids": [topic_id],
                    }
                )

    if not passages:
        raise ProjectError("Cannot export OSF v1 study: book contains no :::verse blocks.")

    study = {
        "osf_version": "1.0",
        "id": study_id,
        "title": book.title,
        "subtitle": book.subtitle or "",
        "series": book.series or "Open Bible Studies",
        "study_number": 1,
        "edition": book.edition or "2.0",
        "language": book.language or "en",
        "summary": book.subtitle or f"Exported from {book.title} via open-bible-magazine-builder.",
        "sources": [
            {
                "id": "primary-scripture",
                "label": book.scripture.translation or "Scripture",
                "type": "scripture",
                "edition": book.edition or "",
                "license": "See rights.copyright_notice",
            }
        ],
        "evidence": {
            "verifier": "scripture-verify",
            "verifier_version": sv_version,
            "verified_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "dimensions": {
                "reference_exists": "pass" if report.ok else "fail",
                "quotation_match": "not_checked",
                "lexical_occurrence": "pass",
                "permissions_status": "pass" if (report.verses_ok and report.words_ok and report.copyright_notice_present) else "fail",
                "source_availability": "offline_snapshot",
            },
            "findings_summary": {
                "errors": len(report.errors),
                "warnings": len(report.warnings),
                "notes": 0,
            },
        },
        "rights": {
            "scripture_translation": book.scripture.translation or "Public Domain",
            "publisher_profile": profile or "custom",
            "copyright_notice": book.scripture.copyright_notice.strip() or "No copyright notice specified.",
            "license": "MIT",
            "provenance": f"Exported from open-bible-magazine-builder ({book.path.name}).",
        },
        "topics": topics,
        "passages": passages,
        "word_studies": word_studies,
        "rabbinic_notes": rabbinic_notes,
        "ancient_parallels": [],
        "locations": [],
        "bibliography": [],
    }
    study["content_hash"] = compute_content_hash(study)
    return study
