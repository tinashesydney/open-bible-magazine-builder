"""Local toolchain report for `bible-mag doctor`."""

from __future__ import annotations

from pathlib import Path

from bible_mag.css import FONT_DIR


_HEBREW_FONT = "NotoSerifHebrew-Regular.ttf"
_GREEK_FONT = "NotoSerif-Regular.ttf"
_HEBREW_PROBE = "אבגדהוש"
_GREEK_PROBE = "λόγοςαβγ"


def doctor_report() -> dict:
    """Check WeasyPrint, bundled Hebrew and Greek fonts, and scripture-verify."""

    checks = [
        _weasyprint_check(),
        _font_check("hebrew_font", FONT_DIR / _HEBREW_FONT, _HEBREW_PROBE),
        _font_check("greek_font", FONT_DIR / _GREEK_FONT, _GREEK_PROBE),
        _scripture_verify_check(),
    ]
    return {"ok": all(item["ok"] for item in checks), "checks": checks}


def format_doctor(report: dict) -> str:
    lines = ["Open Bible Magazine doctor", ""]
    for item in report["checks"]:
        state = "ok" if item["ok"] else "fail"
        lines.append(f"  {item['name']:<18} {state:<4}  {item['detail']}")
        if item.get("suggestion") and not item["ok"]:
            lines.append(f"  {'':<18} {'':<4}  Suggestion: {item['suggestion']}")
    lines.append("")
    lines.append(f"  Result              {'PASS' if report['ok'] else 'FAIL'}")
    return "\n".join(lines)


def _weasyprint_check() -> dict:
    try:
        import weasyprint
    except Exception as exc:
        return {
            "name": "weasyprint",
            "ok": False,
            "detail": f"WeasyPrint could not be imported ({exc}).",
            "suggestion": "Install WeasyPrint and its Pango libraries, then run bible-mag doctor.",
        }
    version = getattr(weasyprint, "__version__", "")
    try:
        from weasyprint import HTML

        HTML(string="<html><body><p>ok</p></body></html>")
    except Exception as exc:
        return {
            "name": "weasyprint",
            "ok": False,
            "detail": f"WeasyPrint {version} is installed but its libraries failed ({exc}).",
            "suggestion": "Install libpango, libharfbuzz, and shared-mime-info, then run bible-mag doctor.",
        }
    return {
        "name": "weasyprint",
        "ok": True,
        "detail": f"WeasyPrint {version} and its system libraries imported.",
        "suggestion": "",
    }


def _font_check(name: str, path: Path, probe: str) -> dict:
    if not path.is_file():
        return {
            "name": name,
            "ok": False,
            "detail": f"Bundled font is missing: {path.name}.",
            "suggestion": "Reinstall open-bible-magazine so the font files are packaged.",
        }
    try:
        from fontTools.ttLib import TTFont
    except Exception as exc:
        return {
            "name": name,
            "ok": False,
            "detail": f"fontTools is required to read {path.name} ({exc}).",
            "suggestion": "Install WeasyPrint, which provides fontTools, then run bible-mag doctor.",
        }
    try:
        font = TTFont(path)
        try:
            cmap = font.getBestCmap() or {}
        finally:
            font.close()
    except Exception as exc:
        return {
            "name": name,
            "ok": False,
            "detail": f"Could not read {path.name} ({exc}).",
            "suggestion": "Reinstall open-bible-magazine so the font files are intact.",
        }
    missing = [char for char in probe if ord(char) not in cmap]
    if missing:
        shown = " ".join(f"U+{ord(char):04X}" for char in missing)
        return {
            "name": name,
            "ok": False,
            "detail": f"{path.name} does not cover {shown}.",
            "suggestion": f"Use a font that covers {shown}.",
        }
    return {
        "name": name,
        "ok": True,
        "detail": f"{path.name} covers {probe!r}.",
        "suggestion": "",
    }


def _scripture_verify_check() -> dict:
    try:
        import scripture_verify
    except Exception as exc:
        return {
            "name": "scripture_verify",
            "ok": False,
            "detail": f"scripture-verify could not be imported ({exc}).",
            "suggestion": 'pip install "scripture-verify>=2.5.0,<4.0.0"',
        }
    version = str(getattr(scripture_verify, "__version__", "") or "")
    if not _version_in_range(version):
        return {
            "name": "scripture_verify",
            "ok": False,
            "detail": f"scripture-verify {version or 'unknown'} is outside >=2.5.0,<4.0.0.",
            "suggestion": 'pip install "scripture-verify>=2.5.0,<4.0.0"',
        }
    return {
        "name": "scripture_verify",
        "ok": True,
        "detail": f"scripture-verify {version}.",
        "suggestion": "",
    }


def _version_in_range(text: str) -> bool:
    parts: list[int] = []
    for piece in text.split("."):
        digits = ""
        for char in piece:
            if char.isdigit():
                digits += char
            else:
                break
        if not digits:
            break
        parts.append(int(digits))
    if len(parts) < 2:
        return False
    while len(parts) < 3:
        parts.append(0)
    major, minor, patch = parts[0], parts[1], parts[2]
    if major < 2 or major >= 4:
        return False
    if major == 2 and (minor, patch) < (5, 0):
        return False
    return True
