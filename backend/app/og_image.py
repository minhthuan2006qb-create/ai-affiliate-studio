"""Share-preview image (1200x630) drawn from an article's own title.

Facebook shows this picture in the link card when a post links to an article.
It is generated from our text only, so no third-party photo is reused.
"""
from __future__ import annotations

import io
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageFont

WIDTH, HEIGHT = 1200, 630
BOLD_FONTS = (
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)
REGULAR_FONTS = (
    "/usr/share/fonts/truetype/noto/NotoSans-SemiBold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)


@lru_cache(maxsize=32)
def _font(bold: bool, size: int) -> ImageFont.ImageFont:
    for path in (BOLD_FONTS if bold else REGULAR_FONTS):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if draw.textlength(candidate, font=font) <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _fit_title(draw, title: str, max_width: int, max_lines: int = 4):
    for size in (68, 62, 56, 50, 46):
        font = _font(True, size)
        lines = _wrap(draw, title, font, max_width)
        if len(lines) <= max_lines:
            return font, lines, size
    font = _font(True, 46)
    lines = _wrap(draw, title, font, max_width)[:max_lines]
    lines[-1] = lines[-1].rstrip(" .,;:") + "…"
    return font, lines, 46


def _gradient(size, start, end, horizontal=True) -> Image.Image:
    w, h = size
    base = Image.new("RGB", size, start)
    top = Image.new("RGB", size, end)
    mask = Image.linear_gradient("L").resize(size)
    if horizontal:
        mask = mask.rotate(90, expand=True).resize(size)
    return Image.composite(top, base, mask)


def render_og_png(title: str, section: str, site_name: str, domain: str) -> bytes:
    img = _gradient((WIDTH, HEIGHT), (11, 13, 18), (26, 22, 38), horizontal=False)
    # Soft violet and pink glows.
    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    g.ellipse((-200, -260, 520, 380), fill=(139, 92, 246, 120))
    g.ellipse((820, 300, 1440, 900), fill=(236, 72, 153, 95))
    glow = glow.filter(ImageFilter.GaussianBlur(120))
    img = Image.alpha_composite(img.convert("RGBA"), glow)
    draw = ImageDraw.Draw(img)

    # Brand mark + name.
    mark = _gradient((64, 64), (139, 92, 246), (236, 72, 153)).convert("RGBA")
    mask = Image.new("L", (64, 64), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 63, 63), radius=18, fill=255)
    img.paste(mark, (64, 56), mask)
    initial = (site_name[:1] or "T").upper()
    f_mark = _font(True, 38)
    tw = draw.textlength(initial, font=f_mark)
    draw.text((64 + (64 - tw) / 2, 56 + 6), initial, font=f_mark, fill="white")
    draw.text((146, 64), site_name, font=_font(True, 38), fill=(241, 245, 249))

    # Section chip.
    f_chip = _font(True, 28)
    chip_w = int(draw.textlength(section, font=f_chip)) + 44
    draw.rounded_rectangle((64, 160, 64 + chip_w, 210), radius=25, fill=(46, 36, 78))
    draw.text((86, 166), section, font=f_chip, fill=(196, 181, 253))

    # Title.
    font, lines, size = _fit_title(draw, title, WIDTH - 128)
    y = 240
    for line in lines:
        draw.text((64, y), line, font=font, fill=(255, 255, 255))
        y += int(size * 1.22)

    # Footer bar.
    draw.rounded_rectangle((64, 530, WIDTH - 64, 590), radius=20, fill=(21, 25, 34))
    draw.text((92, 545), "Tóm tắt nhanh · Đọc bài gốc tại web", font=_font(False, 26), fill=(148, 163, 184))
    f_dom = _font(True, 26)
    dom_w = draw.textlength(domain, font=f_dom)
    draw.text((WIDTH - 92 - dom_w, 545), domain, font=f_dom, fill=(255, 122, 24))

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()
