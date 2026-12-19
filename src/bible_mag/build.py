"""Compile a book project to HTML and PDF."""

from __future__ import annotations

from pathlib import Path

from bible_mag.compliance import Report
from bible_mag.load import Project, load_project
from bible_mag.preflight import atomic_publish, preflight
from bible_mag.render import render_html
from bible_mag.renderers import Renderer, WeasyPrintRenderer


def prepare(book_path: Path, *, skip_check: bool = False) -> tuple[Project, Report, str]:
    """Load a project, assess it, and render HTML.

    Quota and copyright failures stop the build unless `skip_check` is set.
    Broken directives, missing files, and invalid themes always stop the build,
    because there is no reliable book to print.
    """

    project = load_project(book_path)
    report = preflight(project, skip_check=skip_check)
    return project, report, render_html(project)


def build_pdf(
    book_path: Path,
    output: Path,
    *,
    skip_check: bool = False,
    html_path: Path | None = None,
    renderer: Renderer | None = None,
) -> Report:
    """Write a print-ready A4 PDF. Returns the compliance report.

    `renderer` defaults to :class:`bible_mag.renderers.WeasyPrintRenderer`.
    """

    _project, report, document = prepare(book_path, skip_check=skip_check)
    output = Path(output)
    engine = renderer if renderer is not None else WeasyPrintRenderer()
    base_url = Path(book_path).resolve().parent
    atomic_publish(output, lambda temporary: engine.render(document, temporary, base_url=base_url))
    if html_path is not None:
        atomic_publish(
            Path(html_path),
            lambda temporary: temporary.write_text(document, encoding="utf-8"),
        )
    return report
