"""Command-line interface for bible-mag."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from bible_mag import __version__
from bible_mag.build import build_pdf
from bible_mag.compliance import assess, format_report
from bible_mag.errors import ComplianceError, ProjectError
from bible_mag.export_epub import export_project_to_epub
from bible_mag.export_osf import export_project_to_osf
from bible_mag.load import load_project
from bible_mag.preflight import atomic_publish
from bible_mag.renderers import RendererUnavailable, get_renderer
from bible_mag.scaffold import init_project
from bible_mag.themes import THEMES


def main(argv: list[str] | None = None) -> int:
    """Run the CLI. Returns a process exit code."""

    parser = _parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ProjectError, RendererUnavailable) as exc:
        if getattr(args, "json", False):
            print(json.dumps({"ok": False, "errors": [str(exc)], "warnings": []}, indent=2))
        else:
            print(f"bible-mag: {exc}", file=sys.stderr)
        return 2
    except ComplianceError as exc:
        if getattr(args, "json", False):
            print(json.dumps(exc.report.to_json(), indent=2, ensure_ascii=False))
        else:
            print(format_report(exc.report), file=sys.stderr)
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
    init.add_argument("--force", action="store_true", help="overwrite scaffold files in a non-empty folder")
    init.set_defaults(func=_cmd_init)

    check = commands.add_parser("check", help="run Scripture compliance checks via scripture-verify")
    check.add_argument("book", type=Path, help="path to book.yaml")
    check.add_argument("--profile", default=None, help="optional scripture-verify publisher profile (e.g. crossway-esv-2025)")
    check.add_argument("--json", action="store_true", help="print the report as JSON")
    check.set_defaults(func=_cmd_check)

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
    build.set_defaults(func=_cmd_build)
    return parser


def _cmd_init(args: argparse.Namespace) -> int:
    book = init_project(args.directory, theme=args.theme, force=args.force)
    print(f"Created {book}")
    print(f"  bible-mag check {book}")
    print(f"  bible-mag export {book} --format osf -o {args.directory / 'study.osf.json'}")
    print(f"  bible-mag export {book} --format epub -o {args.directory / 'book.epub'}")
    print(f"  bible-mag build {book} -o {args.directory / 'book.pdf'}")
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    report = assess(load_project(args.book), profile=args.profile)
    if args.json:
        print(json.dumps(report.to_json(), indent=2, ensure_ascii=False))
    else:
        print(format_report(report))
    return 0 if report.ok else 1


def _cmd_export(args: argparse.Namespace) -> int:
    project = load_project(args.book)
    if args.format == "epub":
        output = args.output if args.output is not None else args.book.with_suffix(".epub")
        export_project_to_epub(project, output, profile=args.profile)
        print(f"Exported EPUB 3 to {output}")
        return 0
    study = export_project_to_osf(project, profile=args.profile)
    rendered = json.dumps(study, indent=2, ensure_ascii=False) + "\n"
    if args.output is not None:
        atomic_publish(args.output, lambda path: path.write_text(rendered, encoding="utf-8"))
        print(f"Exported OSF v1 study to {args.output}")
    else:
        sys.stdout.write(rendered)
    return 0


def _cmd_build(args: argparse.Namespace) -> int:
    report = build_pdf(
        args.book,
        args.output,
        skip_check=args.skip_check,
        html_path=args.html,
        renderer=get_renderer(args.renderer),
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
