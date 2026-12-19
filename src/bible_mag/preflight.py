"""Shared publication gate for PDF, EPUB, and OSF export."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from bible_mag.compliance import Report, assess
from bible_mag.errors import ComplianceError
from bible_mag.load import Project


def preflight(project: Project, *, profile: str | None = None, skip_check: bool = False) -> Report:
    """Assess `project` and refuse an incomplete publication.

    Missing chapters, unclosed directives, and other structural errors always
    stop the publication. Quota and copyright failures stop it unless
    `skip_check` is set. The returned report is the scripture-verify assessment
    the caller can record; this function does not invent a passing result.
    """

    report = assess(project, profile=profile)
    if project.structural_errors or (not report.ok and not skip_check):
        raise ComplianceError(report)
    return report


def atomic_publish(path: Path, write) -> None:
    """Write `path` by swapping a finished temporary sibling into place.

    `write` receives the temporary path and must finish that file. `os.replace`
    runs only after `write` returns. If `write` raises, an existing `path` is
    left untouched.
    """

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".partial",
        dir=destination.parent,
    )
    os.close(descriptor)
    temporary = Path(name)
    try:
        write(temporary)
        os.chmod(temporary, 0o644)
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
