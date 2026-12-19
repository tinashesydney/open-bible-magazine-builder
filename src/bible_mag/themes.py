"""Built-in magazine themes and colour overrides."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

COLOR = re.compile(r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})$")

COLOR_FIELDS = (
    "ink",
    "ink_deep",
    "accent",
    "accent_bright",
    "cream",
    "paper",
    "muted",
    "body",
    "rabbi",
    "rabbi_bg",
    "on_ink",
    "on_accent",
    "header",
)


@dataclass(frozen=True)
class Theme:
    """A print palette. Colours are CSS hex values."""

    name: str
    ink: str
    ink_deep: str
    accent: str
    accent_bright: str
    cream: str
    paper: str
    muted: str
    body: str
    rabbi: str
    rabbi_bg: str
    on_ink: str
    on_accent: str
    header: str

    def with_overrides(self, overrides: dict[str, str]) -> Theme:
        unknown = sorted(set(overrides) - set(COLOR_FIELDS))
        if unknown:
            fields = ", ".join(unknown)
            raise ValueError(f"Unknown theme colour {fields}.")
        bad = [f"{key}={value!r}" for key, value in overrides.items() if not COLOR.fullmatch(value)]
        if bad:
            raise ValueError("Theme colours must be hex values like #0B2545: " + ", ".join(bad))
        return replace(self, **overrides)


def _theme(**kwargs: str) -> Theme:
    return Theme(**kwargs)


NAVY_GOLD = _theme(
    name="navy-gold",
    ink="#0B2545",
    ink_deep="#07172C",
    accent="#C9A227",
    accent_bright="#E3BE4A",
    cream="#FBF6E9",
    paper="#F7F5EF",
    muted="#5D6373",
    body="#23262E",
    rabbi="#0F6E6A",
    rabbi_bg="#F1F7F6",
    on_ink="#F4F2EB",
    on_accent="#0B2545",
    header="#8A8F9C",
)

EMERALD_IVORY = _theme(
    name="emerald-ivory",
    ink="#0E3B34",
    ink_deep="#071F1B",
    accent="#C4A265",
    accent_bright="#E6D3A4",
    cream="#FBF7EF",
    paper="#F3F6F2",
    muted="#5E6A64",
    body="#24312C",
    rabbi="#7A3048",
    rabbi_bg="#F8F1F3",
    on_ink="#F6F3EA",
    on_accent="#0E3B34",
    header="#6D7A74",
)

BURGUNDY_CREAM = _theme(
    name="burgundy-cream",
    ink="#5C1A2E",
    ink_deep="#3A0F1C",
    accent="#C6A15B",
    accent_bright="#F0E2C4",
    cream="#FBF6EE",
    paper="#F8F1E7",
    muted="#6E5E62",
    body="#2C2226",
    rabbi="#0F6E6A",
    rabbi_bg="#F1F7F6",
    on_ink="#FBF6EE",
    on_accent="#5C1A2E",
    header="#8A7378",
)

THEMES: dict[str, Theme] = {
    NAVY_GOLD.name: NAVY_GOLD,
    EMERALD_IVORY.name: EMERALD_IVORY,
    BURGUNDY_CREAM.name: BURGUNDY_CREAM,
}


def resolve_theme(name: str, overrides: dict | None = None) -> Theme:
    """Return a built-in theme, with optional hex overrides applied."""

    key = (name or "navy-gold").strip()
    if key not in THEMES:
        known = ", ".join(THEMES)
        raise ValueError(f"Unknown theme {key!r}. Choose one of: {known}.")
    theme = THEMES[key]
    if not overrides:
        return theme
    cleaned = {str(k): str(v).strip() for k, v in overrides.items()}
    return theme.with_overrides(cleaned)
