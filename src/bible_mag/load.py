"""Load a book.yaml project and its chapters."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

import os
import re
import stat
import uuid

import yaml

from bible_mag.blocks import Chapter, parse_chapter
from bible_mag.errors import ProjectError
from bible_mag.presets import PRESETS
from bible_mag.themes import Theme, resolve_theme
from bible_mag.yaml_limits import format_yaml_error, load_capped_yaml

_BOOK_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})?)?$")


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
    book_id: str = ""
    study_number: int = 1
    identifier: str = ""
    authors: list[str] = field(default_factory=list)
    date: str = ""
    cover: str = ""
    preset: str = "a4"
    profile: str = ""
    conforms_to: str = ""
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

    requested = Path(path)
    # A relative book path is relative to the process working directory.
    # Joining it onto its own parent would look for book.yaml inside itself.
    path = requested if requested.is_absolute() else Path.cwd() / requested
    status, resolved = book_resource_status(path, path.parent)
    if status == "escape":
        raise ProjectError(f"Book file resolves outside its directory: {requested}")
    if status != "ok" or resolved is None:
        raise ProjectError(f"Book file not found: {requested}")
    try:
        raw = resolved.read_bytes()
    except OSError as exc:
        raise ProjectError(f"Could not read {path}: {exc}") from exc
    try:
        text = raw.decode("utf-8")
    except UnicodeError as exc:
        raise ProjectError(f"Could not read {path}: {exc}") from exc
    try:
        loaded = load_capped_yaml(text, label=path.name)
    except yaml.YAMLError as exc:
        raise ProjectError(format_yaml_error(path, exc)) from exc
    if not isinstance(loaded, dict):
        raise ProjectError(f"{path.name} must be a YAML mapping.")

    book = _book_from_mapping(path, loaded)
    chapters: list[Chapter] = []
    for number, chapter_path in enumerate(book.chapter_paths, start=1):
        display = _display_path(chapter_path, book.root)
        status, resolved = book_resource_status(chapter_path, book.root)
        if status == "escape":
            book.errors.append(
                f"Chapter path escapes the book directory: {chapter_path.as_posix()}"
            )
            continue
        if status != "ok" or resolved is None:
            book.errors.append(f"Chapter file not found: {display.as_posix()}")
            continue
        try:
            text = resolved.read_text(encoding="utf-8")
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
        book_id=_book_id(raw.get("id"), errors),
        study_number=_study_number(raw.get("study_number"), errors),
        identifier=_identifier(raw.get("identifier"), errors),
        authors=_authors(raw.get("authors")),
        date=_date(raw.get("date"), errors),
        cover=_text(raw.get("cover")),
        preset=_preset(raw.get("preset"), errors),
        profile=_text(raw.get("profile")),
        conforms_to=_text(raw.get("conforms_to")),
        scripture=scripture,
        errors=errors,
    )
    if book.cover:
        cover_path = Path(book.cover)
        status, _resolved = book_resource_status(cover_path, root)
        if status != "ok":
            errors.append(f"Cover image not found: {book.cover}")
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


def _within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _allowed_roots(root: Path, extra_roots: tuple[Path, ...]) -> list[Path]:
    roots: list[Path] = []
    for candidate in (root, *extra_roots):
        raw = Path(candidate)
        lexical = Path(os.path.abspath(raw))
        if lexical not in roots:
            roots.append(lexical)
        try:
            resolved = raw.resolve(strict=True)
        except OSError:
            continue
        if resolved not in roots:
            roots.append(resolved)
    return roots


def book_resource_status(
    path: Path,
    root: Path,
    *,
    extra_roots: tuple[Path, ...] = (),
) -> tuple[str, Path | None]:
    """Resolve `path` to a regular file inside `root` or `extra_roots`.

    Returns ``("ok", resolved)``, ``("escape", None)`` when the path or a
    symlink it follows leaves every allowed root, ``("missing", None)`` when
    the file is not there, or ``("unsafe", None)`` when it is not a regular
    file. The file contents are not read. An absolute path that is already
    outside every allowed root is rejected before the filesystem is queried.
    """

    roots = _allowed_roots(root, extra_roots)
    if not roots:
        return "escape", None
    candidate = path if path.is_absolute() else root / path
    lexical = Path(os.path.abspath(candidate))
    if not any(_within(lexical, allowed) for allowed in roots):
        return "escape", None
    try:
        resolved = candidate.resolve(strict=True)
    except OSError:
        return "missing", None
    if not any(_within(resolved, allowed) for allowed in roots):
        return "escape", None
    try:
        info = resolved.lstat()
    except OSError:
        return "missing", None
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        return "unsafe", None
    return "ok", resolved


def _escapes_book_root(chapter_path: Path, root: Path) -> bool:
    """True when `chapter_path` resolves outside the book directory."""

    status, _resolved = book_resource_status(chapter_path, root)
    return status == "escape"


def _display_path(chapter_path: Path, root: Path) -> Path:
    if chapter_path.is_absolute():
        try:
            return chapter_path.resolve().relative_to(root.resolve())
        except ValueError:
            return chapter_path
    return chapter_path


def _book_id(value, errors: list[str]) -> str:
    text = _text(value)
    if not text:
        return ""
    if not _BOOK_ID.fullmatch(text):
        errors.append(
            "id must be a lowercase slug (letters, digits, and hyphens) starting with a letter or digit."
        )
        return ""
    return text


def _study_number(value, errors: list[str]) -> int:
    if value is None or value == "":
        return 1
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        errors.append("study_number must be a positive integer.")
        return 1
    return value


def _identifier(value, errors: list[str]) -> str:
    text = _text(value)
    if not text:
        return ""
    lowered = text.lower()
    if lowered.startswith("urn:uuid:"):
        try:
            parsed = uuid.UUID(text.split(":", 2)[2])
        except ValueError:
            errors.append("identifier must be a urn:uuid:<v4> or an ISBN.")
            return ""
        if parsed.version != 4:
            errors.append("identifier URN must be a version-4 UUID.")
            return ""
        return f"urn:uuid:{parsed}"
    isbn_text = lowered[4:] if lowered.startswith("isbn:") else lowered
    if lowered.startswith("urn:isbn:"):
        isbn_text = lowered.split(":", 2)[2]
    digits = re.sub(r"[-\s]", "", isbn_text)
    if digits and digits[-1] in "0123456789x" and _isbn_ok(digits):
        return "urn:isbn:" + digits.upper()
    errors.append("identifier must be a urn:uuid:<v4> or an ISBN.")
    return ""


def _isbn_ok(digits: str) -> bool:
    if len(digits) == 13 and digits.isdigit():
        total = sum(int(char) * (1 if index % 2 == 0 else 3) for index, char in enumerate(digits[:12]))
        check = (10 - (total % 10)) % 10
        return check == int(digits[12])
    if len(digits) == 10 and digits[:9].isdigit() and digits[9] in "0123456789x":
        total = sum(int(char) * (10 - index) for index, char in enumerate(digits[:9]))
        check = (11 - (total % 11)) % 11
        expected = "X" if check == 10 else str(check)
        return digits[9].upper() == expected
    return False


def _authors(value) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [str(value).strip()] if str(value).strip() else []


def _date(value, errors: list[str]) -> str:
    text = _temporal_text(value)
    if not text:
        return ""
    if not _DATE.fullmatch(text):
        errors.append("date must be an ISO date (YYYY-MM-DD) or a UTC timestamp.")
        return ""
    return text


def _temporal_text(value) -> str:
    """Keep a YAML date or timestamp as the ISO text OSF export records."""

    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
            return value.strftime("%Y-%m-%dT%H:%M:%SZ")
        if value.hour == value.minute == value.second == value.microsecond == 0:
            return value.date().isoformat()
        return value.strftime("%Y-%m-%dT%H:%M:%S")
    if isinstance(value, date):
        return value.isoformat()
    return _text(value)


def _preset(value, errors: list[str]) -> str:
    text = _text(value).lower() or "a4"
    if text not in PRESETS:
        choices = ", ".join(sorted(PRESETS))
        errors.append(f"preset must be one of: {choices}.")
        return "a4"
    return text


def _publisher(raw: dict) -> str:
    if "publisher" in raw:
        return _text(raw.get("publisher"))
    return "Open Bible Magazine"


def _text(value) -> str:
    """Return a scalar book field.

    Lists and mappings are rejected. An alias chain that expands into a
    collection must not be stringified into a title, header, or path.
    """

    if isinstance(value, str):
        return value.strip()
    if isinstance(value, bool) or value is None:
        return ""
    if isinstance(value, (int, float)):
        return str(value).strip()
    return ""
