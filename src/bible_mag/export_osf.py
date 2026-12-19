"""Export a bible-mag Project to Open Study Format (OSF v1) JSON."""

from __future__ import annotations

import re

from bible_mag.blocks import Note, Verse, WordCard, WordCards
from bible_mag.errors import ProjectError
from bible_mag.jcs import content_hash
from bible_mag.load import Project
from bible_mag.osis import osis_book
from bible_mag.preflight import preflight
from bible_mag.references import ReferenceError, iter_ranges
from bible_mag.repro import source_stamp

# A Strong's identifier is the whole field: letter plus digits. A search would
# accept `G3056x` as `G3056` and hide the malformed tail.
_STRONGS_ID = re.compile(r"([HG])0*(\d+)")

# scripture-verify emits SV304 for the Greek denylist (including G2717).
# Malformed numbers such as G3056x come back as errors without a code.
# SV305 is accepted when a verifier build assigns it to that malformed case.
_LEXICAL_ERROR_CODES = {"SV301", "SV302", "SV304", "SV305", ""}
_REFERENCE_ERROR_CODES = {"SV101", "SV102", "SV401"}
_REFERENCE_WARN_CODES = {"SV103"}
_PERMISSION_ERROR_CODES = {"SV501", "SV502", "SV503", "SV505"}
_PERMISSION_WARN_CODES = {"SV504"}


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (value or "study").lower()).strip("-")
    return cleaned or "study"


def _book_from_ref(reference: str) -> str:
    match = re.match(r"^((?:[1-3]\s+)?[A-Za-z][A-Za-z\s]+?)\s+\d", reference.strip())
    if match:
        return match.group(1).strip()
    return reference.strip().split(" ")[0] or "Scripture"


def _canonical_strongs(raw: str) -> str | None:
    """Return H/G plus the integer, or None when `raw` is not only that identifier."""

    text = re.sub(r"\s+", "", (raw or "").strip().upper())
    match = _STRONGS_ID.fullmatch(text)
    if match is None:
        return None
    number = int(match.group(2))
    if number < 1:
        return None
    return f"{match.group(1)}{number}"


def _code_and_severity(finding) -> tuple[str, str]:
    if isinstance(finding, dict):
        return str(finding.get("code") or ""), str(finding.get("severity") or "")
    return str(getattr(finding, "code", "") or ""), str(getattr(finding, "severity", "") or "")


def _status_from_findings(
    findings,
    *,
    checked: bool,
    error_codes: set[str],
    warn_codes: set[str] | None = None,
) -> str:
    """Fold one evidence dimension from checker output.

    Unperformed checks stay `not_checked`. `pass` is returned only when the
    check ran and produced none of the listed failures.
    """

    if not checked:
        return "not_checked"
    warnings = warn_codes or set()
    saw_warn = False
    for finding in findings:
        code, severity = _code_and_severity(finding)
        if severity == "error" and code in error_codes:
            return "fail"
        if severity in {"warning", "warn"} and code in warnings:
            saw_warn = True
    return "warn" if saw_warn else "pass"


def evidence_dimensions(report, lexical_findings, *, lexical_checked: bool) -> dict[str, str]:
    """Build OSF evidence dimensions from independent check results.

    Reference and permissions come from the scripture-verify compliance report.
    Lexical status comes only from Strong's checks on word cards. Quotation
    text is not compared with an edition corpus, and no source-availability
    probe is run, so those dimensions stay `not_checked`.
    """

    reference_findings = report.verifier_findings
    if report.verses_ok and report.words_ok and report.copyright_notice_present:
        permissions = _status_from_findings(
            reference_findings,
            checked=True,
            error_codes=_PERMISSION_ERROR_CODES,
            warn_codes=_PERMISSION_WARN_CODES,
        )
    else:
        permissions = "fail"
    return {
        "reference_exists": _status_from_findings(
            reference_findings,
            checked=True,
            error_codes=_REFERENCE_ERROR_CODES,
            warn_codes=_REFERENCE_WARN_CODES,
        ),
        "quotation_match": "not_checked",
        "lexical_occurrence": _status_from_findings(
            lexical_findings,
            checked=lexical_checked,
            error_codes=_LEXICAL_ERROR_CODES,
        ),
        "permissions_status": permissions,
        "source_availability": "not_checked",
    }


