"""Allowlist sanitizer for publication HTML, XHTML, and external SVG."""

from __future__ import annotations

from html.parser import HTMLParser
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

try:
    from defusedxml.ElementTree import fromstring as _safe_xml
except ImportError:  # pragma: no cover - defusedxml is a required dependency
    _safe_xml = None

_SVG_DROP = {"script", "foreignobject", "iframe", "object", "handler", "set"}

# An opening script, iframe, or object is removed with its contents through
# the matching end tag. An unclosed one drops the rest of the text. The scan
# is a single forward pass: it does not retry a `.*?` against the tail.
_UNSAFE_OPEN = frozenset({"script", "iframe", "object"})
_UNSAFE_TAG = _UNSAFE_OPEN | frozenset({"link"})
_TAG_SPACE = frozenset(" \t\r\n\f\v")


def _tag_at(text: str, lower: str, start: int) -> tuple[str, int, bool] | None:
    """Return `(name, end_exclusive, closing)` for a tag that has a `>`."""

    size = len(text)
    index = start + 1
    while index < size and lower[index] in _TAG_SPACE:
        index += 1
    closing = False
    if index < size and lower[index] == "/":
        closing = True
        index += 1
        while index < size and lower[index] in _TAG_SPACE:
            index += 1
    name_at = index
    while index < size and lower[index].isalnum():
        index += 1
    if index == name_at:
        return None
    end = text.find(">", index)
    if end == -1:
        return None
    return lower[name_at:index], end + 1, closing


def _closing_tag_end(lower: str, name: str, start: int) -> int | None:
    size = len(lower)
    index = start
    needle = "</"
    while index < size:
        found = lower.find(needle, index)
        if found == -1:
            return None
        cursor = found + 2
        while cursor < size and lower[cursor] in _TAG_SPACE:
            cursor += 1
        if lower.startswith(name, cursor):
            after = cursor + len(name)
            if after >= size or not lower[after].isalnum():
                end = lower.find(">", after)
                if end != -1 and lower[after:end].strip() == "":
                    return end + 1
        index = found + 2
    return None


def strip_unsafe_html(text: str) -> str:
    """Drop `<script>`, `<iframe>`, `<object>`, and `<link>` tags from prose."""

    if not text or "<" not in text:
        return text
    lower = text.lower()
    out: list[str] = []
    index = 0
    size = len(text)
    while index < size:
        if text[index] != "<":
            out.append(text[index])
            index += 1
            continue
        parsed = _tag_at(text, lower, index)
        if parsed is None or parsed[0] not in _UNSAFE_TAG:
            if parsed is None:
                out.append(text[index])
                index += 1
            else:
                out.append(text[index : parsed[1]])
                index = parsed[1]
            continue
        name, end, closing = parsed
        if name == "link" or closing or name not in _UNSAFE_OPEN:
            index = end
            continue
        close = _closing_tag_end(lower, name, end)
        if close is None:
            break
        index = close
    return "".join(out)


# Tags whose contents are discarded, not unwrapped.
_DROP_WITH_CONTENTS = {"script", "iframe", "object", "style", "link", "meta"}

_ALLOWED = {
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "ul",
    "ol",
    "li",
    "blockquote",
    "pre",
    "code",
    "em",
    "strong",
    "a",
    "img",
    "br",
    "hr",
    "table",
    "thead",
    "tbody",
    "tfoot",
    "tr",
    "th",
    "td",
    "sup",
    "sub",
    "span",
    "div",
    "dl",
    "dt",
    "dd",
    "abbr",
    "cite",
    "figure",
    "figcaption",
}

_VOID = {"br", "hr", "img"}

# HTML void elements have no end tag. Counting one of them as an open
# "drop with contents" element swallows the rest of the fragment.
_HTML_VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}

_GLOBAL_ATTRS = {"id", "class"}
_TAG_ATTRS = {
    "a": {"href", "title"},
    "img": {"src", "alt", "title"},
    "th": {"colspan", "rowspan"},
    "td": {"colspan", "rowspan"},
    "ol": {"start"},
    "span": {"lang", "dir"},
}


def strip_controls(value: str) -> str:
    """Remove C0 controls and whitespace before a scheme check.

    A tab or newline inside ``java\\tscript:`` must not survive long enough
    to be read as a different scheme from the characters that remain.
    """

    return "".join(
        char
        for char in (value or "")
        if not (ord(char) < 0x20 or ord(char) == 0x7F or char.isspace())
    )


def _has_scheme(value: str) -> bool:
    head = value.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    return ":" in head


def _token_ok(value: str) -> bool:
    return bool(value) and not any(char in value for char in ('"', "'", "<", ">", "\\"))


def _safe_url(value: str) -> bool:
    """Allow ``http``, ``https``, ``mailto``, a fragment, or a relative path.

    C0 controls and whitespace are removed first, so ``java&#9;script:`` is
    judged as ``javascript:``. ``file:``, ``smb:``, and UNC paths are rejected.
    """

    cleaned = strip_controls(value)
    if not cleaned:
        return False
    lowered = cleaned.lower()
    if "\\" in cleaned or lowered.startswith("//"):
        return False
    if lowered.startswith("#"):
        fragment = cleaned[1:]
        return bool(fragment) and not any(char in fragment for char in ("#", "?", "/"))
    if lowered.startswith(("https://", "http://", "mailto:")):
        return _token_ok(cleaned)
    if _has_scheme(cleaned):
        return False
    return _token_ok(cleaned)


