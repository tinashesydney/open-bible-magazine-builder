"""Print-on-demand page presets.

Trim size is the CSS page size. Bleed is outside that trim, on the edges a
printer actually trims. KDP adds 0.125 in on the outer edge and 0.125 in on
the top and the bottom (0.25 in of height). IngramSpark adds 0.125 in on the
three outer edges and leaves the gutter unbled.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PrintPreset:
    name: str
    trim_width: str
    trim_height: str
    page_size: str
    cover_width: str
    cover_height: str
    margin_top: str
    margin_bottom: str
    margin_inner: str
    margin_outer: str
    bleed_top: str
    bleed_bottom: str
    bleed_outer: str
    bleed_inner: str
    note: str


PRESETS: dict[str, PrintPreset] = {
    "a4": PrintPreset(
        name="a4",
        trim_width="210mm",
        trim_height="297mm",
        page_size="A4",
        cover_width="210mm",
        cover_height="297mm",
        margin_top="16mm",
        margin_bottom="18mm",
        margin_inner="16mm",
        margin_outer="16mm",
        bleed_top="0",
        bleed_bottom="0",
        bleed_outer="0",
        bleed_inner="0",
        note="A4 trim, no bleed",
    ),
    "a5": PrintPreset(
        name="a5",
        trim_width="148mm",
        trim_height="210mm",
        page_size="148mm 210mm",
        cover_width="148mm",
        cover_height="210mm",
        margin_top="12mm",
        margin_bottom="14mm",
        margin_inner="14mm",
        margin_outer="12mm",
        bleed_top="0",
        bleed_bottom="0",
        bleed_outer="0",
        bleed_inner="0",
        note="A5 trim, no bleed",
    ),
    "letter": PrintPreset(
        name="letter",
        trim_width="8.5in",
        trim_height="11in",
        page_size="8.5in 11in",
        cover_width="8.5in",
        cover_height="11in",
        margin_top="0.7in",
        margin_bottom="0.75in",
        margin_inner="0.85in",
        margin_outer="0.7in",
        bleed_top="0",
        bleed_bottom="0",
        bleed_outer="0",
        bleed_inner="0",
        note="US Letter trim, no bleed",
    ),
    "kdp-6x9": PrintPreset(
        name="kdp-6x9",
        trim_width="6in",
        trim_height="9in",
        page_size="6in 9in",
        cover_width="6.125in",
        cover_height="9.25in",
        margin_top="0.5in",
        margin_bottom="0.6in",
        margin_inner="0.75in",
        margin_outer="0.5in",
        bleed_top="0.125in",
        bleed_bottom="0.125in",
        bleed_outer="0.125in",
        bleed_inner="0",
        note="KDP 6x9: 0.125in outer bleed and 0.25in added height",
    ),
    "ingram-6x9": PrintPreset(
        name="ingram-6x9",
        trim_width="6in",
        trim_height="9in",
        page_size="6in 9in",
        cover_width="6.125in",
        cover_height="9.25in",
        margin_top="0.5in",
        margin_bottom="0.5in",
        margin_inner="0.75in",
        margin_outer="0.5in",
        bleed_top="0.125in",
        bleed_bottom="0.125in",
        bleed_outer="0.125in",
        bleed_inner="0",
        note="IngramSpark 6x9: 0.125in bleed on three outer edges",
    ),
}


def get_preset(name: str | None) -> PrintPreset:
    key = (name or "a4").strip().lower()
    preset = PRESETS.get(key)
    if preset is None:
        choices = ", ".join(sorted(PRESETS))
        raise ValueError(f"Unknown print preset {name!r}. Choose one of: {choices}.")
    return preset
