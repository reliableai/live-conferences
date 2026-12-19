from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_SANS = "/usr/share/fonts/truetype/macos/Inter-Regular.ttf"
FONT_SANS_MED = "/usr/share/fonts/truetype/macos/Inter-Medium.ttf"
FONT_SANS_BOLD = "/usr/share/fonts/truetype/macos/Inter-Bold.ttf"
FONT_SERIF = "/usr/share/fonts/truetype/noto/NotoSerif-Regular.ttf"
FONT_SERIF_BOLD = "/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf"

BG = (14, 20, 28)
PANEL = (23, 32, 44)
INK = (244, 239, 230)
MUTED = (176, 184, 194)
ACCENT = (214, 92, 74)
GOLD = (232, 196, 122)
LINE = (48, 60, 76)


DESIGN_SIZE = (1920, 1080)


def render_slide(
    dest: Path,
    *,
    width: int,
    height: int,
    conference: str,
    kicker: str,
    title: str,
    heading: str,
    bullets: list[str],
    figure_path: str | None,
    slide_index: int,
    slide_count: int,
    footer: str,
) -> None:
    """Draw one slide. 16:9 outputs are laid out at 1920x1080 and scaled down."""
    out_size = (width, height)
    if width * 9 == height * 16:
        width, height = DESIGN_SIZE
    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 18, height), fill=ACCENT)

    sans = _font(FONT_SANS, 28)
    sans_med = _font(FONT_SANS_MED, 26)
    sans_bold = _font(FONT_SANS_BOLD, 30)
    small = _font(FONT_SANS, 22)
    serif = _font(FONT_SERIF_BOLD, 54 if figure_path else 62)

    draw.text((64, 42), conference.upper(), font=sans_med, fill=GOLD)
    draw.text((64, 82), kicker, font=small, fill=MUTED)

    title_font = serif
    title_lines = wrap_text(draw, title if slide_index == 0 else heading, title_font, width - 160 if not figure_path else 860)
    y = 140
    for line in title_lines[:3]:
        draw.text((64, y), line, font=title_font, fill=INK)
        y += title_font.size + 10

    content_top = y + 24
    text_width = 860 if figure_path else width - 160
    bullet_font = _font(FONT_SANS, 32)
    for bullet in bullets[:4]:
        lines = wrap_text(draw, bullet, bullet_font, text_width - 36)
        draw.ellipse((68, content_top + 12, 82, content_top + 26), fill=ACCENT)
        for line in lines[:3]:
            draw.text((100, content_top), line, font=bullet_font, fill=INK)
            content_top += 42
        content_top += 16

    if figure_path and Path(figure_path).exists():
        _paste_figure(image, figure_path, box=(980, 150, width - 56, height - 110))

    # Progress bar
    bar_y = height - 46
    draw.rectangle((64, bar_y, width - 64, bar_y + 8), fill=LINE)
    progress = (slide_index + 1) / max(slide_count, 1)
    draw.rectangle((64, bar_y, 64 + int((width - 128) * progress), bar_y + 8), fill=ACCENT)
    draw.text((64, height - 86), footer, font=small, fill=MUTED)
    draw.text((width - 220, height - 86), f"{slide_index + 1} / {slide_count}", font=small, fill=MUTED)

    if (width, height) != out_size:
        image = image.resize(out_size, Image.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    image.save(dest, "PNG")


def render_poster(slide_path: Path, dest: Path) -> None:
    image = Image.open(slide_path).convert("RGB")
    image.thumbnail((1280, 720))
    dest.parent.mkdir(parents=True, exist_ok=True)
    image.save(dest, "PNG", optimize=True)


def _paste_figure(canvas: Image.Image, figure_path: str, box: tuple[int, int, int, int]) -> None:
    figure = Image.open(figure_path).convert("RGB")
    x0, y0, x1, y1 = box
    max_w, max_h = x1 - x0, y1 - y0
    figure.thumbnail((max_w, max_h))
    px = x0 + (max_w - figure.width) // 2
    py = y0 + (max_h - figure.height) // 2
    panel = Image.new("RGB", (figure.width + 16, figure.height + 16), PANEL)
    canvas.paste(panel, (px - 8, py - 8))
    canvas.paste(figure, (px, py))


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    words = (text or "").split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = word if not current else f"{current} {word}"
        if draw.textlength(trial, font=font) <= max_width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()
