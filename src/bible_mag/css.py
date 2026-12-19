"""Magazine stylesheet for A4 WeasyPrint books."""

from __future__ import annotations

import re
from pathlib import Path

from bible_mag.presets import PrintPreset, get_preset
from bible_mag.themes import Theme

FONT_DIR = Path(__file__).resolve().parent / "fonts"

FONT_FACES = (
    ("Montserrat", 400, "normal", "Montserrat-Regular.ttf", "truetype"),
    ("Montserrat", 500, "normal", "Montserrat-Medium.ttf", "truetype"),
    ("Montserrat", 700, "normal", "Montserrat-Bold.ttf", "truetype"),
    ("Montserrat", 800, "normal", "Montserrat-ExtraBold.ttf", "truetype"),
    ("Source Serif 4", 400, "normal", "SourceSerif4-Regular.otf", "opentype"),
    ("Source Serif 4", 400, "italic", "SourceSerif4-It.otf", "opentype"),
    ("Source Serif 4", 600, "normal", "SourceSerif4-Semibold.otf", "opentype"),
    ("Source Serif 4", 700, "normal", "SourceSerif4-Bold.otf", "opentype"),
    ("Noto Serif", 400, "normal", "NotoSerif-Regular.ttf", "truetype"),
    ("Noto Serif", 400, "italic", "NotoSerif-Italic.ttf", "truetype"),
    ("Noto Serif", 700, "normal", "NotoSerif-Bold.ttf", "truetype"),
    ("Noto Serif Hebrew", 400, "normal", "NotoSerifHebrew-Regular.ttf", "truetype"),
    ("Noto Serif Hebrew", 700, "normal", "NotoSerifHebrew-Bold.ttf", "truetype"),
)


class FontError(RuntimeError):
    """A bundled font file is missing from the installation."""


def font_face_css() -> str:
    """`@font-face` rules that point at the fonts shipped with the package."""

    rules: list[str] = []
    missing: list[str] = []
    for family, weight, style, filename, kind in FONT_FACES:
        path = FONT_DIR / filename
        if not path.is_file():
            missing.append(filename)
            continue
        rules.append(
            "@font-face {"
            f'font-family: "{family}"; '
            f"font-style: {style}; "
            f"font-weight: {weight}; "
            f'src: url("{path.as_uri()}") format("{kind}"); '
            "}"
        )
    if missing:
        raise FontError("Bundled fonts are missing: " + ", ".join(missing))
    return "\n".join(rules)


def build_css(theme: Theme, header: str, footer: str, *, preset: str | PrintPreset = "a4") -> str:
    """Return the full document stylesheet for one resolved theme and page preset."""

    page = preset if isinstance(preset, PrintPreset) else get_preset(preset)
    mapping = {
        "INK": theme.ink,
        "INK_DEEP": theme.ink_deep,
        "ACCENT": theme.accent,
        "ACCENT_BRIGHT": theme.accent_bright,
        "CREAM": theme.cream,
        "PAPER": theme.paper,
        "MUTED": theme.muted,
        "BODY": theme.body,
        "RABBI": theme.rabbi,
        "RABBI_BG": theme.rabbi_bg,
        "ON_INK": theme.on_ink,
        "ON_ACCENT": theme.on_accent,
        "HEADER": theme.header,
        "RUNNING_HEADER": css_string(header),
        "RUNNING_FOOTER": css_string(footer),
        "PAGE_SIZE": page.page_size,
        "COVER_WIDTH": page.cover_width,
        "COVER_HEIGHT": page.cover_height,
        "MARGIN_TOP": page.margin_top,
        "MARGIN_BOTTOM": page.margin_bottom,
        "MARGIN_INNER": page.margin_inner,
        "MARGIN_OUTER": page.margin_outer,
        "BLEED_TOP": page.bleed_top,
        "BLEED_BOTTOM": page.bleed_bottom,
        "BLEED_OUTER": page.bleed_outer,
        "BLEED_INNER": page.bleed_inner,
        "BLEED_NOTE": page.note.replace("*/", ""),
    }
    css = _STYLESHEET
    for key, value in mapping.items():
        css = css.replace(f"@@{key}@@", value)
    leftover = re.findall(r"@@[A-Z0-9_]+@@", css)
    if leftover:
        raise RuntimeError("Unresolved stylesheet tokens: " + ", ".join(leftover))
    return font_face_css() + "\n" + css


