"""Scripture quotation checks delegated directly to scripture-verify."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction

from bible_mag.blocks import Graphic, Note, Prose, Takeaways, Verse, WordCards
from bible_mag.errors import ProjectError
from bible_mag.load import Project

_BLOCK_NAMES = ("verse", "word-card", "rabbis", "teachers", "takeaways", "infographic")


# Quota findings are already turned into book errors from the measured counts.
# SV504 is an advisory in the public diagnostic catalog. scripture-verify 2.2.0
# stopped emitting it; 2.3.0 restores it. It is always a warning here.
_QUOTA_CODES = {"SV501", "SV502", "SV503"}
_ERROR = "error"
_WARNING = "warning"


def _import_scripture_verify():
    """Import only the public ``scripture_verify`` package surface."""

    try:
        import scripture_verify
    except ImportError as exc:
        raise ProjectError(
            "scripture-verify>=2.0.0 is required for bible-mag check. "
            "Install it with: pip install scripture-verify"
        ) from exc
    check_compliance = getattr(scripture_verify, "check_compliance", None)
    get_profile = getattr(scripture_verify, "get_profile", None)
    if check_compliance is None or get_profile is None:
        raise ProjectError(
            "scripture-verify>=2.0.0 is required for bible-mag check. "
            "Install it with: pip install scripture-verify"
        )
    return check_compliance, get_profile


@dataclass
class Report:
    ok: bool
    book: str
    path: str
    theme: str
    chapters: int
    verse_count: int
    verse_limit: int
    verses_ok: bool
    scripture_words: int
    total_words: int
    scripture_percent: float | None
    word_percent_limit: float
    words_ok: bool
    copyright_notice_present: bool
    blocks: dict[str, int]
    translations: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    engine: str = "scripture-verify"
    profile: str | None = None
    verifier_findings: list[dict] = field(default_factory=list)
    dimensions: dict[str, str] = field(default_factory=dict)

    def summary_line(self) -> str:
        state = "PASS" if self.ok else "FAIL"
        return f"{self.book}: compliance {state}"

    def to_json(self) -> dict:
        percent = None if self.scripture_percent is None else round(self.scripture_percent, 2)
        return {
            "ok": self.ok,
            "engine": self.engine,
            "profile": self.profile,
            "book": self.book,
            "path": self.path,
            "theme": self.theme,
            "chapters": self.chapters,
            "scripture": {
                "verse_count": self.verse_count,
                "verse_limit": self.verse_limit,
                "verses_ok": self.verses_ok,
                "scripture_words": self.scripture_words,
                "total_words": self.total_words,
                "scripture_percent": percent,
                "word_percent_limit": self.word_percent_limit,
                "words_ok": self.words_ok,
                "translations": self.translations,
            },
            "copyright_notice_present": self.copyright_notice_present,
            "blocks": self.blocks,
            "warnings": self.warnings,
            "errors": self.errors,
            "verifier_findings": self.verifier_findings,
            "dimensions": self.dimensions,
        }


def _collect_project_parts(project: Project) -> tuple[str, str, dict[str, int], list[str]]:
    """Collect quoted verse text and surrounding prose separately for scripture-verify."""
    blocks = {name: 0 for name in _BLOCK_NAMES}
    translations: list[str] = []
    prose_parts: list[str] = []
    verse_parts: list[str] = []

    for chapter in project.chapters:
        if chapter.title:
            prose_parts.append(chapter.title)
        if chapter.deck:
            prose_parts.append(chapter.deck)
        for block in chapter.blocks:
            if isinstance(block, Prose):
                prose_parts.append(block.markdown)
            elif isinstance(block, Verse):
                blocks["verse"] += 1
                if block.translation and block.translation not in translations:
                    translations.append(block.translation)
                clean_quote = re.sub(r"\s+", " ", block.text or "").strip().replace('"', "'")
                verse_parts.append(f'{block.reference} ({block.translation}) "{clean_quote}"')
            elif isinstance(block, WordCards):
                blocks["word-card"] += 1
                for card in block.cards:
                    prose_parts.append(" ".join((card.term, card.transliteration, card.strongs, card.meaning)))
            elif isinstance(block, Note):
                blocks[block.kind] += 1
                prose_parts.append(" ".join((block.heading, block.source, block.body)))
            elif isinstance(block, Takeaways):
                blocks["takeaways"] += 1
                prose_parts.append(" ".join([block.heading, *block.items]))
            elif isinstance(block, Graphic):
                blocks["infographic"] += 1
                prose_parts.append(" ".join((block.title, block.eyebrow, block.caption, block.left, block.right)))
                for item in block.items:
                    prose_parts.append(f"{item.label} {item.detail}")

    prose_doc = "\n\n".join(p for p in prose_parts if p and p.strip())
    verse_doc = "\n\n".join(v for v in verse_parts if v and v.strip())
    return prose_doc, verse_doc, blocks, translations


def _over_word_percent(
    scripture_words: int,
    total_words: int,
    limit: float,
    operator: str,
) -> bool:
    """Whether ``scripture_words / total_words * 100`` breaches `limit`.

    The comparison is exact integer cross-multiplication against the limit's
    integer ratio. Rounding is not applied here; callers round only when they
    display the percentage. ``gte`` fails on the threshold. ``gt`` fails only
    above it, which is how scripture-verify treats each publisher profile.
    """

    numer, denom = Fraction(limit).as_integer_ratio()
    measured = scripture_words * 100 * denom
    threshold = numer * total_words
    if operator == "gte":
        return measured >= threshold
    return measured > threshold


def assess(project: Project, *, profile: str | None = None, allow_failing_evidence: bool = False) -> Report:
    """Delegate Scripture compliance and citation verification to scripture-verify."""

    check_compliance, get_profile = _import_scripture_verify()
    book = project.book
    prose_doc, verse_doc, blocks, translations = _collect_project_parts(project)

    resolved_profile = None
    if profile:
        try:
            resolved_profile = get_profile(profile)
        except ValueError as exc:
            raise ProjectError(str(exc)) from exc

    max_verses = resolved_profile.max_verses if resolved_profile else book.scripture.verse_limit
    max_percent = resolved_profile.max_percent if resolved_profile else book.scripture.word_percent_limit

    # Quoted verses and surrounding prose are parsed once each. The full body is
    # those two documents joined by a blank line, which adds no words and stops
    # a quotation from being associated across the join, so the word total is
    # the sum of the two parsed results.
    sv_quoted = check_compliance(
        verse_doc,
        str(book.path),
        max_verses=None if resolved_profile else max_verses,
        max_percent=100.0,
        require_copyright=False,
        profile=resolved_profile,
    )
    sv_prose = check_compliance(
        prose_doc,
        str(book.path),
        max_verses=999_999,
        max_percent=100.0,
        require_copyright=False,
        profile=resolved_profile,
    )

    errors = project.structural_errors[:]
    warnings: list[str] = []

    notice = book.scripture.copyright_notice.strip()
    copyright_ok = bool(notice)
    if not copyright_ok:
        errors.append(
            "Scripture copyright notice is missing. Set scripture.copyright_notice in the book file."
        )

    verse_count = sv_quoted.verse_occurrences
    verses_ok = not sv_quoted.over_verse_limit
    if not verses_ok:
        errors.append(
            f"Scripture verse count {verse_count} exceeds the limit of {max_verses}."
        )

    total_words = sv_quoted.total_words + sv_prose.total_words
    scripture_words = sv_quoted.scripture_words
    if total_words == 0:
        percent = None
        words_ok = False
        errors.append("The book has no words to measure against the Scripture percentage cap.")
    else:
        percent = scripture_words / total_words * 100
        operator = resolved_profile.percent_operator if resolved_profile is not None else "gt"
        words_ok = not _over_word_percent(scripture_words, total_words, max_percent, operator)
        if not words_ok:
            errors.append(
                f"Scripture is {percent:.2f}% of the book, above the {max_percent:g}% cap."
            )

    lexical_findings = _strongs_findings(project)
    all_sv_findings = [*sv_quoted.findings, *sv_prose.findings, *lexical_findings]
    from bible_mag.export_osf import _dimension_codes

    _, lexical_codes, _, _ = _dimension_codes()
    seen_msgs: set[tuple[str, str, str]] = set()
    for finding in all_sv_findings:
        code = str(getattr(finding, "code", "") or "")
        severity = str(getattr(finding, "severity", "") or "")
        message = str(getattr(finding, "message", "") or "")
        if code in _QUOTA_CODES:
            continue
        if code == "SV504":
            # The catalog level is warning on both 2.2.0 and 2.3.0. A build that
            # emits SV504 as an error still must not fail the book.
            severity = _WARNING
            if not message:
                message = "Selected publisher profile restricts AI/LLM usage and requires express licensing."
        located = _located_finding(finding, code, message)
        key = (code, message, located)
        if key in seen_msgs:
            continue
        seen_msgs.add(key)
        lexical = getattr(finding, "verifier", "") == "strongs" or code in lexical_codes
        if severity == _ERROR and lexical and allow_failing_evidence:
            warnings.append(located)
        elif severity == _ERROR:
            errors.append(located)
        elif severity == _WARNING:
            warnings.append(located)

    if notice and book.scripture.translation:
        if book.scripture.translation.lower() not in notice.lower():
            warnings.append(
                "The copyright notice does not mention the configured translation "
                f"({book.scripture.translation})."
            )
    for translation in translations:
        if notice and translation.lower() not in notice.lower():
            warnings.append(f"A verse is marked {translation}, which the copyright notice does not mention.")

    from bible_mag.export_osf import evidence_dimensions
    from types import SimpleNamespace

    dimensions = evidence_dimensions(
        SimpleNamespace(
            verses_ok=verses_ok,
            words_ok=words_ok,
            copyright_notice_present=copyright_ok,
            verifier_findings=[finding.to_dict() for finding in all_sv_findings],
        ),
        lexical_findings,
        lexical_checked=any(isinstance(block, WordCards) for chapter in project.chapters for block in chapter.blocks),
    )

    return Report(
        ok=not errors,
        book=book.title,
        path=str(book.path),
        theme=book.theme_name,
        chapters=len(project.chapters),
        verse_count=verse_count,
        verse_limit=max_verses,
        verses_ok=verses_ok,
        scripture_words=scripture_words,
        total_words=total_words,
        scripture_percent=percent,
        word_percent_limit=max_percent,
        words_ok=words_ok,
        copyright_notice_present=copyright_ok,
        blocks=blocks,
        translations=translations,
        errors=errors,
        warnings=warnings,
        engine="scripture-verify",
        profile=resolved_profile.id if resolved_profile else None,
        verifier_findings=[f.to_dict() for f in all_sv_findings],
        dimensions=dimensions,
    )


def _strongs_findings(project: Project) -> list:
    """Strong's findings for each word card, tagged with that card's path:line."""

    try:
        from scripture_verify import check_strongs
    except ImportError:
        return []
    found = []
    for chapter in project.chapters:
        for block in chapter.blocks:
            if not isinstance(block, WordCards):
                continue
            for card in block.cards:
                raw = (card.strongs or "").strip()
                if not raw:
                    continue
                cue = "Greek" if raw.upper().startswith("G") or card.language == "el" else "Hebrew"
                for finding in check_strongs(f"{cue} {raw}", chapter.path.as_posix()):
                    finding.line = block.line
                    finding.column = 1
                    found.append(finding)
    return found


def _located_finding(finding, code: str, message: str) -> str:
    path = str(getattr(finding, "path", "") or "")
    line = getattr(finding, "line", None)
    if path and line:
        prefix = f"{path}:{line}: "
    elif path:
        prefix = f"{path}: "
    else:
        prefix = ""
    body = f"[{code}] {message}" if code else message
    return prefix + body


def format_report(report: Report) -> str:
    """Plain-text pass/fail report for the terminal."""

    def flag(passed: bool) -> str:
        return "PASS" if passed else "FAIL"

    percent_text = "n/a" if report.scripture_percent is None else f"{report.scripture_percent:.2f}%"
    block_total = sum(report.blocks.values())
    lines = [
        f"Open Bible Magazine compliance (engine: {report.engine})",
        "",
        f"  Book                  {report.book}",
        f"  Theme                 {report.theme}",
        f"  Chapters              {report.chapters}",
    ]
    if report.profile:
        lines.append(f"  Publisher profile     {report.profile}")
    lines.extend(
        [
            "",
            f"  Scripture verses      {report.verse_count} / {report.verse_limit:<6}  {flag(report.verses_ok)}",
            (
                f"  Scripture words       {percent_text} / {report.word_percent_limit:g}%"
                f"   {flag(report.words_ok)}"
            ),
            (
                "  Copyright notice      "
                + ("present" if report.copyright_notice_present else "missing")
                + f"     {flag(report.copyright_notice_present)}"
            ),
            f"  Callout blocks        {block_total} checked    {flag(not _block_errors(report))}",
            "",
            f"  Result                {flag(report.ok)}",
        ]
    )
    if report.errors:
        lines.append("")
        lines.extend(f"  - {error}" for error in report.errors)
    if report.warnings:
        lines.append("")
        lines.append("  Warnings")
        lines.extend(f"  - {warning}" for warning in report.warnings)
    return "\n".join(lines)


def _block_errors(report: Report) -> bool:
    markers = (
        "directive",
        "verse block",
        "word card",
        "takeaways",
        "infographic",
        "closing ':::'",
        "rabbis block",
        "teachers block",
        "unknown directive",
    )
    return any(any(marker in error.lower() for marker in markers) for error in report.errors)
