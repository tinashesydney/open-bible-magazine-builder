"""RFC 8785 JSON Canonicalization Scheme (JCS).

Canonical bytes and ``content_hash`` come from ``scripture-verify`` 2.3.0's
JCS implementation (``canonical_dumps`` and ``compute_content_hash``). The
local encoder below is the ES6 ``Number::toString`` fallback used only when
that package is not importable. It does not use Python's ``format`` precision,
which rewrites ``1e-7`` as ``9.9999999999999995e-8`` and breaks subnormals.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

_MAX_SAFE_INTEGER = 2**53 - 1
_EXPONENT = re.compile(r"e([+-])(\d+)$")


def canonicalize(value: Any) -> str:
    """Return the RFC 8785 canonical JSON text for `value`."""

    try:
        from scripture_verify.jcs import canonical_dumps
    except ImportError:
        return _encode(value)
    return canonical_dumps(value)


def content_hash(study: dict) -> str:
    """SHA-256 of the study with ``content_hash`` and ``evidence`` removed.

    The prefix is ``sha256:`` plus 64 lowercase hex digits, the same shape
    ``scripture-verify.compute_content_hash`` and covenant-explorer publish.
    """

    try:
        from scripture_verify import compute_content_hash
    except ImportError:
        return _local_content_hash(study)
    return compute_content_hash(study)


def _local_content_hash(study: dict) -> str:
    payload = {
        key: item
        for key, item in study.items()
        if key not in {"content_hash", "evidence"}
    }
    digest = hashlib.sha256(_encode(payload).encode("utf-8")).hexdigest()
    return "sha256:" + digest


def _encode(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        if abs(value) > _MAX_SAFE_INTEGER:
            raise ValueError(
                f"integer {value} is outside the portable range ±(2^53-1)"
            )
        return str(value)
    if isinstance(value, float):
        return _encode_number(value)
    if isinstance(value, str):
        return _encode_string(value)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_encode(item) for item in value) + "]"
    if isinstance(value, dict):
        keys = sorted((str(key) for key in value.keys()), key=_utf16_units)
        return "{" + ",".join(
            _encode_string(key) + ":" + _encode(value[key]) for key in keys
        ) + "}"
    raise TypeError(f"Cannot canonicalize {type(value).__name__} for an OSF content hash.")


def _utf16_units(text: str) -> bytes:
    """Sort key. UTF-16BE bytes compare in UTF-16 code-unit order."""

    return text.encode("utf-16-be")


def _encode_string(text: str) -> str:
    out = ['"']
    for char in text:
        code = ord(char)
        if 0xD800 <= code <= 0xDFFF:
            raise ValueError("lone UTF-16 surrogate is not portable JSON")
        if char == '"':
            out.append('\\"')
        elif char == "\\":
            out.append("\\\\")
        elif char == "\b":
            out.append("\\b")
        elif char == "\f":
            out.append("\\f")
        elif char == "\n":
            out.append("\\n")
        elif char == "\r":
            out.append("\\r")
        elif char == "\t":
            out.append("\\t")
        elif code < 0x20:
            out.append(f"\\u{code:04x}")
        else:
            out.append(char)
    out.append('"')
    return "".join(out)


def _encode_number(number: float) -> str:
    """ES6 ``Number::toString`` serialization used by RFC 8785."""

    if math.isnan(number) or math.isinf(number):
        raise ValueError("JSON canonicalization rejects NaN and Infinity.")
    return _es6_number(float(number))


def _es6_number(value: float) -> str:
    """Serialize one finite float the way ECMAScript ``JSON.stringify`` does."""

    if value == 0.0:
        return "0"
    text = str(value)
    if "n" in text or "N" in text:
        raise ValueError(f"non-finite number {value!r}")
    sign = ""
    if text[0] == "-":
        sign = "-"
        text = text[1:]
    exp_val = 0
    exp_str = ""
    marker = text.find("e")
    if marker == -1:
        marker = text.find("E")
    if marker > 0:
        matched = _EXPONENT.fullmatch(text[marker:].lower())
        if matched is None:
            raise ValueError(f"unreadable exponent in {value!r}")
        exp_sign, digits = matched.group(1), matched.group(2)
        exp_val = int(exp_sign + digits)
        exp_str = f"e{exp_sign}{int(digits)}"
        text = text[:marker]
    first = text
    last = ""
    dot = ""
    if "." in text:
        first, last = text.split(".", 1)
        dot = "."
    if last == "0":
        dot = ""
        last = ""
    if 0 < exp_val < 21:
        first = first + last
        remaining = exp_val - len(first)
        zeros = 0
        while remaining >= 0:
            remaining -= 1
            zeros += 1
        first += "0" * zeros
        last = ""
        dot = ""
        exp_str = ""
    elif -7 < exp_val < 0:
        last = first + last
        first = "0"
        dot = "."
        exp_str = ""
        cursor = exp_val
        while cursor < -1:
            cursor += 1
            last = "0" + last
    return sign + first + dot + last + exp_str
