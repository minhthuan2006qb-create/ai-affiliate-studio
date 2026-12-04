"""Portrait post image (1080x1350) for photo posts on Facebook.

Drawn only from our own text (title, short key points, source name), in the
Page's brand colours, so no third-party photo is reused.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from .og_image import _font, _wrap

WIDTH, HEIGHT = 1080, 1350
MARGIN = 80
AVATAR_DIR = Path(__file__).resolve().parent / "static" / "avatars"


def _rgb(hex_color: str) -> tuple[int, int, int]:
    value = hex_color.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def key_points(text: str, limit: int = 3, max_chars: int = 125) -> list[str]:
    """Up to `limit` short sentences from the summary, cut at word boundaries."""
    flat = re.sub(r"\s+", " ", text or "").strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", flat) if len(s.strip()) > 15]
    points = []
    for sentence in sentences[:limit]:
        if len(sentence) > max_chars:
            sentence = sentence[:max_chars].rsplit(" ", 1)[0].rstrip(",;:") + "…"
        points.append(sentence)
    return points


def _fit(draw, text: str, sizes: tuple[int, ...], width: int, max_lines: int):
    for size in sizes:
        font = _font(True, size)
        lines = _wrap(draw, text, font, width)
        if len(lines) <= max_lines:
            return font, lines, size
    size = sizes[-1]
    font = _font(True, size)
    lines = _wrap(draw, text, font, width)[:max_lines]
    lines[-1] = lines[-1].rstrip(" .,;:") + "…"
    return font, lines, size


def render_post_card(title: str, summary: str, page_name: str, source_name: str,
                     domain: str, brand_from: str, brand_to: str, avatar_slug: str = "") -> bytes:
    top, bottom = _rgb(brand_from), _rgb(brand_to)
    base = Image.new("RGB", (WIDTH, HEIGHT), top)
    mask = Image.linear_gradient("L").resize((WIDTH, HEIGHT))
    img = Image.composite(Image.new("RGB", (WIDTH, HEIGHT), bottom), base, mask).convert("RGBA")
    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    g.ellipse((620, -260, 1340, 420), fill=(255, 255, 255, 40))
    g.ellipse((-300, 900, 420, 1620), fill=(255, 255, 255, 28))
    img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(60)))
    draw = ImageDraw.Draw(img)

    # Header: Page avatar + name.
    x = MARGIN
    avatar = AVATAR_DIR / f"{avatar_slug}.png" if avatar_slug else None
    if avatar and avatar.is_file():
        pic = Image.open(avatar).convert("RGBA").resize((88, 88))
        circle = Image.new("L", (88, 88), 0)
        ImageDraw.Draw(circle).ellipse((0, 0, 87, 87), fill=255)
        img.paste(pic, (x, 70), circle)
        x += 108
    draw.text((x, 92), page_name, font=_font(True, 38), fill=(255, 255, 255))

    # Title.
    font, lines, size = _fit(draw, title, (78, 70, 62, 56, 50), WIDTH - 2 * MARGIN, 6)
    y = 220
    for line in lines:
        draw.text((MARGIN, y), line, font=font, fill=(255, 255, 255))
        y += int(size * 1.2)

    # Key points panel.
    points = key_points(summary)
    if points:
        f_point = _font(False, 36)
        wrapped = [_wrap(draw, p, f_point, WIDTH - 2 * MARGIN - 110) for p in points]
        line_h = 50
        panel_h = sum(len(w) for w in wrapped) * line_h + (len(wrapped) - 1) * 26 + 80
        y += 50
        if y + panel_h > 1170:  # too long: keep what fits
            while wrapped and y + panel_h > 1170:
                removed = wrapped.pop()
                panel_h -= len(removed) * line_h + 26
        draw.rounded_rectangle((MARGIN - 20, y, WIDTH - MARGIN + 20, y + panel_h), radius=36,
                               fill=(255, 255, 255, 240))
        py = y + 40
        dot = top
        for block in wrapped:
            draw.ellipse((MARGIN + 14, py + 14, MARGIN + 36, py + 36), fill=dot)
            for line in block:
                draw.text((MARGIN + 66, py), line, font=f_point, fill=(30, 30, 40))
                py += line_h
            py += 26

    # Footer.
    draw.rounded_rectangle((MARGIN - 20, 1210, WIDTH - MARGIN + 20, 1290), radius=28,
                           fill=tuple(int(c * 0.55) for c in bottom))
    f_foot = _font(True, 30)
    draw.text((MARGIN + 10, 1232), f"Nguồn: {source_name}"[:48], font=f_foot, fill=(255, 255, 255))
    dom_w = draw.textlength(domain, font=f_foot)
    draw.text((WIDTH - MARGIN - 10 - dom_w, 1232), domain, font=f_foot, fill=(255, 236, 160))

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()
