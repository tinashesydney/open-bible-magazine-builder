"""Export a bible-mag Project to Open Study Format (OSF v1) JSON."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from bible_mag.blocks import Note, Verse, WordCard, WordCards
from bible_mag.errors import ProjectError
from bible_mag.jcs import content_hash
from bible_mag.load import Project
from bible_mag.osis import osis_book
from bible_mag.preflight import preflight
from bible_mag.references import ReferenceError, iter_ranges
from bible_mag.repro import source_stamp

# A Strong's identifier is the whole field: letter plus at most five digits.
# Internal whitespace is not removed, so `G27 17` is not repaired into `G2717`.
# Six digits (`G999999`, `G100000`) are not a match the prose recogniser can see.
_STRONGS_FIELD = re.compile(r"([HG])(0*)([1-9]\d{0,4})\Z")
_BLANK_URI_KEYS = frozenset({"source_url", "url", "license_url"})

# covenant-explorer rejects an OSF document above this UTF-8 size.
EXPLORER_UTF8_LIMIT = 5_000_000
# scripture-verify rejects nesting deeper than this many containers.
OSF_MAX_DEPTH = 32

# OSF v1 `rights.scripture_translation` is one string, not a list. When the
# passages do not share a label, the document uses this value and each
# passage keeps its own `translation`. It is not a claim that the text is
# public domain.
MIXED_SCRIPTURE_TRANSLATION = "mixed"


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (value or "study").lower()).strip("-")
    return cleaned or "study"


def _book_from_ref(reference: str) -> str:
    match = re.match(r"^((?:[1-3]\s+)?[A-Za-z][A-Za-z\s]+?)\s+\d", reference.strip())
    if match:
        return match.group(1).strip()
    return reference.strip().split(" ")[0] or "Scripture"


def _canonical_strongs(raw: str) -> str | None:
    """Return H/G plus the integer, or None when `raw` is not only that identifier.

    Leading zeros are dropped (`H01288` is `H1288`). Internal whitespace, a
    trailing letter, and a digit run longer than five are rejected. The numeric
    range and the Greek denylist are checked by ``check_strongs`` on this exact
    canonical value, so a denied number such as ``G2717`` still round-trips
    into an export that records a failed lexical dimension.
    """

    text = (raw or "").strip().upper()
    if not text or any(char.isspace() for char in text):
        return None
    match = _STRONGS_FIELD.fullmatch(text)
    if match is None:
        return None
    digits = match.group(2) + match.group(3)
    if len(digits) > 5:
        return None
    number = int(match.group(3))
    if number < 1:
        return None
    return f"{match.group(1)}{number}"


def classify_strongs(card: WordCard, path: str, line: int) -> tuple[str | None, list]:
    """Validate the identifier and the gloss OSF verification will see.

    The probe is ``gloss (H1234)``, which is the string ``osf verify`` builds
    from ``steps[].gloss`` and ``steps[].strong``. A card that check accepts
    and verify warns on is a disagreement; this function uses that one probe.
    """

    from scripture_verify import check_strongs
    from scripture_verify.diagnostics import emitted_severity
    from scripture_verify.models import Finding

    raw = (card.strongs or "").strip()

    def malformed(message: str) -> Finding:
        return Finding(
            verifier="strongs",
            severity=emitted_severity("SV305"),
            code="SV305",
            message=message,
            path=path,
            line=line,
            column=1,
            ref=raw,
        )

    if not raw:
        return None, [
            malformed(
                f"word card {card.term!r} has no Strong's number. "
                "The identifier is not invented or repaired, and it is not replaced with H1."
            )
        ]
    canonical = _canonical_strongs(raw)
    if canonical is None:
        return None, [malformed(f"Malformed Strong's number {raw!r}.")]
    gloss = (card.meaning or "").strip()
    probe = f"{gloss} ({canonical})" if gloss else canonical
    findings = []
    for finding in check_strongs(probe, path):
        finding.line = line
        finding.column = 1
        findings.append(finding)
    return canonical, findings


def _code_and_severity(finding) -> tuple[str, str]:
    if isinstance(finding, dict):
        return str(finding.get("code") or ""), str(finding.get("severity") or "")
    return str(getattr(finding, "code", "") or ""), str(getattr(finding, "severity", "") or "")


def _as_finding(item):
    """Adapt a dict or checker object to the Finding shape ``derive_dimensions`` reads."""

    from scripture_verify.models import Finding

    if isinstance(item, Finding):
        return item
    if isinstance(item, dict):
        code = str(item.get("code") or "")
        severity = str(item.get("severity") or "")
        message = str(item.get("message") or "")
        verifier = str(item.get("verifier") or "scripture")
    else:
        code = str(getattr(item, "code", "") or "")
        severity = str(getattr(item, "severity", "") or "")
        message = str(getattr(item, "message", "") or "")
        verifier = str(getattr(item, "verifier", "") or "scripture")
    return Finding(verifier=verifier, severity=severity, message=message, code=code)


def evidence_dimensions(report, lexical_findings, *, lexical_checked: bool) -> dict[str, str]:
    """Build OSF evidence dimensions with scripture-verify's ``derive_dimensions``.

    Scripture findings score reference and permissions. Strong's findings score
    lexical status only when word cards were checked. Quotation text is not
    compared with an edition, and no Sefaria probe is run, so those dimensions
    stay ``not_checked``. A book that misses its own verse, percentage, or
    copyright gate still records ``permissions_status: fail``. An error whose
    code is empty or outside the diagnostic catalogue is an internal error.
    It is not scored as a lexical failure.
    """

    from scripture_verify import derive_dimensions
    from scripture_verify.diagnostics import DIAGNOSTICS

    combined = list(report.verifier_findings) + list(lexical_findings)
    for item in combined:
        code, severity = _code_and_severity(item)
        if severity != "error" or code in DIAGNOSTICS:
            continue
        if isinstance(item, dict):
            message = str(item.get("message") or "")
        else:
            message = str(getattr(item, "message", "") or "")
        label = code or "empty code"
        raise ProjectError(
            "Uncoded diagnostic is not a lexical or reference failure "
            f"({label}): {message}".rstrip()
        )
    findings = [_as_finding(item) for item in combined]
    dimensions = derive_dimensions(
        findings,
        scripture=True,
        sefaria=False,
        strongs=lexical_checked,
        offline=False,
    )
    if not (report.verses_ok and report.words_ok and report.copyright_notice_present):
        dimensions["permissions_status"] = "fail"
    return dimensions


def _translations_used(project: Project) -> list[str]:
    from bible_mag.blocks import Prose
    from bible_mag.compliance import explicit_translation_labels

    found: list[str] = []
    default = (project.book.scripture.translation or "").strip()
    prose: list[str] = []
    for chapter in project.chapters:
        for block in chapter.blocks:
            if isinstance(block, Verse):
                label = (block.translation or default).strip()
                if label and label not in found:
                    found.append(label)
            elif isinstance(block, Prose):
                prose.append(block.markdown)
    for label in explicit_translation_labels("\n\n".join(prose)):
        if label not in found:
            found.append(label)
    if not found and default:
        found.append(default)
    return found


def _scripture_sources(project: Project, allocator: _IdAllocator | None = None) -> list[dict]:
    sources: list[dict] = []
    labels = _translations_used(project)
    fallback = not labels
    if fallback:
        labels = ["Scripture"]
    for label in labels:
        base = "scripture" if fallback else _slug(label)
        source_id = allocator.allocate(base) if allocator is not None else base
        sources.append({"id": source_id, "label": label, "type": "scripture"})
    return sources


class _IdAllocator:
    """Issue unique OSF ids without colliding a repeat suffix with a range id.

    Every natural passage id and the study id are reserved before any suffix
    is chosen. A repeated citation keeps ``base-2`` when that string is free.
    When the suffix is already a reserved passage or study id, the allocator
    uses ``base-occ-2`` (then ``base-occ-3``, and so on).
    """

    def __init__(self, reserved: set[str]) -> None:
        self.reserved = set(reserved)
        self.used: set[str] = set()
        self._counts: dict[str, int] = {}

    def claim(self, ident: str) -> None:
        self.used.add(ident)

    def allocate(self, base: str) -> str:
        key = base or "item"
        seen = self._counts.get(key, 0) + 1
        self._counts[key] = seen
        if seen == 1 and key not in self.used:
            chosen = key
        else:
            suffix = seen if seen > 1 else 2
            numbered = f"{key}-{suffix}"
            if numbered not in self.used and numbered not in self.reserved:
                chosen = numbered
            else:
                chosen = self._occurrence(key, suffix)
        self.used.add(chosen)
        return chosen

    def _occurrence(self, key: str, number: int) -> str:
        while True:
            candidate = f"{key}-occ-{number}"
            if candidate not in self.used and candidate not in self.reserved:
                return candidate
            number += 1


@dataclass
class _PendingTopic:
    base: str
    number: str
    title: str
    summary: str


@dataclass
class _PendingPassage:
    base: str
    reference: str
    identity: dict[str, str]
    translation: str
    text: str
    deck: str
    topic_index: int


@dataclass
class _PendingWord:
    base: str
    passage_index: int | None
    card: WordCard
    strong: str
    role: str


@dataclass
class _PendingNote:
    base: str
    passage_index: int | None
    topic_index: int
    block: Note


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


def osf_document_text(study: dict) -> str:
    """JSON text written for an OSF export, including the trailing newline."""

    return json.dumps(study, indent=2, ensure_ascii=False) + "\n"


def osf_document_bytes(study: dict) -> bytes:
    """UTF-8 bytes of :func:`osf_document_text`. Encode a study only once."""

    return osf_document_text(study).encode("utf-8")


def _omit_blank_optional_urls(value):
    """Drop optional URI keys whose value is empty or only whitespace.

    OSF v1 makes ``source_url`` optional and rejects ``""``. Absence and an
    empty string are different canonical documents, so the generator omits
    the key instead of emitting a sentinel.
    """

    if isinstance(value, list):
        return [_omit_blank_optional_urls(item) for item in value]
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            if key in _BLANK_URI_KEYS and isinstance(item, str) and not item.strip():
                continue
            cleaned[key] = _omit_blank_optional_urls(item)
        return cleaned
    return value


def _nfc_tree(value):
    """Normalize every text string to Unicode NFC before hashing or writing."""

    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, list):
        return [_nfc_tree(item) for item in value]
    if isinstance(value, dict):
        return {
            unicodedata.normalize("NFC", key) if isinstance(key, str) else key: _nfc_tree(item)
            for key, item in value.items()
        }
    return value


def osf_container_depth(text: str) -> int:
    """Maximum `{` / `[` nesting in JSON text, ignoring braces inside strings."""

    depth = 0
    maximum = 0
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in "{[":
            depth += 1
            if depth > maximum:
                maximum = depth
        elif char in "}]" and depth:
            depth -= 1
    return maximum


def enforce_osf_payload(payload: bytes) -> None:
    """Reject a document whose exact UTF-8 bytes exceed the OSF limits."""

    size = len(payload)
    if size > EXPLORER_UTF8_LIMIT:
        raise ProjectError(
            f"OSF export is {size} UTF-8 bytes, above the limit of {EXPLORER_UTF8_LIMIT}."
        )
    depth = osf_container_depth(payload.decode("utf-8"))
    if depth > OSF_MAX_DEPTH:
        raise ProjectError(
            f"OSF export nests {depth} levels, above the limit of {OSF_MAX_DEPTH}."
        )


def _require_translation(explicit: str, default: str, location: str, reference: str) -> str:
    label = (explicit or default or "").strip()
    if label:
        return label
    raise ProjectError(
        f"{location}: scripture translation is unknown for {reference}. "
        "Set scripture.translation in book.yaml or label the verse, for example '(ASV)' or '(KJV)'. "
        "Refusing to record Public Domain for unknown provenance."
    )


def _finish_osf(study: dict) -> tuple[dict, bytes]:
    """NFC-normalize, hash, serialize once, limit those bytes, and validate them."""

    try:
        import scripture_verify
    except ImportError as exc:  # pragma: no cover - export_project_to_osf checks first
        raise ProjectError("scripture-verify is required to validate an OSF export.") from exc
    validate_osf_data = scripture_verify.validate_osf_data
    normalized = _nfc_tree(_omit_blank_optional_urls(study))
    normalized["content_hash"] = content_hash(normalized)
    payload = osf_document_bytes(normalized)
    enforce_osf_payload(payload)
    parsed = json.loads(payload)
    problems = [
        finding
        for finding in validate_osf_data(parsed, verify_hash=True)
        if str(getattr(finding, "severity", "") or "") == "error"
    ]
    if problems:
        detail = "; ".join(finding.message for finding in problems)
        if len(detail) > 500:
            detail = detail[:500] + "…"
        raise ProjectError(f"OSF validation failed: {detail}")
    return parsed, payload


def write_osf_file(project: Project, output: Path, **kwargs) -> dict:
    """Validate OSF bytes, then publish them with a temp file and ``os.replace``.

    A failed export leaves an existing file in place and does not keep a
    partial document.
    """

    study, payload = export_project_to_osf_parts(project, **kwargs)
    from bible_mag.preflight import atomic_publish

    atomic_publish(Path(output), lambda temporary: temporary.write_bytes(payload))
    return study


def export_project_to_osf(
    project: Project,
    *,
    profile: str | None = None,
    skip_check: bool = False,
    explorer_compatible: bool = False,
    allow_failing_evidence: bool = False,
) -> dict:
    """Convert a loaded bible-mag Project into a validated OSF v1 dictionary."""

    return export_project_to_osf_parts(
        project,
        profile=profile,
        skip_check=skip_check,
        explorer_compatible=explorer_compatible,
        allow_failing_evidence=allow_failing_evidence,
    )[0]


def export_osf_bytes(
    project: Project,
    *,
    profile: str | None = None,
    skip_check: bool = False,
    explorer_compatible: bool = False,
    allow_failing_evidence: bool = False,
) -> bytes:
    """Return the exact UTF-8 bytes :func:`write_osf_file` publishes."""

    return export_project_to_osf_parts(
        project,
        profile=profile,
        skip_check=skip_check,
        explorer_compatible=explorer_compatible,
        allow_failing_evidence=allow_failing_evidence,
    )[1]


def export_project_to_osf_parts(
    project: Project,
    *,
    profile: str | None = None,
    skip_check: bool = False,
    explorer_compatible: bool = False,
    allow_failing_evidence: bool = False,
) -> tuple[dict, bytes]:
    """Build a study and the single UTF-8 encoding that was validated.

    ``explorer_compatible`` remains accepted. The 5,000,000 byte limit and the
    32-level nesting limit apply to every export, on the bytes that are written.
    """

    del explorer_compatible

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
    report = preflight(
        project,
        profile=chosen_profile,
        skip_check=skip_check,
        allow_failing_evidence=allow_failing_evidence,
    )
    book = project.book
    study_id = book.book_id or _slug(book.title)

    pending_topics: list[_PendingTopic] = []
    pending_passages: list[_PendingPassage] = []
    pending_words: list[_PendingWord] = []
    pending_notes: list[_PendingNote] = []
    lexical_findings: list = []
    word_idx = 0

    for ch_num, chapter in enumerate(project.chapters, start=1):
        topic_index = len(pending_topics)
        pending_topics.append(
            _PendingTopic(
                base=f"chapter-{_slug(chapter.title)}",
                number=f"{ch_num:02d}",
                title=chapter.title or f"Chapter {ch_num}",
                summary=chapter.deck or "",
            )
        )
        last_passage: int | None = None
        for block in chapter.blocks:
            if isinstance(block, Verse):
                identity = _passage_identity(block.reference)
                last_passage = len(pending_passages)
                location = f"{chapter.path.as_posix()}:{block.line}"
                pending_passages.append(
                    _PendingPassage(
                        base=identity["slug"],
                        reference=block.reference,
                        identity=identity,
                        translation=_require_translation(
                            block.translation,
                            book.scripture.translation,
                            location,
                            block.reference,
                        ),
                        text=block.text.strip(),
                        deck=chapter.deck or "",
                        topic_index=topic_index,
                    )
                )
            elif isinstance(block, WordCards):
                for card in block.cards:
                    location = f"{chapter.path.as_posix()}:{block.line}"
                    canonical, card_findings = classify_strongs(card, chapter.path.as_posix(), block.line)
                    lexical_findings.extend(card_findings)
                    if canonical is None:
                        detail = (
                            card_findings[0].message
                            if card_findings
                            else f"word card {card.term!r} has a malformed Strong's number"
                        )
                        raise ProjectError(f"{location}: {detail}")
                    strong = canonical
                    word_idx += 1
                    role = "hebrew" if strong.startswith("H") else "new-testament"
                    pending_words.append(
                        _PendingWord(
                            base=f"w-{strong.lower()}-{_slug(card.transliteration or card.term)}",
                            passage_index=last_passage,
                            card=card,
                            strong=strong,
                            role=role,
                        )
                    )
            elif isinstance(block, Note) and block.kind == "rabbis":
                if not (block.source or "").strip():
                    raise ProjectError(
                        f"{chapter.path.as_posix()}:{block.line}: rabbinic note has no source. "
                        "Suggestion: set source: to the work you are citing, "
                        "or remove the block if the note is your own."
                    )
                pending_notes.append(
                    _PendingNote(
                        base=f"r-{_slug(block.heading or block.source or 'note')}",
                        passage_index=last_passage,
                        topic_index=topic_index,
                        block=block,
                    )
                )

    if not pending_passages:
        raise ProjectError("Cannot export OSF v1 study: book contains no :::verse blocks.")

    reserved = {study_id, *(item.base for item in pending_passages)}
    allocator = _IdAllocator(reserved)
    allocator.claim(study_id)
    # Passage ids are claimed before every other id so a repeated citation
    # cannot take the natural id of a verse range, and relationships below
    # are stored with those final ids.
    passage_ids = [allocator.allocate(item.base) for item in pending_passages]
    topic_ids = [allocator.allocate(item.base) for item in pending_topics]

    topics = [
        {
            "id": topic_ids[index],
            "number": item.number,
            "title": item.title,
            "summary": item.summary,
            "themes": [],
        }
        for index, item in enumerate(pending_topics)
    ]
    passages: list[dict] = []
    for index, item in enumerate(pending_passages):
        identity = item.identity
        passage = {
            "id": passage_ids[index],
            "topic_id": topic_ids[item.topic_index],
            "reference": item.reference,
            "book": identity["book"] or _book_from_ref(item.reference),
            "translation": item.translation,
            "title": item.reference,
            "lead": item.deck,
            "text": item.text,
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

    word_studies = []
    for item in pending_words:
        linked = [] if item.passage_index is None else [passage_ids[item.passage_index]]
        card = item.card
        word_studies.append(
            {
                "id": allocator.allocate(item.base),
                "title": f"{card.transliteration or card.term} ({item.strong})",
                "summary": card.meaning,
                "relationship_type": "lexical_root",
                "keywords": [key for key in (card.transliteration, card.term) if key],
                "passage_ids": linked,
                "steps": [
                    {
                        "role": item.role,
                        "term": card.transliteration or card.term,
                        "script": card.term,
                        "transliteration": card.transliteration,
                        "strong": item.strong,
                        "gloss": card.meaning,
                        "references": [],
                    }
                ],
            }
        )
    rabbinic_notes = []
    for item in pending_notes:
        block = item.block
        linked = [] if item.passage_index is None else [passage_ids[item.passage_index]]
        note = {
            "id": allocator.allocate(item.base),
            "heading": block.heading or "Rabbinic Note",
            "citation": block.source.strip(),
            "work": block.source.strip(),
            "summary": block.body.strip(),
            "links": [],
            "passage_ids": linked,
            "topic_ids": [topic_ids[item.topic_index]],
        }
        # A book's edition is not the edition of an external rabbinic source.
        if block.edition.strip():
            note["edition"] = block.edition.strip()
        rabbinic_notes.append(note)

    dimensions = evidence_dimensions(
        report,
        lexical_findings,
        lexical_checked=word_idx > 0,
    )
    # Lexical findings are already inside the compliance report. Adding them
    # again counted one Strong's error as both an error and, once overridden,
    # a warning.
    lexical_notes = [
        finding
        for finding in report.verifier_findings
        if _code_and_severity(finding)[1] in {"info", "note"}
    ]

    labels: list[str] = []
    for item in pending_passages:
        if item.translation not in labels:
            labels.append(item.translation)
    if len(labels) == 1:
        scripture_translation = labels[0]
        provenance = f"Exported from open-bible-magazine-builder ({book.path.name})."
    else:
        scripture_translation = MIXED_SCRIPTURE_TRANSLATION
        provenance = (
            f"Exported from open-bible-magazine-builder ({book.path.name}). "
            "rights.scripture_translation is 'mixed' because the passages do not share "
            f"one translation ({', '.join(labels)}); each passage records its own translation."
        )
    notice = book.scripture.copyright_notice.strip()
    if not notice:
        raise ProjectError(
            f"{book.path.as_posix()}:1: scripture.copyright_notice is missing. "
            "Suggestion: set scripture.copyright_notice in book.yaml to the notice "
            "for the translation you quote."
        )
    rights = {
        "scripture_translation": scripture_translation,
        "publisher_profile": chosen_profile or "custom",
        "copyright_notice": notice,
        "provenance": provenance,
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
        "sources": _scripture_sources(project, allocator),
        "evidence": {
            "verifier": "scripture-verify",
            "verifier_version": sv_version,
            "verified_at": source_stamp(),
            "dimensions": dimensions,
            "findings_summary": {
                "errors": len(report.errors),
                "warnings": len(report.warnings),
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
    return _finish_osf(study)
