"""Still frames drawn with Pillow: product stills for the Ken Burns move, the end card,
and the avatar placeholder used in $0 preview runs."""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ACCENT = (255, 229, 0)
DARK = (18, 18, 22)

_FONT_CANDIDATES = {
    True: ["C:/Windows/Fonts/arialbd.ttf", "/Library/Fonts/Arial Bold.ttf",
           "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
    False: ["C:/Windows/Fonts/arial.ttf", "/Library/Fonts/Arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
}


def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    for p in _FONT_CANDIDATES[bold]:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    print("warning: no TrueType font found, Cyrillic may render poorly", file=sys.stderr)
    return ImageFont.load_default(size)


def cover(img: Image.Image, w: int, h: int) -> Image.Image:
    s = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def fit(img: Image.Image, w: int, h: int) -> Image.Image:
    s = min(w / img.width, h / img.height)
    return img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, max_w: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=fnt) <= max_w or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    return lines + ([line] if line else [])


def _centered(draw, y: int, lines: list[str], fnt, fill, w: int, gap: int = 12) -> int:
    for ln in lines:
        tw = draw.textlength(ln, font=fnt)
        draw.text(((w - tw) / 2, y), ln, font=fnt, fill=fill)
        y += fnt.size + gap
    return y


def placeholder_product(product: dict, w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (w, h), (236, 232, 224))
    d = ImageDraw.Draw(img)
    f = font(w // 12)
    lines = wrap(d, product["product"], f, int(w * 0.8))
    _centered(d, h // 2 - len(lines) * (f.size + 12) // 2, lines, f, DARK, w)
    _centered(d, int(h * 0.82), ["фото товару → products/<id>/photos/"], font(w // 28, False), (90, 90, 90), w)
    return img


def product_still(photo: str | None, product: dict, out: Path, w: int, h: int, scale: int = 2) -> Path:
    """Blurred cover background + the product photo fitted in the middle, drawn at `scale`× so the
    zoom move has pixels to spend."""
    W, H = w * scale, h * scale
    src = Image.open(photo).convert("RGB") if photo else placeholder_product(product, 1200, 1200)
    bg = cover(src, W, H).filter(ImageFilter.GaussianBlur(40 * scale))
    bg = Image.blend(bg, Image.new("RGB", bg.size, DARK), 0.35)
    # Product card ends above 67% of the height: captions live in 68–73%.
    fg = fit(src, int(W * 0.9), int(H * 0.5))
    radius = 36 * scale
    blur = 18 * scale
    pad = blur * 3  # room for the whole Gaussian tail: a tighter canvas cuts the shadow off in a step
    # Even shadow: same rounded shape as the photo, centred under it, no offset to one side.
    shadow = Image.new("L", (fg.width + 2 * pad, fg.height + 2 * pad), 0)
    ImageDraw.Draw(shadow).rounded_rectangle((pad, pad, pad + fg.width, pad + fg.height), radius, fill=140)
    shadow = shadow.filter(ImageFilter.GaussianBlur(blur))
    x, y = (W - fg.width) // 2, (H - fg.height) // 2 - int(H * 0.08)
    bg.paste(Image.new("RGB", shadow.size, (0, 0, 0)), (x - pad, y - pad), shadow)
    mask = Image.new("L", fg.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, *fg.size), radius, fill=255)
    bg.paste(fg, (x, y), mask)
    bg.save(out)
    return out


def avatar_placeholder(name: str, out: Path, w: int, h: int) -> Path:
    img = Image.new("RGB", (w, h), (40, 44, 58))
    d = ImageDraw.Draw(img)
    for yy in range(h):  # soft vertical gradient
        c = int(40 + 30 * yy / h)
        d.line([(0, yy), (w, yy)], fill=(c, c + 4, c + 18))
    cx = w // 2
    d.ellipse((cx - 170, 430, cx + 170, 770), fill=(92, 98, 120))
    d.rounded_rectangle((cx - 330, 800, cx + 330, 1500), 160, fill=(92, 98, 120))
    _centered(d, int(h * 0.80), ["AI-АВАТАР"], font(72), (255, 255, 255), w)
    _centered(d, int(h * 0.80) + 95, [f"«{name}» · превʼю без витрат"], font(40, False), (200, 205, 220), w)
    img.save(out)
    return out


def endcard(product: dict, card_text: str, photo: str | None, out: Path, w: int, h: int) -> Path:
    img = Image.new("RGB", (w, h), DARK)
    src = Image.open(photo).convert("RGB") if photo else placeholder_product(product, 1200, 1200)
    pic = fit(src, int(w * 0.8), int(h * 0.42))
    mask = Image.new("L", pic.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, *pic.size), 40, fill=255)
    img.paste(pic, ((w - pic.width) // 2, int(h * 0.12)), mask)
    d = ImageDraw.Draw(img)
    y = int(h * 0.12) + pic.height + 60
    name_font = font(64)
    y = _centered(d, y, wrap(d, product["product"], name_font, int(w * 0.86)), name_font, (255, 255, 255), w)
    y = _centered(d, y + 20, [f"{product['price']} {product['currency']}"], font(120), ACCENT, w)
    f = font(66)
    tw = d.textlength(card_text, font=f)
    bw, bh = int(tw + 140), 150
    bx, by = (w - bw) // 2, y + 50
    d.rounded_rectangle((bx, by, bx + bw, by + bh), 75, fill=ACCENT)
    d.text(((w - tw) / 2, by + (bh - f.size) / 2 - 6), card_text, font=f, fill=DARK)
    img.save(out)
    return out