def _translations_used(project: Project) -> list[str]:
    found: list[str] = []
    default = (project.book.scripture.translation or "").strip()
    for chapter in project.chapters:
        for block in chapter.blocks:
            if not isinstance(block, Verse):
                continue
            label = (block.translation or default).strip()
            if label and label not in found:
                found.append(label)
    if not found and default:
        found.append(default)
    return found


def _scripture_sources(project: Project) -> list[dict]:
    sources: list[dict] = []
    seen: set[str] = set()
    for label in _translations_used(project):
        source_id = _slug(label)
        if source_id in seen:
            suffix = 2
            while f"{source_id}-{suffix}" in seen:
                suffix += 1
            source_id = f"{source_id}-{suffix}"
        seen.add(source_id)
        source = {"id": source_id, "label": label, "type": "scripture"}
        if project.book.edition:
            source["edition"] = project.book.edition
        sources.append(source)
    if not sources:
        sources.append({"id": "scripture", "label": "Scripture", "type": "scripture"})
    return sources


def _lexical_probe(card: WordCard) -> str:
    """Text that makes scripture-verify actually classify the identifier.

    A bare `H1`–`H6` / `G1`–`G6` is ignored unless a cue word is present, which
    is how an invented fallback used to disappear. The cue is not placed in
    parentheses, so it is not read as a gloss.
    """

    raw = (card.strongs or "").strip()
    if not raw:
        return ""
    cue = "Greek" if raw.upper().startswith("G") or card.language == "el" else "Hebrew"
    return f"{cue} {raw}"


def _require_strongs(card: WordCard, location: str, findings: list) -> str:
    raw = (card.strongs or "").strip()
    canonical = _canonical_strongs(raw)
    if canonical is not None:
        return canonical
    malformed = next(
        (
            (finding.message if not isinstance(finding, dict) else finding.get("message"))
            for finding in findings
            if _code_and_severity(finding)[1] == "error"
        ),
        None,
    )
    if not raw:
        detail = f"word card {card.term!r} has no Strong's number"
    elif malformed:
        detail = str(malformed)
    else:
        detail = f"word card {card.term!r} has malformed Strong's number {raw!r}"
    raise ProjectError(
        f"{location}: {detail}. The identifier is not invented or repaired, and it is not replaced with H1."
    )


def _allocate_id(used: dict[str, int], base: str) -> str:
    """Return `base`, then `base-2`, `base-3`, for repeated identities."""

    key = base or "item"
    seen = used.get(key, 0) + 1
    used[key] = seen
    if seen == 1:
        return key
    return f"{key}-{seen}"


def _passage_identity(reference: str) -> dict[str, str]:
    """Stable passage slug plus OSIS reference and book id, when the citation parses."""

    try:
        ranges = iter_ranges(reference)
    except ReferenceError:
        return {"slug": f"ref-{_slug(reference)}", "osis": "", "book_id": "", "book": ""}
    slug_parts: list[str] = []
    osis_parts: list[str] = []
    book_name = ""
    book_id = ""
    for book, chapter, start, end in ranges:
        if book and not book_name:
            book_name = book
        osis = osis_book(book) if book else None
        if osis and not book_id:
            book_id = osis
        token = osis.lower() if osis else _slug(book or "ref")
        if start == end:
            slug_parts.append(f"{token}-{chapter}-{start}")
            if osis:
                osis_parts.append(f"{osis}.{chapter}.{start}")
        else:
            slug_parts.append(f"{token}-{chapter}-{start}-{end}")
            if osis:
                osis_parts.append(f"{osis}.{chapter}.{start}-{osis}.{chapter}.{end}")
    return {
        "slug": "-".join(slug_parts) or f"ref-{_slug(reference)}",
        "osis": " ".join(osis_parts),
        "book_id": book_id,
        "book": book_name,
    }


