"""Flat SVG infographics: chains, timelines, and comparisons."""

from __future__ import annotations

import html

from bible_mag.blocks import Graphic
from bible_mag.themes import Theme


def render_infographic(graphic: Graphic, theme: Theme) -> str:
    """Return an SVG string for a study graphic."""

    if graphic.kind == "timeline":
        svg = _timeline(graphic, theme)
    elif graphic.kind == "chain":
        svg = _chain(graphic, theme)
    elif graphic.kind == "comparison":
        svg = _comparison(graphic, theme)
    else:
        raise ValueError(f"Unknown infographic type {graphic.kind!r}.")
    label = html.escape(graphic.title)
    return svg.replace("<svg ", f'<svg role="img" aria-label="{label}" ', 1)


def _timeline(graphic: Graphic, theme: Theme) -> str:
    count = len(graphic.items)
    width = 640
    # Centered labels sit on the end nodes, so those nodes stay in from the edges.
    inset = 92 if count <= 4 else 72
    left = inset
    right = width - inset
    gap = 0 if count < 2 else (right - left) / (count - 1)
    axis_y = 28
    parts = [_open(width, 168)]
    parts.append(
        f'<line x1="{left}" y1="{axis_y}" x2="{right}" y2="{axis_y}" '
        f'stroke="{theme.accent}" stroke-width="3" stroke-linecap="round"/>'
    )
    limit = 16 if count <= 4 else 13
    for index, item in enumerate(graphic.items):
        x = left + gap * index
        parts.append(
            f'<circle cx="{x:.1f}" cy="{axis_y}" r="11" fill="{theme.cream}" '
            f'stroke="{theme.ink}" stroke-width="2.4"/>'
        )
        parts.append(f'<circle cx="{x:.1f}" cy="{axis_y}" r="4.2" fill="{theme.accent}"/>')
        y = axis_y + 28
        parts.append(_text(x, y, f"{index + 1:02d}", 8, theme.accent, 800))
        y += 18
        for line in _wrap(item.label, limit)[:3]:
            parts.append(_text(x, y, line, 11, theme.ink, 700))
            y += 14
        for line in _wrap(item.detail, limit + 2)[:2]:
            parts.append(_text(x, y, line, 9, theme.muted, 500))
            y += 12
    parts.append("</svg>")
    return "".join(parts)


def _chain(graphic: Graphic, theme: Theme) -> str:
    count = len(graphic.items)
    width = 640
    arrow = 16
    margin = 2
    card_w = (width - margin * 2 - arrow * (count - 1)) / count
    height = 132
    card_h = 112
    y = 8
    parts = [_open(width, height)]
    for index, item in enumerate(graphic.items):
        x = margin + index * (card_w + arrow)
        parts.append(
            f'<rect x="{x:.1f}" y="{y}" width="{card_w:.1f}" height="{card_h}" rx="8" '
            f'fill="#FFFFFF" stroke="#E4DCC4" />'
        )
        parts.append(
            f'<rect x="{x:.1f}" y="{y}" width="{card_w:.1f}" height="7" rx="3" fill="{theme.ink}"/>'
        )
        parts.append(
            f'<rect x="{x:.1f}" y="{y + 4}" width="{card_w:.1f}" height="4" fill="{theme.ink}"/>'
        )
        cx = x + card_w / 2
        parts.append(_text(cx, y + 28, f"{index + 1:02d}", 8, theme.accent, 800))
        text_y = y + 48
        limit = max(10, int(card_w / 8.2))
        for line in _wrap(item.label, limit)[:3]:
            parts.append(_text(cx, text_y, line, 12, theme.ink, 700))
            text_y += 15
        text_y += 2
        for line in _wrap(item.detail, limit + 1)[:3]:
            parts.append(_text(cx, text_y, line, 9, theme.muted, 500))
            text_y += 12
        if index < count - 1:
            ax = x + card_w + 2
            mid = y + card_h / 2
            parts.append(
                f'<polygon points="{ax:.1f},{mid - 6:.1f} {ax + arrow - 4:.1f},{mid:.1f} '
                f'{ax:.1f},{mid + 6:.1f}" fill="{theme.accent}"/>'
            )
    parts.append("</svg>")
    return "".join(parts)


def _comparison(graphic: Graphic, theme: Theme) -> str:
    width = 640
    panel_w = 300
    gap = width - panel_w * 2
    left_x = 0
    right_x = panel_w + gap
    header_h = 36
    rows = []
    for item in graphic.items:
        left_lines = _wrap(item.label, 32)[:3] or [""]
        right_lines = _wrap(item.detail, 32)[:3] or [""]
        rows.append((left_lines, right_lines, 16 + 15 * max(len(left_lines), len(right_lines))))
    body_h = sum(row[2] for row in rows)
    height = header_h + body_h + 4
    parts = [_open(width, height)]
    parts.append(
        f'<rect x="{left_x}" y="0" width="{panel_w}" height="{height - 2}" rx="8" fill="{theme.cream}"/>'
    )
    parts.append(
        f'<rect x="{right_x}" y="0" width="{panel_w}" height="{height - 2}" rx="8" fill="{theme.ink}"/>'
    )
    parts.append(
        f'<rect x="{left_x}" y="0" width="{panel_w}" height="{header_h}" rx="8" fill="{theme.ink}"/>'
    )
    parts.append(
        f'<rect x="{left_x}" y="{header_h - 10}" width="{panel_w}" height="10" fill="{theme.ink}"/>'
    )
    parts.append(
        f'<rect x="{right_x}" y="0" width="{panel_w}" height="{header_h}" rx="8" fill="{theme.accent}"/>'
    )
    parts.append(
        f'<rect x="{right_x}" y="{header_h - 10}" width="{panel_w}" height="10" fill="{theme.accent}"/>'
    )
    parts.append(_text(left_x + panel_w / 2, 23, graphic.left, 11, theme.cream, 800))
    parts.append(_text(right_x + panel_w / 2, 23, graphic.right, 11, theme.on_accent, 800))
    y = header_h
    for left_lines, right_lines, row_h in rows:
        y += row_h
        parts.append(
            f'<line x1="{left_x + 14}" y1="{y}" x2="{left_x + panel_w - 14}" y2="{y}" '
            f'stroke="{theme.accent}" stroke-width="0.6" opacity="0.45"/>'
        )
        parts.append(
            f'<line x1="{right_x + 14}" y1="{y}" x2="{right_x + panel_w - 14}" y2="{y}" '
            f'stroke="{theme.accent}" stroke-width="0.6" opacity="0.35"/>'
        )
        ly = y - row_h + 20
        for line in left_lines:
            parts.append(_text(left_x + panel_w / 2, ly, line, 11, theme.ink, 500))
            ly += 15
        ry = y - row_h + 20
        for line in right_lines:
            parts.append(_text(right_x + panel_w / 2, ry, line, 11, theme.on_ink, 500))
            ry += 15
    parts.append("</svg>")
    return "".join(parts)


def _open(width: float, height: float) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="100%" preserveAspectRatio="xMidYMin meet">'
    )


def _text(x: float, y: float, value: str, size: float, fill: str, weight: int) -> str:
    safe = html.escape(value)
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="middle" fill="{fill}" '
        f'font-family="Montserrat, sans-serif" font-size="{size}" font-weight="{weight}">{safe}</text>'
    )


def _wrap(text: str, limit: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        trial = f"{current} {word}"
        if len(trial) <= limit:
            current = trial
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines
