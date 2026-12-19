"""Command-line interface for bible-mag."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from bible_mag import __version__
from bible_mag.errors import ComplianceError, ProjectError
from bible_mag.presets import PRESETS
from bible_mag.renderers import RendererUnavailable
from bible_mag.themes import THEMES


def main(argv: list[str] | None = None) -> int:
    """Run the CLI. Returns a process exit code."""

    parser = _parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ProjectError, RendererUnavailable) as exc:
        hint = _next_command(args)
        if getattr(args, "json", False):
            payload = {"ok": False, "errors": [str(exc)], "warnings": []}
            if hint:
                payload["next"] = hint
            print(json.dumps(payload, indent=2))
        else:
            print(f"bible-mag: {exc}", file=sys.stderr)
            if hint:
                print(f"Next: {hint}", file=sys.stderr)
        return 2
    except ComplianceError as exc:
        from bible_mag.compliance import format_report

        hint = _next_command(args)
        if getattr(args, "json", False):
            payload = exc.report.to_json()
            if hint:
                payload["next"] = hint
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print(format_report(exc.report), file=sys.stderr)
            if hint:
                print(f"Next: {hint}", file=sys.stderr)
        return 1
    except FileExistsError as exc:
        print(f"bible-mag: {exc}", file=sys.stderr)
        return 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bible-mag",
        description="Turn Markdown Bible study notes into a magazine-style A4 PDF, an EPUB 3 book, or an OSF v1 study.",
    )
    parser.add_argument("--version", action="version", version=f"bible-mag {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    init = commands.add_parser("init", help="scaffold a new teaching book")
    init.add_argument("directory", type=Path, help="folder to create")
    init.add_argument("--theme", default="navy-gold", choices=sorted(THEMES), help="built-in theme")
    init.add_argument("--title", default=None, help="book title")
    init.add_argument("--author", default=None, help="author written into authors and the byline")
    init.add_argument("--translation", default=None, help="scripture translation label, such as KJV")
    init.add_argument("--profile", default=None, help="scripture-verify publisher profile to record")
    init.add_argument("--preset", default=None, choices=sorted(PRESETS), help="print preset")
    init.add_argument(
        "--ci",
        choices=("github",),
        default=None,
        help="write a starter continuous-integration workflow",
    )
    init.add_argument("--force", action="store_true", help="overwrite scaffold files in a non-empty folder")
    init.set_defaults(func=_cmd_init)

    importer = commands.add_parser("import", help="import a Scripture source into book Markdown")
    import_commands = importer.add_subparsers(dest="source", required=True)
    usfm = import_commands.add_parser("usfm", help="convert a USFM file (\\id, \\c, \\v, \\p, \\q) into book Markdown")
    usfm.add_argument("file", type=Path, help="USFM file to read")
    usfm.add_argument("-o", "--output", type=Path, default=None, help="Markdown file to write (stdout when omitted)")
    usfm.set_defaults(func=_cmd_import_usfm)

    check = commands.add_parser("check", help="run Scripture compliance checks via scripture-verify")
    check.add_argument("book", type=Path, help="path to book.yaml")
    check.add_argument("--profile", default=None, help="optional scripture-verify publisher profile (e.g. crossway-esv-2025)")
    check.add_argument("--json", action="store_true", help="print the report as JSON")
    check.add_argument(
        "--allow-failing-evidence",
        action="store_true",
        help="exit 0 when an evidence dimension fails and no other check fails",
    )
    check.set_defaults(func=_cmd_check)

    doctor = commands.add_parser("doctor", help="check the local print and verification toolchain")
    doctor.add_argument("--json", action="store_true", help="print the report as JSON")
    doctor.set_defaults(func=_cmd_doctor)

    export = commands.add_parser("export", help="export a teaching book to OSF v1 JSON or EPUB 3")
    export.add_argument("book", type=Path, help="path to book.yaml")
    export.add_argument(
        "--format",
        choices=("osf", "epub"),
        default="osf",
        help="export format: osf (default) or epub",
    )
    export.add_argument("--profile", default=None, help="optional publisher profile for OSF evidence")
    export.add_argument(
        "--allow-failing-evidence",
        action="store_true",
        help="write the file even when an evidence dimension is fail",
    )
    export.add_argument(
        "--explorer-compatible",
        action="store_true",
        help="accepted for compatibility; every OSF export enforces the 5000000 byte limit",
    )
    export.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="output path (OSF: this file, or stdout when omitted; EPUB: this file, or book.epub beside book.yaml)",
    )
    export.set_defaults(func=_cmd_export)

    build = commands.add_parser("build", help="compile a book to a print-ready PDF")
    build.add_argument("book", type=Path, help="path to book.yaml")
    build.add_argument("-o", "--output", type=Path, required=True, help="PDF file to write")
    build.add_argument("--html", type=Path, help="also write the intermediate HTML")
    build.add_argument(
        "--skip-check",
        action="store_true",
        help="build even when verse-count, percentage, or copyright checks fail",
    )
    build.add_argument("--json", action="store_true", help="print the compliance report as JSON")
    build.add_argument(
        "--renderer",
        choices=("weasyprint", "typst"),
        default="weasyprint",
        help="print backend (default: weasyprint; typst is optional)",
    )
    build.add_argument(
        "--preset",
        choices=sorted(PRESETS),
        default=None,
        help="page preset: a4, a5, letter, kdp-6x9, or ingram-6x9",
    )
    build.add_argument(
        "--pdf-variant",
        dest="pdf_variant",
        default=None,
        help="optional WeasyPrint PDF variant, such as pdf/x-1a, pdf/x-3, or pdf/x-4",
    )
    build.add_argument("--profile", default=None, help="optional scripture-verify publisher profile")
    build.add_argument(
        "--allow-failing-evidence",
        action="store_true",
        help="build even when an evidence dimension is fail",
    )
    build.set_defaults(func=_cmd_build)
    return parser


def _cmd_init(args: argparse.Namespace) -> int:
    from bible_mag.scaffold import init_project

    book = init_project(
        args.directory,
        theme=args.theme,
        force=args.force,
        title=args.title,
        author=args.author,
        translation=args.translation,
        profile=args.profile,
        preset=args.preset,
        ci=args.ci,
    )
    print(f"Created {book}")
    print(f"  bible-mag check {book}")
    print(f"  bible-mag export {book} --format osf -o {args.directory / 'study.osf.json'}")
    print(f"  bible-mag export {book} --format epub -o {args.directory / 'book.epub'}")
    print(f"  bible-mag build {book} -o {args.directory / 'book.pdf'}")
    return 0


def _cmd_import_usfm(args: argparse.Namespace) -> int:
    from bible_mag.preflight import atomic_publish
    from bible_mag.usfm import import_usfm_file

    markdown = import_usfm_file(args.file)
    if args.output is not None:
        atomic_publish(args.output, lambda path: path.write_text(markdown, encoding="utf-8"))
        print(f"Wrote {args.output}")
    else:
        sys.stdout.write(markdown)
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    from bible_mag.doctor import doctor_report, format_doctor

    report = doctor_report()
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(format_doctor(report))
    return 0 if report["ok"] else 1


def _cmd_check(args: argparse.Namespace) -> int:
    from bible_mag.compliance import assess, format_report
    from bible_mag.load import load_project

    project = load_project(args.book)
    report = assess(
        project,
        profile=args.profile or project.book.profile or None,
        allow_failing_evidence=args.allow_failing_evidence,
    )
    publishable = report.allows_publication(allow_failing_evidence=args.allow_failing_evidence)
    hint = _next_command(args) if not publishable else ""
    if args.json:
        payload = report.to_json()
        if hint:
            payload["next"] = hint
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(format_report(report))
        if hint:
            print(f"Next: {hint}", file=sys.stderr)
    return 0 if publishable else 1


def _cmd_export(args: argparse.Namespace) -> int:
    from bible_mag.load import load_project
    from bible_mag.preflight import atomic_publish

    project = load_project(args.book)
    if args.format == "epub":
        from bible_mag.export_epub import export_project_to_epub

        output = args.output if args.output is not None else args.book.with_suffix(".epub")
        export_project_to_epub(
            project,
            output,
            profile=args.profile,
            allow_failing_evidence=args.allow_failing_evidence,
        )
        print(f"Exported EPUB 3 to {output}")
        return 0
    from bible_mag.export_osf import export_osf_bytes

    payload = export_osf_bytes(
        project,
        profile=args.profile,
        explorer_compatible=args.explorer_compatible,
        allow_failing_evidence=args.allow_failing_evidence,
    )
    if args.output is not None:
        atomic_publish(args.output, lambda path: path.write_bytes(payload))
        print(f"Exported OSF v1 study to {args.output}")
    else:
        sys.stdout.buffer.write(payload)
    return 0


def _next_command(args: argparse.Namespace) -> str:
    """Command to run after a failed check or export."""

    book = getattr(args, "book", None)
    command = getattr(args, "command", "")
    if book is None or command not in {"check", "export"}:
        return ""
    if command == "export":
        return f"bible-mag check {book}"
    return f"bible-mag check {book}"


def _cmd_build(args: argparse.Namespace) -> int:
    from bible_mag.build import build_pdf
    from bible_mag.renderers import get_renderer

    report = build_pdf(
        args.book,
        args.output,
        skip_check=args.skip_check,
        html_path=args.html,
        renderer=get_renderer(args.renderer),
        preset=args.preset,
        pdf_variant=args.pdf_variant,
        profile=args.profile,
        allow_failing_evidence=args.allow_failing_evidence,
    )
    if args.json:
        payload = report.to_json()
        payload["output"] = str(args.output)
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"Built {args.output}")
        percent = report.scripture_percent
        percent_text = "n/a" if percent is None else f"{percent:.2f}%"
        print(f"  verses {report.verse_count} / {report.verse_limit}")
        print(f"  scripture words {percent_text}")
    return 0
