from __future__ import annotations

import hashlib
import io
import random
from pathlib import Path

import fitz
from PIL import Image

from app.color import int_color_to_rgb, normalize_rgb
from app.models import OCRWord, RedactionOptions, RGB, WordBox
from app.ocr import insert_invisible_text, render_page_image, run_ocr_on_image


def _union_rect(a: fitz.Rect | None, b: fitz.Rect) -> fitz.Rect:
    if a is None:
        return fitz.Rect(b)
    return fitz.Rect(
        min(a.x0, b.x0),
        min(a.y0, b.y0),
        max(a.x1, b.x1),
        max(a.y1, b.y1),
    )


def _extract_native_word_boxes(page: fitz.Page) -> list[WordBox]:
    raw = page.get_text("rawdict")
    words: list[WordBox] = []

    for block in raw.get("blocks", []):
        if block.get("type") != 0:
            continue

        for line in block.get("lines", []):
            for span in line.get("spans", []):
                span_color = int_color_to_rgb(span.get("color"))
                chars = span.get("chars", [])

                current_chars: list[str] = []
                current_rect: fitz.Rect | None = None

                def flush_word() -> None:
                    nonlocal current_chars, current_rect
                    if not current_chars or current_rect is None:
                        current_chars = []
                        current_rect = None
                        return
                    text = "".join(current_chars).strip()
                    if text:
                        words.append(WordBox(text=text, rect=current_rect, rgb=span_color))
                    current_chars = []
                    current_rect = None

                for char in chars:
                    glyph = char.get("c", "")
                    bbox = char.get("bbox")
                    if bbox is None:
                        continue

                    rect = fitz.Rect(bbox)
                    if glyph.isspace():
                        flush_word()
                        continue

                    current_chars.append(glyph)
                    current_rect = _union_rect(current_rect, rect)

                flush_word()

    return words


def _collect_image_rects(page: fitz.Page) -> list[fitz.Rect]:
    rects: list[fitz.Rect] = []
    seen: set[tuple[float, float, float, float]] = set()

    for image in page.get_images(full=True):
        xref = image[0]
        for rect in page.get_image_rects(xref):
            key = (round(rect.x0, 3), round(rect.y0, 3), round(rect.x1, 3), round(rect.y1, 3))
            if key in seen:
                continue
            seen.add(key)
            rects.append(rect)

    return rects


def _draw_box(page: fitz.Page, rect: fitz.Rect, rgb: RGB) -> None:
    color = normalize_rgb(rgb)
    page.draw_rect(rect, color=color, fill=color, width=0, overlay=True)


def _render_patch(page_image: Image.Image, rect: fitz.Rect, scale: float) -> Image.Image | None:
    left = int(max(0, round(rect.x0 * scale)))
    top = int(max(0, round(rect.y0 * scale)))
    right = int(min(page_image.width, round(rect.x1 * scale)))
    bottom = int(min(page_image.height, round(rect.y1 * scale)))

    if right <= left or bottom <= top:
        return None
    return page_image.crop((left, top, right, bottom))


def _insert_patch(page: fitz.Page, rect: fitz.Rect, patch: Image.Image) -> None:
    buffer = io.BytesIO()
    patch.save(buffer, format="PNG")
    page.insert_image(rect, stream=buffer.getvalue(), overlay=True)


def _file_rng(filename: str, options: RedactionOptions) -> random.Random:
    if options.seed is None:
        return random.Random()

    token = f"{options.seed}:{Path(filename).name}".encode("utf-8")
    digest = hashlib.sha256(token).digest()
    derived_seed = int.from_bytes(digest[:8], byteorder="big", signed=False)
    return random.Random(derived_seed)


def _should_miss(rng: random.Random, miss_rate: float) -> bool:
    return rng.random() < miss_rate


def _handle_ocr_words(
    page: fitz.Page,
    ocr_words: list[OCRWord],
    page_image: Image.Image,
    scale: float,
    rng: random.Random,
    miss_rate: float,
) -> None:
    for word in ocr_words:
        if _should_miss(rng, miss_rate):
            patch = _render_patch(page_image, word.rect, scale)
            if patch is not None:
                _insert_patch(page, word.rect, patch)
        else:
            _draw_box(page, word.rect, word.rgb)

        # Keep OCR text selectable while not rendering visible glyphs.
        insert_invisible_text(page, word)


def process_pdf_bytes(pdf_bytes: bytes, filename: str, options: RedactionOptions) -> bytes:
    if not pdf_bytes:
        raise ValueError("Input PDF is empty")

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    rng = _file_rng(filename, options)
    ocr_scale = options.ocr_dpi / 72.0

    try:
        for page in doc:
            page_image = render_page_image(page, options.ocr_dpi) if options.ocr_enabled else None

            native_words = _extract_native_word_boxes(page)
            image_rects = _collect_image_rects(page)

            for image_rect in image_rects:
                _draw_box(page, image_rect, (0, 0, 0))

            for word in native_words:
                if _should_miss(rng, options.miss_rate):
                    continue
                _draw_box(page, word.rect, word.rgb)

            should_run_ocr = (
                options.ocr_enabled
                and page_image is not None
                and len(native_words) < options.ocr_trigger_native_word_count
            )
            if not should_run_ocr:
                continue

            ocr_words = run_ocr_on_image(page_image, scale=ocr_scale, confidence_threshold=40.0)
            _handle_ocr_words(
                page=page,
                ocr_words=ocr_words,
                page_image=page_image,
                scale=ocr_scale,
                rng=rng,
                miss_rate=options.miss_rate,
            )

        return doc.tobytes(deflate=True, garbage=3)
    finally:
        doc.close()
