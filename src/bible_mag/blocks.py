"""Parse chapter Markdown into prose and study blocks."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from bible_mag.references import ReferenceError, count_reference

DIRECTIVES = ("verse", "word-card", "rabbis", "teachers", "takeaways", "infographic")
INFOGRAPHIC_KINDS = ("chain", "timeline", "comparison")

_HEBREW_START = frozenset(chr(code) for code in range(0x0590, 0x0600)) | frozenset(
    chr(code) for code in range(0xFB1D, 0xFB50)
)
_GREEK_START = frozenset(chr(code) for code in range(0x0370, 0x0400)) | frozenset(
    chr(code) for code in range(0x1F00, 0x2000)
)


@dataclass
class Prose:
    markdown: str


@dataclass
class Verse:
    reference: str
    translation: str
    text: str
    verse_count: int
    line: int


@dataclass
class WordCard:
    term: str
    transliteration: str
    strongs: str
    meaning: str
    language: str


@dataclass
class WordCards:
    cards: list[WordCard]
    line: int


@dataclass
class Note:
    kind: str
    heading: str
    source: str
    body: str
    line: int
    edition: str = ""


@dataclass
class Takeaways:
    heading: str
    items: list[str]
    line: int


@dataclass
class GraphicItem:
    label: str
    detail: str


@dataclass
class Graphic:
    kind: str
    title: str
    eyebrow: str
    caption: str
    left: str
    right: str
    items: list[GraphicItem]
    line: int


Block = Prose | Verse | WordCards | Note | Takeaways | Graphic


@dataclass
class Chapter:
    path: Path
    number: int
    title: str
    deck: str
    blocks: list[Block] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def headings(self) -> list[str]:
        found: list[str] = []
        for block in self.blocks:
            if isinstance(block, Prose):
                found.extend(markdown_headings(block.markdown))
        return found


def parse_chapter(
    path: Path,
    text: str,
    *,
    number: int,
    title: str = "",
    deck: str = "",
    default_translation: str = "",
) -> Chapter:
    """Parse one chapter file. Errors are collected; parsing continues."""

    try:
        meta, body, line_offset = split_frontmatter(text, path)
    except (ValueError, OverflowError) as exc:
        chapter = Chapter(path=path, number=number, title=title or path.stem, deck=deck)
        chapter.errors.append(f"{_loc(path, 1)}: {exc}")
        return chapter

    fm_title = _as_text(meta.get("title"))
    fm_deck = _as_text(meta.get("deck"))
    h1, body = _strip_first_h1(body)
    resolved_title = fm_title or title or h1 or _title_from_stem(path) or f"Chapter {number}"
    resolved_deck = fm_deck or deck
    number_error = ""
    if meta.get("number") not in (None, ""):
        try:
            parsed_number = int(meta["number"])
            if parsed_number < 1:
                raise ValueError
            number = parsed_number
        except (TypeError, ValueError, OverflowError):
            number_error = "chapter number must be a positive integer."

    chapter = Chapter(path=path, number=number, title=resolved_title, deck=resolved_deck)
    if number_error:
        chapter.errors.append(f"{_loc(path, 1)}: {number_error}")

    for kind, info, raw, line in _iter_segments(body, line_offset):
        if kind == "prose":
            if raw.strip():
                chapter.blocks.append(Prose(raw.strip("\n")))
            continue
        parsed, errors = _parse_directive(
            kind,
            info,
            raw,
            line=line,
            path=path,
            default_translation=default_translation,
        )
        chapter.errors.extend(errors)
        if parsed is not None:
            chapter.blocks.append(parsed)
    return chapter


def split_frontmatter(text: str, path: Path | None = None) -> tuple[dict, str, int]:
    """Return metadata, body, and the file line where the body starts."""

    if text.startswith("\ufeff"):
        text = text[1:]
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text, 1
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            import yaml

            from bible_mag.yaml_limits import load_capped_yaml

            raw = "\n".join(lines[1:index])
            try:
                loaded = load_capped_yaml(raw, label="chapter frontmatter") if raw.strip() else {}
            except (yaml.YAMLError, OverflowError) as exc:
                from bible_mag.yaml_limits import format_yaml_error

                location = path or Path("chapter.md")
                detail = (
                    format_yaml_error(location, exc, line_offset=1)
                    if isinstance(exc, yaml.YAMLError)
                    else f"{location.as_posix()}:1:1: {exc}"
                )
                raise ValueError(f"Could not parse chapter frontmatter: {detail}") from exc
            if loaded is None:
                loaded = {}
            if not isinstance(loaded, dict):
                raise ValueError("Chapter frontmatter must be a YAML mapping.")
            body = "\n".join(lines[index + 1 :])
            return loaded, body, index + 2
    raise ValueError("Chapter frontmatter is missing its closing '---'.")


def markdown_headings(markdown: str) -> list[str]:
    """Return level-two headings, skipping fenced code blocks."""

    headings: list[str] = []
    in_code = False
    for line in markdown.splitlines():
        if _is_fence(line):
            in_code = not in_code
            continue
        if in_code:
            continue
        title = _heading_level(line, 2)
        if title:
            headings.append(title)
    return headings


def _iter_segments(body: str, line_offset: int):
    lines = body.splitlines()
    prose: list[str] = []
    index = 0

    def flush_prose(at_line: int):
        if prose:
            text = "\n".join(prose)
            prose.clear()
            return ("prose", "", text, at_line)
        return None

    while index < len(lines):
        line = lines[index]
        opened = _directive_open(line)
        if opened is not None and not _is_directive_close(line):
            flushed = flush_prose(line_offset + index)
            if flushed:
                yield flushed
            kind, info = opened
            kind = kind.lower()
            start = line_offset + index
            index += 1
            content: list[str] = []
            closed = False
            while index < len(lines):
                if _is_directive_close(lines[index]):
                    closed = True
                    index += 1
                    break
                nested = _directive_open(lines[index])
                if nested is not None:
                    yield ("nested", nested[0], "", line_offset + index)
                content.append(lines[index])
                index += 1
            raw = "\n".join(content)
            if not closed:
                yield ("unclosed", kind, raw, start)
            else:
                yield (kind, info, raw, start)
            continue
        if _is_directive_close(line):
            flushed = flush_prose(line_offset + index)
            if flushed:
                yield flushed
            yield ("stray-close", "", "", line_offset + index)
            index += 1
            continue
        prose.append(line)
        index += 1
    flushed = flush_prose(line_offset + max(index, 1))
    if flushed:
        yield flushed


def _parse_directive(
    kind: str,
    info: str,
    body: str,
    *,
    line: int,
    path: Path,
    default_translation: str,
) -> tuple[Block | None, list[str]]:
    loc = _loc(path, line)
    if kind == "nested":
        return None, [
            f"{loc}: ':::{info}' is nested inside an unclosed directive. "
            "Close the outer block with ':::' before opening another."
        ]
    if kind == "unclosed":
        return None, [f"{loc}: directive '{info}' is missing its closing ':::'."]
    if kind == "stray-close":
        return None, [f"{loc}: closing ':::' has no opening directive."]
    if kind not in DIRECTIVES:
        known = ", ".join(DIRECTIVES)
        return None, [f"{loc}: unknown directive '{kind}'. Use one of: {known}."]
    if kind == "verse":
        return _parse_verse(info, body, line, loc, default_translation)
    if kind == "word-card":
        return _parse_cards(body, line, loc)
    if kind in ("rabbis", "teachers"):
        return _parse_note(kind, info, body, line, loc)
    if kind == "takeaways":
        return _parse_takeaways(info, body, line, loc)
    return _parse_graphic(info, body, line, loc)


def _parse_verse(info, body, line, loc, default_translation):
    info_ref, info_translation = _split_reference_info(info)
    meta, text = _split_meta(body, {"reference", "translation"})
    reference = meta.get("reference") or info_ref
    translation = meta.get("translation") or info_translation or default_translation
    errors = []
    if not reference:
        errors.append(f"{loc}: verse block needs a reference, such as 'Genesis 12:1-3'.")
        count = 0
    else:
        try:
            count = count_reference(reference)
        except ReferenceError as exc:
            errors.append(f"{loc}: {exc}")
            count = 0
    if not text.strip():
        errors.append(f"{loc}: verse block has no quotation text.")
    if errors:
        return None, errors
    return (
        Verse(
            reference=reference.strip(),
            translation=translation.strip(),
            text=text.strip(),
            verse_count=count,
            line=line,
        ),
        [],
    )


def _parse_cards(body, line, loc):
    chunks = _split_card_chunks(body)
    cards: list[WordCard] = []
    errors: list[str] = []
    for chunk in chunks:
        if not chunk.strip():
            continue
        meta, rest = _split_meta(
            chunk,
            {"term", "transliteration", "strongs", "meaning", "language"},
        )
        if rest.strip():
            errors.append(f"{loc}: word card has text outside its term, transliteration, strongs, and meaning lines.")
        term = meta.get("term", "").strip()
        meaning = meta.get("meaning", "").strip()
        if not term:
            errors.append(f"{loc}: word card needs a term.")
        if not meaning:
            errors.append(f"{loc}: word card for {term or 'a term'} needs a meaning.")
        language = meta.get("language", "").strip().lower() or _detect_language(term)
        if language not in ("he", "el", "en"):
            errors.append(f"{loc}: word card language must be he, el, or en.")
            language = "en"
        cards.append(
            WordCard(
                term=term,
                transliteration=meta.get("transliteration", "").strip(),
                strongs=meta.get("strongs", "").strip(),
                meaning=meaning,
                language=language,
            )
        )
    if not cards and not errors:
        errors.append(f"{loc}: word card block is empty.")
    if errors:
        return None, errors
    return WordCards(cards=cards, line=line), []


def _parse_note(kind, info, body, line, loc):
    meta, text = _split_meta(body, {"heading", "source", "edition"})
    source = meta.get("source") or info
    default = "From the Rabbis" if kind == "rabbis" else "From the Faith Teachers"
    heading = meta.get("heading") or default
    if not text.strip():
        return None, [f"{loc}: {kind} block has no body text."]
    return (
        Note(
            kind=kind,
            heading=heading.strip(),
            source=source.strip(),
            body=text.strip(),
            line=line,
            edition=meta.get("edition", "").strip(),
        ),
        [],
    )


def _parse_takeaways(info, body, line, loc):
    meta, rest = _split_meta(body, {"heading"})
    heading = meta.get("heading") or info or "Key Takeaways"
    items = []
    for raw_line in rest.splitlines():
        item = _bullet_text(raw_line)
        if item is not None:
            items.append(item)
        elif raw_line.strip():
            return None, [f"{loc}: takeaways items must be a Markdown bullet list."]
    if not items:
        return None, [f"{loc}: takeaways block needs at least one bullet."]
    return Takeaways(heading=heading.strip(), items=items, line=line), []


def _parse_graphic(info, body, line, loc):
    meta, rest = _split_meta(body, {"type", "title", "eyebrow", "caption", "left", "right"})
    kind = (info or meta.get("type") or "").strip().lower()
    errors = []
    if kind not in INFOGRAPHIC_KINDS:
        kinds = ", ".join(INFOGRAPHIC_KINDS)
        errors.append(f"{loc}: infographic type must be one of: {kinds}.")
    title = meta.get("title", "").strip()
    if not title:
        errors.append(f"{loc}: infographic needs a title.")
    items: list[GraphicItem] = []
    for raw_line in rest.splitlines():
        if not raw_line.strip():
            continue
        item = _bullet_text(raw_line)
        if item is None:
            errors.append(f"{loc}: infographic items must be bullets like '- Call | Genesis 12'.")
            continue
        label, _, detail = item.partition("|")
        items.append(GraphicItem(label=label.strip(), detail=detail.strip()))
    minimum = 2
    maximum = 5 if kind == "chain" else 6
    if kind in INFOGRAPHIC_KINDS and len(items) < minimum:
        errors.append(f"{loc}: {kind} infographic needs at least {minimum} items.")
    if kind in INFOGRAPHIC_KINDS and len(items) > maximum:
        errors.append(f"{loc}: {kind} infographic accepts at most {maximum} items.")
    if kind == "comparison":
        if not meta.get("left", "").strip() or not meta.get("right", "").strip():
            errors.append(f"{loc}: comparison infographic needs left and right column titles.")
    if errors:
        return None, errors
    return (
        Graphic(
            kind=kind,
            title=title,
            eyebrow=(meta.get("eyebrow") or "At a glance").strip(),
            caption=meta.get("caption", "").strip(),
            left=meta.get("left", "").strip(),
            right=meta.get("right", "").strip(),
            items=items,
            line=line,
        ),
        [],
    )


def _split_meta(body: str, allowed: set[str]) -> tuple[dict[str, str], str]:
    lines = body.splitlines()
    index = 0
    while index < len(lines) and not lines[index].strip():
        index += 1
    meta: dict[str, str] = {}
    while index < len(lines):
        if not lines[index].strip():
            index += 1
            break
        parsed = _meta_pair(lines[index])
        if parsed is None or parsed[0].lower() not in allowed:
            break
        meta[parsed[0].lower()] = parsed[1].strip()
        index += 1
    return meta, "\n".join(lines[index:]).strip()


def _split_reference_info(info: str) -> tuple[str, str]:
    info = info.strip()
    if not info:
        return "", ""
    if "|" in info:
        reference, translation = info.split("|", 1)
        return reference.strip(), translation.strip()
    close = info.rfind(")")
    if close == len(info) - 1:
        open_paren = info.rfind("(")
        if open_paren != -1 and ")" not in info[open_paren + 1 : close] and info[open_paren + 1 : close].strip():
            return info[:open_paren].strip(), info[open_paren + 1 : close].strip()
    return info, ""


def _strip_first_h1(body: str) -> tuple[str, str]:
    lines = body.splitlines()
    index = 0
    while index < len(lines) and not lines[index].strip():
        index += 1
    if index >= len(lines):
        return "", body
    title = _heading_level(lines[index], 1)
    if not title:
        return "", body
    rest = lines[:index] + lines[index + 1 :]
    return title, "\n".join(rest).strip("\n")


def _detect_language(term: str) -> str:
    if any(char in _HEBREW_START for char in term):
        return "he"
    if any(char in _GREEK_START for char in term):
        return "el"
    return "en"


def _title_from_stem(path: Path) -> str:
    stem = path.stem
    index = 0
    while index < len(stem) and stem[index].isdigit():
        index += 1
    while index < len(stem) and stem[index] in "-_ ":
        index += 1
    stem = stem[index:]
    return stem.replace("-", " ").replace("_", " ").strip().title()


def _is_fence(line: str) -> bool:
    index = 0
    while index < 3 and index < len(line) and line[index] == " ":
        index += 1
    return line.startswith("```", index)


def _heading_level(line: str, level: int) -> str | None:
    """Return the text of an ATX heading, or None.

    Trailing spaces are dropped. A level-two heading also drops a trailing
    run of `#`. The scan is linear: it does not ask a regex to find the
    shortest prefix whose remainder is optional space and hashes.
    """

    marker = "#" * level
    if not line.startswith(marker):
        return None
    if level == 1 and line.startswith("##"):
        return None
    rest = line[level:]
    if not rest or not rest[0].isspace():
        return None
    rest = rest.lstrip()
    if not rest or rest.startswith("#"):
        return None
    end = len(rest)
    while end and rest[end - 1].isspace():
        end -= 1
    if level >= 2:
        while end and rest[end - 1] == "#":
            end -= 1
        while end and rest[end - 1].isspace():
            end -= 1
    title = rest[:end].strip()
    return title or None


def _directive_open(line: str) -> tuple[str, str] | None:
    index = 0
    while index < 3 and index < len(line) and line[index] == " ":
        index += 1
    if not line.startswith(":::", index):
        return None
    index += 3
    if index >= len(line) or not line[index].isascii() or not line[index].isalpha():
        return None
    start = index
    index += 1
    while index < len(line) and (line[index].isalnum() or line[index] in "_-"):
        index += 1
    kind = line[start:index]
    while index < len(line) and line[index] in " \t":
        index += 1
    return kind, line[index:].strip()


def _is_directive_close(line: str) -> bool:
    index = 0
    while index < 3 and index < len(line) and line[index] == " ":
        index += 1
    if not line.startswith(":::", index):
        return False
    return line[index + 3 :].strip(" \t") == ""


def _meta_pair(line: str) -> tuple[str, str] | None:
    if not line or not line[0].isascii() or not line[0].isalpha():
        return None
    index = 1
    while index < len(line) and (line[index].isalnum() or line[index] in "_-"):
        index += 1
    key = line[:index]
    while index < len(line) and line[index].isspace():
        index += 1
    if index >= len(line) or line[index] != ":":
        return None
    index += 1
    while index < len(line) and line[index].isspace():
        index += 1
    return key, line[index:]


def _bullet_text(line: str) -> str | None:
    index = 0
    while index < len(line) and line[index].isspace():
        index += 1
    if index >= len(line) or line[index] not in "-*":
        return None
    index += 1
    if index >= len(line) or not line[index].isspace():
        return None
    while index < len(line) and line[index].isspace():
        index += 1
    text = line[index:].rstrip()
    return text or None


def _split_card_chunks(body: str) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    for line in body.splitlines():
        if line.strip(" \t") == "---":
            chunks.append("\n".join(current))
            current = []
            continue
        current.append(line)
    chunks.append("\n".join(current))
    return chunks


def _as_text(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _loc(path: Path, line: int) -> str:
    return f"{path.as_posix()}:{line}"