def is_safe_link(value: str) -> bool:
    """Publication links use :func:`_safe_url`."""

    return _safe_url(value)


def is_safe_image_src(value: str) -> bool:
    """Embedded images are project-relative paths. Remote and ``data:`` URLs are not."""

    cleaned = strip_controls(value)
    if not _token_ok(cleaned):
        return False
    lowered = cleaned.lower()
    if lowered.startswith(("#", "/", "\\")) or lowered.startswith("//"):
        return False
    if _has_scheme(cleaned):
        return False
    return True


def _kept_value(tag: str, name: str, value: str) -> str | None:
    key = name.lower()
    if key.startswith("on"):
        return None
    allowed = _GLOBAL_ATTRS | _TAG_ATTRS.get(tag, set())
    if key not in allowed:
        return None
    if key == "href":
        cleaned = strip_controls(value)
        return cleaned if _safe_url(cleaned) else None
    if key == "src":
        cleaned = strip_controls(value)
        return cleaned if is_safe_image_src(cleaned) else None
    return value


def _local_name(tag: str) -> str:
    if tag.startswith("{"):
        return tag.rsplit("}", 1)[-1]
    return tag


def _external_svg_reference(value: str) -> bool:
    cleaned = strip_controls(value)
    return not cleaned.startswith("#") or ":" in cleaned[1:]


def sanitize_svg(data: bytes) -> bytes:
    """Return `data` with active content and external references removed.

    A DTD or entity declaration is rejected. ``script``, ``foreignObject``,
    ``on*`` handlers, and external ``href`` / ``xlink:href`` values are dropped.
    """

    if _safe_xml is None:
        raise ValueError("defusedxml is required to sanitize SVG.")
    lowered = data.lower()
    if b"<!doctype" in lowered or b"<!entity" in lowered:
        raise ValueError("SVG DTD and entity declarations are not allowed.")
    try:
        root = _safe_xml(data)
    except Exception as exc:
        raise ValueError(f"SVG is not safe XML: {exc}") from exc
    _scrub_svg(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _scrub_svg(element: ET.Element) -> None:
    for child in list(element):
        if _local_name(child.tag).lower() in _SVG_DROP:
            element.remove(child)
            continue
        _scrub_svg_attrs(child)
        _scrub_svg(child)
    _scrub_svg_attrs(element)


def _scrub_svg_attrs(element: ET.Element) -> None:
    for attr in list(element.attrib):
        local = _local_name(attr).lower()
        if local.startswith("on"):
            del element.attrib[attr]
            continue
        if local == "href" and _external_svg_reference(element.attrib[attr]):
            del element.attrib[attr]


class _Allowlist(HTMLParser):
    """Rebuild a fragment from an allowlist of tags and attributes."""

    def __init__(self, *, xhtml: bool) -> None:
        super().__init__(convert_charrefs=True)
        self.xhtml = xhtml
        self.parts: list[str] = []
        self._drop_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, attrs, void=False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, attrs, void=True)

    def close(self) -> None:
        super().close()
        self._drop_depth = 0

    def _start(self, tag: str, attrs: list[tuple[str, str | None]], *, void: bool) -> None:
        name = tag.lower()
        if name in _DROP_WITH_CONTENTS:
            # A void tag such as <meta> or <link> has no end tag. Do not open
            # a drop region that would discard the rest of the fragment.
            if not void and name not in _HTML_VOID:
                self._drop_depth += 1
            return
        if self._drop_depth:
            return
        if name not in _ALLOWED:
            return
        kept: list[tuple[str, str]] = []
        for key, raw in attrs:
            cleaned = _kept_value(name, key, raw if raw is not None else "")
            if cleaned is not None:
                kept.append((key, cleaned))
        rendered = "".join(
            f" {escape(key.lower())}={quoteattr(value)}" for key, value in kept
        )
        if name in _VOID or void:
            self.parts.append(f"<{name}{rendered} />" if self.xhtml else f"<{name}{rendered}>")
            return
        self.parts.append(f"<{name}{rendered}>")

    def handle_endtag(self, tag: str) -> None:
        name = tag.lower()
        if name in _DROP_WITH_CONTENTS:
            if self._drop_depth:
                self._drop_depth -= 1
            return
        if self._drop_depth or name not in _ALLOWED or name in _VOID:
            return
        self.parts.append(f"</{name}>")

    def handle_data(self, data: str) -> None:
        if self._drop_depth or not data:
            return
        self.parts.append(escape(data))

    def handle_entityref(self, name: str) -> None:
        if self._drop_depth:
            return
        self.parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self._drop_depth:
            return
        self.parts.append(f"&#{name};")


def sanitize_fragment(html: str, *, xhtml: bool = False) -> str:
    """Return `html` reduced to the publication allowlist.

    The result is escaped text plus allowed tags. In XHTML mode, void tags
    are written with a trailing slash so the fragment parses as XML.
    """

    if not html or not html.strip():
        return ""
    parser = _Allowlist(xhtml=xhtml)
    parser.feed(html)
    parser.close()
    return "".join(parser.parts)