def export_project_to_osf(
    project: Project,
    *,
    profile: str | None = None,
    skip_check: bool = False,
) -> dict:
    """Convert a loaded bible-mag Project into a validated OSF v1 dictionary."""

    try:
        import scripture_verify
    except ImportError as exc:
        raise ProjectError(
            "scripture-verify>=2.0.0 is required for bible-mag export --format osf. "
            "Install it with: pip install scripture-verify"
        ) from exc
    check_strongs = getattr(scripture_verify, "check_strongs", None)
    validate_osf_data = getattr(scripture_verify, "validate_osf_data", None)
    sv_version = getattr(scripture_verify, "__version__", "")
    if check_strongs is None or validate_osf_data is None:
        raise ProjectError(
            "scripture-verify>=2.0.0 is required for bible-mag export --format osf. "
            "Install it with: pip install scripture-verify"
        )

    chosen_profile = profile or project.book.profile or None
    report = preflight(project, profile=chosen_profile, skip_check=skip_check)
    book = project.book
    study_id = book.book_id or _slug(book.title)

    topics: list[dict] = []
    passages: list[dict] = []
    word_studies: list[dict] = []
    rabbinic_notes: list[dict] = []
    lexical_findings: list = []
    used_ids: dict[str, int] = {}

    word_idx = 0
    rabbinic_idx = 0

    for ch_num, chapter in enumerate(project.chapters, start=1):
        topic_id = _allocate_id(used_ids, f"chapter-{_slug(chapter.title)}")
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
                identity = _passage_identity(block.reference)
                pid = _allocate_id(used_ids, identity["slug"])
                chapter_passage_ids.append(pid)
                passage = {
                    "id": pid,
                    "topic_id": topic_id,
                    "reference": block.reference,
                    "book": identity["book"] or _book_from_ref(block.reference),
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
                if identity["osis"]:
                    passage["osis"] = identity["osis"]
                if identity["book_id"]:
                    passage["book_id"] = identity["book_id"]
                passages.append(passage)
            elif isinstance(block, WordCards):
                for card in block.cards:
                    location = f"{chapter.path.as_posix()}:{block.line}"
                    probe = _lexical_probe(card)
                    card_findings = check_strongs(probe, location) if probe else []
                    lexical_findings.extend(card_findings)
                    strong = _require_strongs(card, location, card_findings)
                    word_idx += 1
                    role = "hebrew" if strong.startswith("H") else "new-testament"
                    wid = _allocate_id(used_ids, f"w-{strong.lower()}-{_slug(card.transliteration or card.term)}")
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
                rid = _allocate_id(used_ids, f"r-{_slug(block.heading or block.source or 'note')}")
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

    dimensions = evidence_dimensions(
        report,
        lexical_findings,
        lexical_checked=word_idx > 0,
    )
    lexical_errors = [f for f in lexical_findings if _code_and_severity(f)[1] == "error"]
    lexical_warnings = [f for f in lexical_findings if _code_and_severity(f)[1] in {"warning", "warn"}]
    lexical_notes = [f for f in lexical_findings if _code_and_severity(f)[1] == "info"]

    rights = {
        "scripture_translation": book.scripture.translation or "Public Domain",
        "publisher_profile": chosen_profile or "custom",
        "copyright_notice": book.scripture.copyright_notice.strip() or "No copyright notice specified.",
        "provenance": f"Exported from open-bible-magazine-builder ({book.path.name}).",
    }
    if book.license.strip():
        rights["license"] = book.license.strip()

    study = {
        "osf_version": "1.0",
        "id": study_id,
        "title": book.title,
        "subtitle": book.subtitle or "",
        "series": book.series or "Open Bible Studies",
        "study_number": book.study_number or 1,
        "edition": book.edition or "2.0",
        "language": book.language or "en",
        "summary": book.subtitle or f"Exported from {book.title} via open-bible-magazine-builder.",
        "sources": _scripture_sources(project),
        "evidence": {
            "verifier": "scripture-verify",
            "verifier_version": sv_version,
            "verified_at": source_stamp(),
            "dimensions": dimensions,
            "findings_summary": {
                "errors": len(report.errors) + len(lexical_errors),
                "warnings": len(report.warnings) + len(lexical_warnings),
                "notes": len(lexical_notes),
            },
        },
        "rights": rights,
        "topics": topics,
        "passages": passages,
        "word_studies": word_studies,
        "rabbinic_notes": rabbinic_notes,
        "ancient_parallels": [],
        "locations": [],
        "bibliography": [],
    }
    if book.authors:
        study["authors"] = list(book.authors)
    if book.date:
        study["date"] = book.date
    if book.identifier:
        study["identifier"] = book.identifier
    study["content_hash"] = content_hash(study)
    problems = [
        finding
        for finding in validate_osf_data(study, verify_hash=True)
        if str(getattr(finding, "severity", "") or "") == "error"
    ]
    if problems:
        detail = "; ".join(finding.message for finding in problems)
        raise ProjectError(f"OSF validation failed: {detail}")
    return study
