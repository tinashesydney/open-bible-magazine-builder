"""RFC 8785 JSON Canonicalization Scheme (JCS).

The canonical bytes match ``json.dumps(..., sort_keys=True,
separators=(',', ':'), ensure_ascii=False)`` for the strings, booleans,
nulls, and integers this project stores, and they match JavaScript
``JSON.stringify`` of a recursively key-sorted object. Object keys are
ordered by UTF-16 code units, which is the RFC 8785 rule and the order
``scripture-verify`` and ``covenant-explorer`` hash.
"""

from __future__ import annotations

import hashlib
import math
from typing import Any


def canonicalize(value: Any) -> str:
    """Return the RFC 8785 canonical JSON text for `value`."""

    return _encode(value)


def content_hash(study: dict) -> str:
    """SHA-256 of the study with ``content_hash`` and ``evidence`` removed.

    The prefix is ``sha256:`` plus 64 lowercase hex digits, the same shape
    ``scripture-verify.compute_content_hash`` and covenant-explorer publish.
    """

    payload = {
        key: item
        for key, item in study.items()
        if key not in {"content_hash", "evidence"}
    }
    digest = hashlib.sha256(canonicalize(payload).encode("utf-8")).hexdigest()
    return "sha256:" + digest


def _encode(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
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
    """ES6 number serialization used by RFC 8785 for finite floats."""

    if math.isnan(number) or math.isinf(number):
        raise ValueError("JSON canonicalization rejects NaN and Infinity.")
    if number == 0:
        return "0"
    sign = "-" if math.copysign(1.0, number) < 0 else ""
    absolute = abs(number)
    if absolute >= 1e21 or (absolute != 0 and absolute < 1e-6):
        return sign + _scientific(absolute)
    text = format(absolute, ".16f").rstrip("0").rstrip(".")
    if not text or text == "0":
        return "0"
    return sign + text


def _scientific(absolute: float) -> str:
    mantissa, exponent = f"{absolute:.16e}".split("e")
    digits = mantissa.rstrip("0").rstrip(".")
    exp = int(exponent)
    return f"{digits}e{exp:+d}".replace("e+", "e+")
