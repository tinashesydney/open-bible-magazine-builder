"""Remove HTML that must not survive into a publication."""

from __future__ import annotations

import re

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
