"""Allowlist sanitizer for publication HTML and XHTML."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from xml.sax.saxutils import escape, quoteattr

# Paired elements are removed with their contents. An unclosed script, iframe,
# or object would otherwise swallow the rest of the chapter when a browser or
# reader parses the file.
_UNSAFE_PAIRED = re.compile(
    r"<\s*(script|iframe|object)\b[^>]*>.*?<\s*/\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_UNSAFE_OPEN_REST = re.compile(
    r"<\s*(script|iframe|object)\b[^>]*>.*",
    re.IGNORECASE | re.DOTALL,
)
_UNSAFE_TAG = re.compile(
    r"<\s*/?\s*(?:script|iframe|object|link)\b[^>]*?>",
    re.IGNORECASE | re.DOTALL,
)


def strip_unsafe_html(text: str) -> str:
    """Drop `<script>`, `<iframe>`, `<object>`, and `<link>` tags from prose."""

    if not text or "<" not in text:
        return text
    cleaned = _UNSAFE_PAIRED.sub("", text)
    cleaned = _UNSAFE_OPEN_REST.sub("", cleaned)
    return _UNSAFE_TAG.sub("", cleaned)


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

_GLOBAL_ATTRS = {"id", "class"}
_TAG_ATTRS = {
    "a": {"href", "title"},
    "img": {"src", "alt", "title"},
    "th": {"colspan", "rowspan"},
    "td": {"colspan", "rowspan"},
    "ol": {"start"},
    "span": {"lang", "dir"},
}


def _safe_url(value: str) -> bool:
    stripped = (value or "").strip()
    if not stripped:
        return False
    lowered = stripped.lower()
    if lowered.startswith(("javascript:", "data:", "vbscript:")):
        return False
    if any(char in stripped for char in ("\n", "\r", "\x00")):
        return False
    return True


def _keep_attr(tag: str, name: str, value: str) -> bool:
    key = name.lower()
    if key.startswith("on"):
        return False
    allowed = _GLOBAL_ATTRS | _TAG_ATTRS.get(tag, set())
    if key not in allowed:
        return False
    if key == "href" and not _safe_url(value):
        return False
    if key == "src" and not _safe_url(value):
        return False
    return True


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

    def _start(self, tag: str, attrs: list[tuple[str, str | None]], *, void: bool) -> None:
        name = tag.lower()
        if name in _DROP_WITH_CONTENTS:
            if not void:
                self._drop_depth += 1
            return
        if self._drop_depth:
            return
        if name not in _ALLOWED:
            return
        kept = [
            (key, value if value is not None else "")
            for key, value in attrs
            if _keep_attr(name, key, value if value is not None else "")
        ]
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