def css_string(value: str) -> str:
    """Escape a running header or footer for a CSS ``content`` string.

    Special characters and non-ASCII characters use a six-digit hex escape
    (``\\0000e9``). Six digits end the escape, so a following hex digit such
    as ``a`` or ``0`` stays a separate character. ``<``, ``>``, ``&``, quotes,
    and backslashes are escaped the same way, so a title cannot close the
    surrounding ``<style>`` element.
    """

    text = (value or "").replace("@@", "").replace("\r", " ").replace("\n", " ")
    pieces: list[str] = []
    for char in text:
        code = ord(char)
        if char in '\\"<>&' or code < 0x20 or code == 0x7F or code > 0x7E:
            pieces.append(f"\\{code:06x}")
        else:
            pieces.append(char)
    return '"' + "".join(pieces) + '"'


_STYLESHEET = """
/* @@BLEED_NOTE@@ */
@page {
  size: @@PAGE_SIZE@@;
  margin-top: @@MARGIN_TOP@@;
  margin-bottom: @@MARGIN_BOTTOM@@;
  margin-left: @@MARGIN_INNER@@;
  margin-right: @@MARGIN_OUTER@@;
  bleed-top: @@BLEED_TOP@@;
  bleed-bottom: @@BLEED_BOTTOM@@;
  bleed-left: @@BLEED_INNER@@;
  bleed-right: @@BLEED_OUTER@@;
}
@page :right {
  margin-top: @@MARGIN_TOP@@;
  margin-bottom: @@MARGIN_BOTTOM@@;
  margin-left: @@MARGIN_INNER@@;
  margin-right: @@MARGIN_OUTER@@;
  bleed-top: @@BLEED_TOP@@;
  bleed-bottom: @@BLEED_BOTTOM@@;
  bleed-left: @@BLEED_INNER@@;
  bleed-right: @@BLEED_OUTER@@;
  @top-left { content: none; }
  @top-right {
    content: @@RUNNING_HEADER@@;
    font-family: "Montserrat", sans-serif;
    font-weight: 500;
    font-size: 7.4pt;
    color: @@HEADER@@;
    letter-spacing: 0.4px;
  }
  @bottom-left {
    content: @@RUNNING_FOOTER@@;
    font-family: "Montserrat", sans-serif;
    font-weight: 500;
    font-size: 7.4pt;
    color: @@HEADER@@;
    letter-spacing: 0.3px;
  }
  @bottom-right {
    content: counter(page);
    font-family: "Montserrat", sans-serif;
    font-weight: 700;
    font-size: 9pt;
    color: @@INK@@;
  }
}
@page :left {
  margin-top: @@MARGIN_TOP@@;
  margin-bottom: @@MARGIN_BOTTOM@@;
  margin-left: @@MARGIN_OUTER@@;
  margin-right: @@MARGIN_INNER@@;
  bleed-top: @@BLEED_TOP@@;
  bleed-bottom: @@BLEED_BOTTOM@@;
  bleed-left: @@BLEED_OUTER@@;
  bleed-right: @@BLEED_INNER@@;
  @top-right { content: none; }
  @top-left {
    content: @@RUNNING_HEADER@@;
    font-family: "Montserrat", sans-serif;
    font-weight: 500;
    font-size: 7.4pt;
    color: @@HEADER@@;
    letter-spacing: 0.4px;
  }
  @bottom-right {
    content: @@RUNNING_FOOTER@@;
    font-family: "Montserrat", sans-serif;
    font-weight: 500;
    font-size: 7.4pt;
    color: @@HEADER@@;
    letter-spacing: 0.3px;
  }
  @bottom-left {
    content: counter(page);
    font-family: "Montserrat", sans-serif;
    font-weight: 700;
    font-size: 9pt;
    color: @@INK@@;
  }
}
@page cover {
  size: @@COVER_WIDTH@@ @@COVER_HEIGHT@@;
  margin: 0;
  bleed: 0;
  @top-left { content: none; }
  @top-right { content: none; }
  @bottom-left { content: none; }
  @bottom-right { content: none; }
}
@page contents {
  @top-left { content: none; }
  @top-right { content: none; }
  @bottom-left { content: none; }
  @bottom-right { content: none; }
}
@page opener {
  size: @@PAGE_SIZE@@;
  margin-top: @@MARGIN_TOP@@;
  margin-bottom: @@MARGIN_BOTTOM@@;
  margin-left: @@MARGIN_INNER@@;
  margin-right: @@MARGIN_OUTER@@;
  @top-left { content: none; }
  @top-right { content: none; }
  @bottom-left {
    content: @@RUNNING_FOOTER@@;
    font-family: "Montserrat", sans-serif;
    font-weight: 500;
    font-size: 7.4pt;
    color: @@HEADER@@;
    letter-spacing: 0.3px;
  }
  @bottom-right {
    content: counter(page);
    font-family: "Montserrat", sans-serif;
    font-weight: 700;
    font-size: 9pt;
    color: @@INK@@;
  }
}


html, body { margin: 0; padding: 0; }

body {
  font-family: "Source Serif 4", "Noto Serif", "Noto Serif Hebrew", serif;
  font-size: 10.1pt;
  line-height: 1.46;
  color: @@BODY@@;
  hyphens: auto;
}

section.coverpage {
  page: cover;
  position: relative;
  width: @@COVER_WIDTH@@;
  height: @@COVER_HEIGHT@@;
  overflow: hidden;
  background:
    radial-gradient(ellipse at 92% 8%, rgba(255, 255, 255, 0.10), transparent 42%),
    linear-gradient(165deg, @@INK@@ 0%, @@INK_DEEP@@ 78%);
}
.cover-frame {
  position: absolute;
  top: 10mm; right: 10mm; bottom: 10mm; left: 10mm;
  border: 0.35mm solid @@ACCENT@@;
}
.cover-frame-inner {
  position: absolute;
  top: 12.2mm; right: 12.2mm; bottom: 12.2mm; left: 12.2mm;
  border: 0.15mm solid @@ACCENT_BRIGHT@@;
  opacity: 0.55;
}
p.cover-mark {
  position: absolute;
  top: 16mm;
  left: 18mm;
  right: 18mm;
  margin: 0;
  font-family: "Montserrat", sans-serif;
  font-weight: 700;
  font-size: 8pt;
  letter-spacing: 3.2px;
  text-transform: uppercase;
  color: @@ACCENT_BRIGHT@@;
}
.cover-content {
  position: absolute;
  left: 18mm;
  right: 18mm;
  bottom: 18mm;
}
.cover-badge {
  display: inline-block;
  background: @@ACCENT@@;
  color: @@ON_ACCENT@@;
  font-family: "Montserrat", sans-serif;
  font-weight: 800;
  font-size: 8.5pt;
  letter-spacing: 2.2px;
  text-transform: uppercase;
  padding: 2.2mm 5mm;
  border-radius: 1.5mm;
  margin: 0 0 6mm;
}
p.cover-series {
  font-family: "Montserrat", sans-serif;
  font-weight: 700;
  font-size: 10.5pt;
  letter-spacing: 3.4px;
  text-transform: uppercase;
  color: @@ACCENT_BRIGHT@@;
  margin: 0 0 3mm;
}
h1.cover-title {
  font-family: "Montserrat", sans-serif;
  font-weight: 800;
  font-size: 40pt;
  line-height: 1.02;
  color: #FFFFFF;
  margin: 0 0 5mm;
  letter-spacing: -0.6px;
  bookmark-level: 1;
}
h1.cover-title.long { font-size: 30pt; }
h1.cover-title.longer { font-size: 24pt; }
.cover-rule { width: 42mm; height: 1.8mm; background: @@ACCENT@@; margin: 0 0 5.5mm; }
p.cover-sub {
  font-family: "Source Serif 4", serif;
  font-style: italic;
  font-size: 16pt;
  color: @@CREAM@@;
  margin: 0 0 6mm;
  line-height: 1.3;
}
p.cover-meta {
  font-family: "Montserrat", sans-serif;
  font-weight: 500;
  font-size: 9pt;
  color: @@ON_INK@@;
  line-height: 1.65;
  margin: 0 0 10mm;
  border-left: 3px solid @@ACCENT@@;
  padding-left: 4mm;
}
p.cover-footer {
  font-family: "Montserrat", sans-serif;
  font-weight: 500;
  font-size: 8pt;
  letter-spacing: 0.4px;
  color: @@ACCENT_BRIGHT@@;
  border-top: 1px solid @@ACCENT@@;
  padding-top: 3.5mm;
  margin: 0;
}

section.contents { page: contents; break-before: page; page-break-before: always; }
p.eyebrow {
  font-family: "Montserrat", sans-serif;
  font-weight: 700;
  font-size: 9pt;
  letter-spacing: 3px;
  text-transform: uppercase;
  color: @@ACCENT@@;
  margin: 4mm 0 2mm;
}
section.contents h2 {
  font-family: "Montserrat", sans-serif;
  font-weight: 800;
  font-size: 30pt;
  color: @@INK@@;
  border: none;
  margin: 0 0 2mm;
  line-height: 1.05;
  padding: 0;
}
p.contents-sub {
  font-family: "Source Serif 4", serif;
  font-style: italic;
  font-size: 11pt;
  color: @@MUTED@@;
  margin: 0 0 7mm;
}
table.toc {
  border: none;
  width: 100%;
  border-collapse: separate;
  border-spacing: 0 2.2mm;
  margin: 0 0 6mm;
}
table.toc td {
  border: none;
  padding: 2.4mm 3mm;
  font-family: "Montserrat", sans-serif;
  font-weight: 500;
  font-size: 9.5pt;
  color: @@INK@@;
  background: @@PAPER@@;
  vertical-align: middle;
}
table.toc td.toc-num {
  width: 14mm;
  text-align: center;
  background: @@INK@@;
  border-radius: 2mm 0 0 2mm;
}
table.toc td.toc-title { border-radius: 0; }
table.toc td.toc-page {
  width: 14mm;
  text-align: right;
  border-radius: 0 2mm 2mm 0;
  font-weight: 700;
}
table.toc a { color: inherit; text-decoration: none; }
table.toc td.toc-page a::after { content: target-counter(attr(href), page); }
span.tn {
  font-family: "Montserrat", sans-serif;
  font-weight: 800;
  color: @@ACCENT@@;
  font-size: 11pt;
}
table.toc tr.toc-sub td { background: transparent; padding-top: 0.4mm; padding-bottom: 0.4mm; }
table.toc tr.toc-sub td.toc-num { background: transparent; }
table.toc tr.toc-sub td.toc-title {
  font-size: 8.5pt;
  font-weight: 500;
  color: @@MUTED@@;
  padding-left: 6mm;
}
table.toc tr.toc-sub td.toc-page { color: @@ACCENT@@; font-size: 8.5pt; }

div.howto {
  background: @@INK@@;
  color: @@ON_INK@@;
  border-radius: 3mm;
  padding: 5mm 7mm 4.5mm;
  margin: 2mm 0 7mm;
  border-left: 2.5mm solid @@ACCENT@@;
  break-inside: avoid;
  page-break-inside: avoid;
}
div.howto h3 {
  font-family: "Montserrat", sans-serif;
  font-weight: 700;
  color: @@ACCENT@@;
  font-size: 11pt;
  margin: 0 0 1.5mm;
  letter-spacing: 0.4px;
}
div.howto h3::before { display: none; }
div.howto p { color: @@ON_INK@@; margin: 0; font-size: 10pt; }
p.copyright {
  font-family: "Montserrat", sans-serif;
  font-weight: 400;
  font-size: 7.8pt;
  color: @@MUTED@@;
  line-height: 1.5;
  border-top: 1.5px solid @@ACCENT@@;
  padding-top: 3mm;
  margin: 5mm 0 0;
}
p.copyright.small { border-top: none; margin-top: 1.5mm; padding-top: 0; }

.opener {
  page: opener;
  break-before: page;
  page-break-before: always;
  margin: -16mm -16mm 6mm -16mm;
  background: @@INK@@;
  padding: 10mm 16mm 6.2mm 16mm;
  border-bottom: 1.6mm solid @@ACCENT@@;
  break-after: avoid;
  page-break-after: avoid;
  break-inside: avoid;
  page-break-inside: avoid;
}
span.opnum {
  display: block;
  font-family: "Montserrat", sans-serif;
  font-weight: 800;
  font-size: 28pt;
  color: @@ACCENT@@;
  line-height: 1;
  letter-spacing: -1px;
}
span.opnum::before {
  content: "CHAPTER ";
  font-size: 9pt;
  letter-spacing: 3px;
  font-weight: 700;
  vertical-align: middle;
  margin-right: 2mm;
  color: @@ACCENT_BRIGHT@@;
}
h1.optitle {
  display: block;
  font-family: "Montserrat", sans-serif;
  font-weight: 700;
  font-size: 18.5pt;
  color: #FFFFFF;
  line-height: 1.15;
  margin: 1.6mm 0 0;
  padding: 0;
  border: none;
  bookmark-level: 1;
}
span.opdeck {
  display: block;
  font-family: "Source Serif 4", serif;
  font-style: italic;
  font-size: 11pt;
  color: @@CREAM@@;
  line-height: 1.35;
  margin-top: 2mm;
}

h1 {
  font-family: "Montserrat", sans-serif;
  font-weight: 700;
  color: @@INK@@;
  font-size: 16pt;
}
h2 {
  font-family: "Montserrat", sans-serif;
  font-weight: 700;
  color: @@INK@@;
  font-size: 14pt;
  border-bottom: 1.5px solid @@ACCENT@@;
  padding-bottom: 2pt;
  margin-top: 16pt;
  break-after: avoid;
  page-break-after: avoid;
  bookmark-level: 2;
}
h3 {
  font-family: "Montserrat", sans-serif;
  font-weight: 700;
  color: @@INK@@;
  font-size: 11.4pt;
  margin-top: 11pt;
  break-after: avoid;
  page-break-after: avoid;
}
h3::before {
  content: "";
  display: inline-block;
  width: 3.1mm;
  height: 3.1mm;
  background: @@ACCENT@@;
  border-radius: 0.8mm;
  margin-right: 2.4mm;
  vertical-align: 0.4mm;
}
p, li { orphans: 3; widows: 3; }
p { margin: 0 0 2.2mm; }

a { color: @@INK@@; }

[dir="rtl"],
bdi,
span[lang="he"],
span[lang="grc"],
span[lang="el"] {
  unicode-bidi: isolate;
}
.verse,
.word {
  break-inside: avoid;
  page-break-inside: avoid;
}

div.verse {
  background: @@CREAM@@;
  border-left: 5px solid @@ACCENT@@;
  border-radius: 0 3mm 3mm 0;
  padding: 2.8mm 5.2mm 1.6mm 5.2mm;
  margin: 3.2mm 0;
  break-inside: avoid;
  page-break-inside: avoid;
}
div.verse blockquote {
  border: none;
  background: none;
  margin: 0;
  padding: 0;
  font-style: italic;
  font-size: 11pt;
  line-height: 1.46;
  color: @@INK@@;
}
div.verse blockquote p { margin: 0 0 1.5mm; }
div.verse blockquote p:last-child { margin-bottom: 0; }
p.vref {
  font-family: "Montserrat", sans-serif;
  font-weight: 700;
  font-size: 8.5pt;
  letter-spacing: 1.3px;
  text-transform: uppercase;
  color: @@INK@@;
  margin: 0 0 1.8mm;
  break-after: avoid;
  page-break-after: avoid;
}

div.words {
  display: flex;
  flex-wrap: wrap;
  gap: 3.5mm;
  margin: 3.6mm 0 4mm;
  break-inside: avoid;
  page-break-inside: avoid;
}
div.word {
  flex: 1 1 40mm;
  background: #FFFFFF;
  border: 1px solid #E4DCC4;
  border-top: 3px solid @@INK@@;
  border-radius: 2.5mm;
  padding: 2.6mm 3mm 2.8mm;
  text-align: center;
  break-inside: avoid;
  page-break-inside: avoid;
}
div.word div.orig {
  font-size: 22pt;
  color: @@INK@@;
  line-height: 1.35;
  font-family: "Noto Serif", "Noto Serif Hebrew", serif;
  font-weight: 700;
}
div.word div.orig.heb {
  direction: rtl;
  font-family: "Noto Serif Hebrew", serif;
}
div.word div.orig.el { font-family: "Noto Serif", serif; }
div.word div.tr {
  font-family: "Montserrat", sans-serif;
  font-weight: 700;
  font-size: 10.6pt;
  color: @@INK@@;
  margin-top: 1mm;
}
div.word div.st {
  font-family: "Montserrat", sans-serif;
  font-weight: 500;
  font-size: 7.8pt;
  color: @@MUTED@@;
  letter-spacing: 0.4px;
}
div.word div.mn {
  font-family: "Source Serif 4", serif;
  font-style: italic;
  font-size: 9.3pt;
  color: @@BODY@@;
  margin-top: 1.3mm;
}

figure.infographic {
  break-inside: avoid;
  page-break-inside: avoid;
  margin: 4.2mm 0;
  padding: 3.4mm 4mm 3.2mm;
  background: #FFFFFF;
  border: 1px solid #E2D6B8;
  border-top: 3.5px solid @@INK@@;
  border-radius: 2.5mm;
}
figure.infographic svg { display: block; width: 100%; height: auto; }
p.ig-eyebrow {
  font-family: "Montserrat", sans-serif;
  font-weight: 700;
  font-size: 7.6pt;
  letter-spacing: 2px;
  text-transform: uppercase;
  color: @@ACCENT@@;
  margin: 0 0 0.8mm;
}
p.ig-title {
  font-family: "Montserrat", sans-serif;
  font-weight: 800;
  font-size: 12.2pt;
  color: @@INK@@;
  margin: 0 0 2.6mm;
  break-after: avoid;
  page-break-after: avoid;
}
p.ig-cap {
  font-family: "Montserrat", sans-serif;
  font-weight: 400;
  font-size: 7.9pt;
  color: @@MUTED@@;
  margin: 2.4mm 0 0;
  padding-left: 3mm;
  border-left: 2px solid @@ACCENT@@;
  line-height: 1.45;
}

div.take {
  background: @@INK@@;
  border-radius: 3mm;
  padding: 3.2mm 6mm 2.2mm;
  margin: 4mm 0 2mm;
  break-inside: avoid;
  page-break-inside: avoid;
  break-before: avoid;
  page-break-before: avoid;
  border-left: 2.5mm solid @@ACCENT@@;
}
p.takeh {
  font-family: "Montserrat", sans-serif;
  font-weight: 800;
  font-size: 9.5pt;
  letter-spacing: 2.1px;
  text-transform: uppercase;
  color: @@ACCENT@@;
  margin: 0 0 1.6mm;
  break-after: avoid;
  page-break-after: avoid;
}
div.take ul { margin: 0; padding-left: 5mm; }
div.take li { color: @@ON_INK@@; margin-bottom: 1.15mm; font-size: 9.6pt; }
div.take li::marker { color: @@ACCENT@@; }

blockquote {
  border-left: 3px solid @@ACCENT@@;
  margin: 3mm 0 3mm 1mm;
  padding: 1mm 3mm;
  background: @@CREAM@@;
}
em { font-style: italic; }
strong { font-weight: 600; }

ul, ol { margin: 1.5mm 0 3mm; padding-left: 5.5mm; }
ul li { margin-bottom: 1.4mm; }
ul li::marker { color: @@ACCENT@@; }

table:not(.toc) {
  width: 100%;
  border-collapse: collapse;
  margin: 3mm 0 4mm;
  font-size: 9.2pt;
  break-inside: avoid;
  page-break-inside: avoid;
}
table:not(.toc) th {
  font-family: "Montserrat", sans-serif;
  font-weight: 700;
  background: @@INK@@;
  color: @@CREAM@@;
  text-align: left;
  padding: 1.6mm 2.4mm;
}
table:not(.toc) td {
  border-bottom: 0.3mm solid #E4DCC4;
  padding: 1.5mm 2.4mm;
  vertical-align: top;
}

img { max-width: 100%; height: auto; }
p.caption, figcaption {
  font-family: "Montserrat", sans-serif;
  font-weight: 400;
  font-size: 8pt;
  color: @@MUTED@@;
  margin: 1.2mm 0 4mm;
  padding-left: 3mm;
  border-left: 2px solid @@ACCENT@@;
  break-before: avoid;
  page-break-before: avoid;
}
code {
  font-family: "Liberation Mono", "DejaVu Sans Mono", monospace;
  font-size: 0.88em;
  background: @@PAPER@@;
  padding: 0 0.8mm;
}

span[lang="he"] {
  font-family: "Noto Serif Hebrew", serif;
  direction: rtl;
  unicode-bidi: isolate;
}
span[lang="el"],
span[lang="grc"] {
  font-family: "Noto Serif", serif;
  unicode-bidi: isolate;
}

div.rabbi {
  background: @@RABBI_BG@@;
  border-left: 5px solid @@RABBI@@;
  border-radius: 0 3mm 3mm 0;
  padding: 2.6mm 5mm 1.6mm 5mm;
  margin: 3.4mm 0;
  break-inside: avoid;
  page-break-inside: avoid;
}
p.rhead, p.fhead {
  font-family: "Montserrat", sans-serif;
  font-weight: 700;
  font-size: 8.2pt;
  letter-spacing: 1.3px;
  text-transform: uppercase;
  margin: 0 0 1.4mm;
  break-after: avoid;
  page-break-after: avoid;
}
p.rhead { color: @@RABBI@@; }
p.rhead::before {
  content: "";
  display: inline-block;
  width: 3.4mm;
  height: 4.2mm;
  margin-right: 2mm;
  vertical-align: -0.8mm;
  background: @@RABBI@@;
  border-radius: 0.6mm 0.6mm 1.2mm 1.2mm;
  box-shadow: inset 0 0 0 0.55mm @@RABBI_BG@@, inset 0 0 0 0.95mm @@RABBI@@;
}
div.rabbi p { font-size: 9.5pt; line-height: 1.44; color: #1F2D2C; }
div.rabbi p.rsource { color: @@RABBI@@; font-family: "Montserrat", sans-serif; font-size: 8pt; font-weight: 600; }

div.faith {
  background: @@INK@@;
  border-left: 5px solid @@ACCENT@@;
  border-radius: 0 3mm 3mm 0;
  padding: 2.8mm 5mm 1.6mm 5mm;
  margin: 3.4mm 0;
  break-inside: avoid;
  page-break-inside: avoid;
}
p.fhead { color: @@ACCENT_BRIGHT@@; }
p.fhead::before {
  content: "";
  display: inline-block;
  width: 3mm;
  height: 4.2mm;
  margin-right: 2mm;
  vertical-align: -0.8mm;
  background: @@ACCENT@@;
  border-radius: 50% 50% 50% 50% / 65% 65% 35% 35%;
}
div.faith p { font-size: 9.5pt; line-height: 1.44; color: @@ON_INK@@; }
div.faith p.rsource {
  color: @@ACCENT_BRIGHT@@;
  font-family: "Montserrat", sans-serif;
  font-size: 8pt;
  font-weight: 600;
}
div.faith em, div.rabbi em { font-style: italic; }
div.rabbi p:last-child, div.faith p:last-child, div.take li:last-child { margin-bottom: 0; }
"""
