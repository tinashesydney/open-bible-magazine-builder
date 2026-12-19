"""Compile a book project to HTML and PDF."""

from __future__ import annotations

from pathlib import Path

from bible_mag.compliance import Report
from bible_mag.load import Project, load_project
from bible_mag.preflight import atomic_publish, preflight
from bible_mag.render import render_html
from bible_mag.presets import get_preset
from bible_mag.renderers import Renderer, WeasyPrintRenderer, supported_pdf_variants


def prepare(
    book_path: Path,
    *,
    skip_check: bool = False,
    preset: str | None = None,
    profile: str | None = None,
    allow_failing_evidence: bool = False,
) -> tuple[Project, Report, str]:
    """Load a project, assess it, and render HTML.

    Quota and copyright failures stop the build unless `skip_check` is set.
    Broken directives, missing files, and invalid themes always stop the build,
    because there is no reliable book to print.
    """

    project = load_project(book_path)
    report = preflight(
        project,
        profile=profile or project.book.profile or None,
        skip_check=skip_check,
        allow_failing_evidence=allow_failing_evidence,
    )
    chosen = preset or project.book.preset or "a4"
    return project, report, render_html(project, preset=chosen)


def build_pdf(
    book_path: Path,
    output: Path,
    *,
    skip_check: bool = False,
    html_path: Path | None = None,
    renderer: Renderer | None = None,
    preset: str | None = None,
    pdf_variant: str | None = None,
    profile: str | None = None,
    allow_failing_evidence: bool = False,
) -> Report:
    """Write a print-ready A4 PDF. Returns the compliance report.

    `renderer` defaults to :class:`bible_mag.renderers.WeasyPrintRenderer`.
    """

    _project, report, document = prepare(
        book_path,
        skip_check=skip_check,
        preset=preset,
        profile=profile,
        allow_failing_evidence=allow_failing_evidence,
    )
    output = Path(output)
    engine = renderer if renderer is not None else WeasyPrintRenderer()
    base_url = Path(book_path).resolve().parent
    page = get_preset(preset or _project.book.preset or "a4")

    def _render(temporary: Path) -> None:
        if isinstance(engine, WeasyPrintRenderer):
            # Screen presets have no bleed. Tagged PDF/UA is their default.
            # Bleed presets stay untagged unless the caller names a variant,
            # so a print PDF/X job is not rewritten as PDF/UA.
            screen = page.bleed_top == "0" and page.bleed_outer == "0" and page.bleed_bottom == "0"
            chosen = pdf_variant or (
                "pdf/ua-1" if screen and "pdf/ua-1" in supported_pdf_variants() else None
            )
            if chosen:
                engine.render(document, temporary, base_url=base_url, pdf_variant=chosen)
                return
        elif pdf_variant:
            engine.render(document, temporary, base_url=base_url, pdf_variant=pdf_variant)
            return
        engine.render(document, temporary, base_url=base_url)

    atomic_publish(output, _render)
    if html_path is not None:
        atomic_publish(
            Path(html_path),
            lambda temporary: temporary.write_text(document, encoding="utf-8"),
        )
    return report
