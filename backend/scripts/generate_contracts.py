"""Render the contract texts in data/contracts_src/ as scanned-looking, image-only PDFs.

The PDFs contain no text layer, only page images (slightly rotated, greyish, noisy),
so the only way to read them back is OCR, like a real paper archive.

Run from backend/:  .venv\\Scripts\\python.exe -m scripts.generate_contracts

Markup in the .txt files:
  !text   small italic banner      # text   title
  ## text section heading          (a) ...  indented sub-clause
"""
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app import config

DPI = 200
PAGE_W, PAGE_H = 1654, 2339          # A4 at 200 DPI
MARGIN_X, MARGIN_TOP, MARGIN_BOTTOM = 170, 170, 190
FONTS = "C:/Windows/Fonts/"

font_body = ImageFont.truetype(FONTS + "times.ttf", 31)
font_bold = ImageFont.truetype(FONTS + "timesbd.ttf", 33)
font_title = ImageFont.truetype(FONTS + "timesbd.ttf", 46)
font_banner = ImageFont.truetype(FONTS + "timesi.ttf", 24)


def wrap(text: str, font, width: int) -> list[str]:
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if font.getlength(trial) <= width:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def layout(src_lines: list[str]) -> list[list[tuple]]:
    """Turn markup lines into pages of (x, y, text, font) draw commands."""
    pages, page, y = [], [], MARGIN_TOP
    usable = PAGE_W - 2 * MARGIN_X

    def new_page():
        nonlocal page, y
        pages.append(page)
        page, y = [], MARGIN_TOP

    for raw in src_lines:
        raw = raw.rstrip()
        if not raw:
            continue
        if raw.startswith("!"):
            font, text, indent, centered, gap_before = font_banner, raw[1:], 0, True, 0
        elif raw.startswith("## "):
            font, text, indent, centered, gap_before = font_bold, raw[3:], 0, False, 26
        elif raw.startswith("# "):
            font, text, indent, centered, gap_before = font_title, raw[2:], 0, True, 20
        elif raw.startswith("("):
            font, text, indent, centered, gap_before = font_body, raw, 60, False, 6
        else:
            font, text, indent, centered, gap_before = font_body, raw, 0, False, 12

        wrapped = wrap(text, font, usable - indent)
        line_h = int(font.size * 1.45)
        if y + gap_before + line_h * min(len(wrapped), 2) > PAGE_H - MARGIN_BOTTOM:
            new_page()
        y += gap_before
        for line in wrapped:
            if y + line_h > PAGE_H - MARGIN_BOTTOM:
                new_page()
            x = (PAGE_W - font.getlength(line)) / 2 if centered else MARGIN_X + indent
            page.append((x, y, line, font))
            y += line_h
        y += 8
    if page:
        pages.append(page)
    return pages


def scan_effect(img: Image.Image, rng: random.Random) -> Image.Image:
    img = img.rotate(rng.uniform(-0.7, 0.7), resample=Image.BICUBIC, fillcolor=255, expand=False)
    img = img.filter(ImageFilter.GaussianBlur(0.7))
    arr = np.asarray(img).astype(np.float32)
    arr = arr * 0.93 + 10                                   # greyish paper, slightly faded ink
    arr += np.random.default_rng(rng.randint(0, 10**6)).normal(0, 9, arr.shape)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="L")


def render(src_path, out_path, seed: int) -> int:
    rng = random.Random(seed)
    images = []
    for page in layout(src_path.read_text(encoding="utf-8").splitlines()):
        img = Image.new("L", (PAGE_W, PAGE_H), 255)
        draw = ImageDraw.Draw(img)
        for x, y, text, font in page:
            draw.text((x, y), text, font=font, fill=20)
        images.append(scan_effect(img, rng))
    images[0].save(out_path, "PDF", resolution=DPI, save_all=True, append_images=images[1:])
    return len(images)


def main():
    config.CONTRACTS_PDF_DIR.mkdir(parents=True, exist_ok=True)
    for i, src in enumerate(sorted((config.DATA_DIR / "contracts_src").glob("*.txt"))):
        out = config.CONTRACTS_PDF_DIR / f"{src.stem}.pdf"
        n = render(src, out, seed=i)
        print(f"{out.name}: {n} page(s)")


if __name__ == "__main__":
    main()
