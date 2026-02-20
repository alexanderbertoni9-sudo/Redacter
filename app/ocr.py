from __future__ import annotations

import shutil

import fitz
import pytesseract
from PIL import Image

from app.color import median_rgb_from_pil
from app.models import OCRWord


def tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def render_page_image(page: fitz.Page, dpi: int) -> Image.Image:
    scale = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
    return Image.frombytes("RGB", [pix.width, pix.height], pix.samples)


def run_ocr_on_image(
    image: Image.Image,
    scale: float,
    confidence_threshold: float = 40.0,
) -> list[OCRWord]:
    if scale <= 0:
        raise ValueError("scale must be > 0")

    data = pytesseract.image_to_data(
        image,
        output_type=pytesseract.Output.DICT,
    )

    words: list[OCRWord] = []
    count = len(data.get("text", []))
    for i in range(count):
        text = (data["text"][i] or "").strip()
        if not text:
            continue

        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            continue
        if conf < confidence_threshold:
            continue

        left = int(data["left"][i])
        top = int(data["top"][i])
        width = int(data["width"][i])
        height = int(data["height"][i])
        if width <= 0 or height <= 0:
            continue

        rect = fitz.Rect(
            left / scale,
            top / scale,
            (left + width) / scale,
            (top + height) / scale,
        )
        rgb = median_rgb_from_pil(image.crop((left, top, left + width, top + height)))
        words.append(OCRWord(text=text, rect=rect, rgb=rgb))

    return words


def insert_invisible_text(page: fitz.Page, word: OCRWord) -> None:
    fontsize = max(1.0, word.rect.height * 0.8)
    page.insert_textbox(
        word.rect,
        word.text,
        fontsize=fontsize,
        fontname="helv",
        color=(0, 0, 0),
        render_mode=3,
        overlay=True,
    )
