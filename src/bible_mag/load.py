"""Load a book.yaml project and its chapters."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from bible_mag.blocks import Chapter, parse_chapter
from bible_mag.errors import ProjectError
from bible_mag.themes import Theme, resolve_theme


@dataclass
class ScripturePolicy:
    translation: str = ""
    copyright_notice: str = ""
    verse_limit: int = 1000
    word_percent_limit: float = 50.0


@dataclass
class Book:
    path: Path
    root: Path
    title: str
    subtitle: str = ""
    series: str = ""
    edition: str = ""
    byline: str = ""
    publisher: str = "Open Bible Magazine"
    theme_name: str = "navy-gold"
    theme: Theme | None = None
    header: str = ""
    footer: str = ""
    language: str = "en"
    cover_note: str = ""
    reading_note: str = ""
    copyright: str = ""
    license: str = ""
    scripture: ScripturePolicy = field(default_factory=ScripturePolicy)
    chapter_paths: list[Path] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class Project:
    book: Book
    chapters: list[Chapter]

    @property
    def structural_errors(self) -> list[str]:
        errors = list(self.book.errors)
        for chapter in self.chapters:
            errors.extend(chapter.errors)
        return errors


def load_project(path: Path) -> Project:
    """Load `book.yaml` and every chapter it names.

    Invalid YAML or a missing book file raises :class:`ProjectError`.
    Schema and chapter problems are collected on the project so `check`
    can print them in one report.
    """

    path = Path(path)
    if not path.is_file():
        raise ProjectError(f"Book file not found: {path}")
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ProjectError(f"Could not parse {path.name}: {exc}") from exc
    except OSError as exc:
        raise ProjectError(f"Could not read {path}: {exc}") from exc
    if not isinstance(loaded, dict):
        raise ProjectError(f"{path.name} must be a YAML mapping.")

    book = _book_from_mapping(path, loaded)
    chapters: list[Chapter] = []
    for number, chapter_path in enumerate(book.chapter_paths, start=1):
        absolute = chapter_path if chapter_path.is_absolute() else book.root / chapter_path
        display = _display_path(chapter_path, book.root)
        if _escapes_book_root(chapter_path, book.root):
            book.errors.append(
                f"Chapter path escapes the book directory: {chapter_path.as_posix()}"
            )
            continue
        if not absolute.is_file():
            book.errors.append(f"Chapter file not found: {display.as_posix()}")
            continue
        try:
            text = absolute.read_text(encoding="utf-8")
        except OSError as exc:
            book.errors.append(f"Could not read {display.as_posix()}: {exc}")
            continue
        chapters.append(
            parse_chapter(
                display,
                text,
                number=number,
                default_translation=book.scripture.translation,
            )
        )
    if not book.chapter_paths:
        book.errors.append("List at least one chapter under 'chapters'.")
    return Project(book=book, chapters=chapters)


def _book_from_mapping(path: Path, raw: dict) -> Book:
    root = path.parent
    errors: list[str] = []
    title = _text(raw.get("title"))
    if not title:
        errors.append("Book title is required.")

    theme_name = _text(raw.get("theme")) or "navy-gold"
    overrides = raw.get("theme_overrides") or {}
    theme: Theme | None = None
    if overrides in (None, ""):
        overrides = {}
    if not isinstance(overrides, dict):
        errors.append("theme_overrides must be a mapping of colour names to hex values.")
        overrides = {}
    try:
        theme = resolve_theme(theme_name, overrides)
    except ValueError as exc:
        errors.append(str(exc))

    scripture = _scripture(raw.get("scripture"), errors)
    series = _text(raw.get("series"))
    footer = _text(raw.get("footer")) or _default_footer(series, title)
    header = _text(raw.get("header")) or title or series or "Study"

    book = Book(
        path=path,
        root=root,
        title=title or path.stem,
        subtitle=_text(raw.get("subtitle")),
        series=series,
        edition=_text(raw.get("edition")),
        byline=_text(raw.get("byline") if raw.get("byline") is not None else raw.get("author")),
        publisher=_publisher(raw),
        theme_name=theme.name if theme is not None else theme_name,
        theme=theme,
        header=header,
        footer=footer,
        language=_text(raw.get("language")) or "en",
        cover_note=_text(raw.get("cover_note")),
        reading_note=_text(raw.get("reading_note")),
        copyright=_text(raw.get("copyright")),
        license=_text(raw.get("license")),
        scripture=scripture,
        errors=errors,
    )
    book.chapter_paths = _chapter_paths(raw.get("chapters"), errors)
    return book


def _scripture(raw, errors: list[str]) -> ScripturePolicy:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        errors.append("scripture must be a mapping.")
        raw = {}
    limit = raw.get("verse_limit", 1000)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        errors.append("scripture.verse_limit must be a positive integer.")
        limit = 1000
    percent = raw.get("word_percent_limit", 50)
    if isinstance(percent, bool) or not isinstance(percent, (int, float)) or not 0 < float(percent) <= 100:
        errors.append("scripture.word_percent_limit must be a number from 0 to 100, excluding 0.")
        percent = 50
    return ScripturePolicy(
        translation=_text(raw.get("translation")),
        copyright_notice=_text(raw.get("copyright_notice")),
        verse_limit=limit,
        word_percent_limit=float(percent),
    )


def _chapter_paths(raw, errors: list[str]) -> list[Path]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        errors.append("chapters must be a list of file paths.")
        return []
    paths: list[Path] = []
    for item in raw:
        if isinstance(item, str):
            paths.append(Path(item))
            continue
        if isinstance(item, dict) and item.get("path"):
            paths.append(Path(str(item["path"])))
            continue
        errors.append("Each chapter must be a path, or a mapping with a path.")
    return paths


def _default_footer(series: str, title: str) -> str:
    if series and title:
        return f"{series} · {title}"
    return series or title


def _escapes_book_root(chapter_path: Path, root: Path) -> bool:
    """True when `chapter_path` resolves outside the book directory."""

    root_resolved = root.resolve()
    candidate = chapter_path if chapter_path.is_absolute() else root / chapter_path
    try:
        resolved = candidate.resolve()
    except OSError:
        return True
    try:
        resolved.relative_to(root_resolved)
    except ValueError:
        return True
    return False


def _display_path(chapter_path: Path, root: Path) -> Path:
    if chapter_path.is_absolute():
        try:
            return chapter_path.resolve().relative_to(root.resolve())
        except ValueError:
            return chapter_path
    return chapter_path


def _publisher(raw: dict) -> str:
    if "publisher" in raw:
        return _text(raw.get("publisher"))
    return "Open Bible Magazine"


def _text(value) -> str:
    if value is None:
        return ""
    return str(value).strip()
