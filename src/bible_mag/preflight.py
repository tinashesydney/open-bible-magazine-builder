"""Shared publication gate for PDF, EPUB, and OSF export."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from bible_mag.compliance import Report, assess
from bible_mag.errors import ComplianceError
from bible_mag.load import Project


def preflight(
    project: Project,
    *,
    profile: str | None = None,
    skip_check: bool = False,
    allow_failing_evidence: bool = False,
) -> Report:
    """Assess `project` and refuse an incomplete publication.

    Missing chapters, unclosed directives, and other structural errors always
    stop the publication. Quota and copyright failures stop it unless
    `skip_check` is set. A failed evidence dimension stops it unless
    `allow_failing_evidence` is set. The returned report is the
    scripture-verify assessment the caller can record; this function does not
    invent a passing result.
    """

    report = assess(project, profile=profile)
    # An unfinished scaffold, a missing chapter, or any other structural error
    # is not waived by --skip-check or --allow-failing-evidence.
    if project.structural_errors:
        raise ComplianceError(report)
    if _evidence_blocks(report) and not allow_failing_evidence:
        raise ComplianceError(report)
    if not report.allows_publication(
        allow_failing_evidence=allow_failing_evidence,
        skip_check=skip_check,
    ):
        raise ComplianceError(report)
    return report


def _evidence_blocks(report: Report) -> bool:
    """True when a verifier dimension failed for a reason other than the quota gate.

    Verse-count and percentage failures already set ``permissions_status`` to
    ``fail``. ``skip_check`` may still publish those. A failed lexical or
    reference dimension may not, because that is the evidence the OSF file
    would otherwise record while the command exits 0.
    """

    failed = [name for name, value in report.dimensions.items() if value == "fail"]
    if not failed:
        return False
    quota_only = failed == ["permissions_status"] and not (
        report.verses_ok and report.words_ok and report.copyright_notice_present
    )
    return not quota_only


def atomic_publish(path: Path, write) -> None:
    """Write `path` by swapping a finished temporary sibling into place.

    `write` receives the temporary path and must finish that file. `os.replace`
    runs only after `write` returns. If `write` raises, an existing `path` is
    left untouched.
    """

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    mode = _publication_mode(destination)
    descriptor, name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".partial",
        dir=destination.parent,
    )
    os.close(descriptor)
    temporary = Path(name)
    try:
        write(temporary)
        os.chmod(temporary, mode)
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _publication_mode(destination: Path) -> int:
    """Keep an existing file private, and honour the umask for a new file.

    ``mkstemp`` creates the temporary sibling as mode ``0o600``. Copying the
    destination's mode, or ``0o666`` masked by the process umask when the
    destination is new, stops a ``0600`` manuscript from becoming ``0644``.
    """

    try:
        return destination.stat().st_mode & 0o777
    except FileNotFoundError:
        current = os.umask(0)
        os.umask(current)
        return 0o666 & ~current
