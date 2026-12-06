"""OCR: turn image-only PDF pages back into lines of text with RapidOCR (runs locally on CPU)."""
from functools import lru_cache
from pathlib import Path

import numpy as np
import pymupdf
from rapidocr_onnxruntime import RapidOCR

OCR_DPI = 200


@lru_cache(maxsize=1)
def _engine() -> RapidOCR:
    return RapidOCR()


def _group_into_lines(boxes: list) -> list[tuple[str, float]]:
    """RapidOCR returns word/phrase boxes; merge boxes on the same row into one line (top to bottom, left to right)."""
    items = []
    for box, text, score in boxes:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        items.append({"y": sum(ys) / 4, "h": max(ys) - min(ys), "x": min(xs), "text": text, "score": float(score)})
    items.sort(key=lambda i: i["y"])

    rows: list[list[dict]] = []
    for item in items:
        if rows and abs(item["y"] - rows[-1][0]["y"]) < 0.5 * max(item["h"], rows[-1][0]["h"]):
            rows[-1].append(item)
        else:
            rows.append([item])

    lines = []
    for row in rows:
        row.sort(key=lambda i: i["x"])
        lines.append((" ".join(i["text"] for i in row), min(i["score"] for i in row)))
    return lines


def ocr_pdf(path: Path) -> list[dict]:
    """Return one dict per page: {"page": n, "lines": [...], "confidence": avg}."""
    pages = []
    with pymupdf.open(path) as doc:
        for n, page in enumerate(doc, start=1):
            pix = page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csRGB)
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
            result, _ = _engine()(img)
            lines = _group_into_lines(result or [])
            pages.append({
                "page": n,
                "lines": [text for text, _ in lines],
                "confidence": round(sum(s for _, s in lines) / max(len(lines), 1), 4),
            })
    return pages
