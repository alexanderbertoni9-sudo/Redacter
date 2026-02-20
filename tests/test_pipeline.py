from __future__ import annotations

import io

import fitz
import pytest
from PIL import Image, ImageDraw

from app.models import RedactionOptions
from app.ocr import tesseract_available
from app.pdf_pipeline import process_pdf_bytes


def _make_text_pdf(word_count: int = 120, color: tuple[float, float, float] = (0, 0, 1)) -> bytes:
    doc = fitz.open()
    page = doc.new_page()

    x0 = 50
    y0 = 70
    dx = 62
    dy = 22
    words_per_row = 8

    for i in range(word_count):
        x = x0 + (i % words_per_row) * dx
        y = y0 + (i // words_per_row) * dy
        page.insert_text((x, y), f"word{i}", fontsize=14, color=color)

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _make_image_pdf() -> bytes:
    image = Image.new("RGB", (300, 180), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((20, 20, 280, 160), fill=(220, 20, 20))
    draw.text((40, 75), "IMG", fill=(255, 255, 255))

    png = io.BytesIO()
    image.save(png, format="PNG")

    doc = fitz.open()
    page = doc.new_page(width=320, height=220)
    page.insert_image(fitz.Rect(10, 20, 310, 200), stream=png.getvalue())
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _make_scanned_pdf(text: str = "HELLO OCR") -> bytes:
    # Build native text first, then flatten to image-only PDF.
    source = fitz.open()
    page = source.new_page(width=900, height=320)
    page.insert_text((90, 190), text, fontsize=96, color=(0, 0, 0))
    pix = page.get_pixmap(matrix=fitz.Matrix(2.5, 2.5), alpha=False)
    image_bytes = pix.tobytes("png")

    scanned = fitz.open()
    scanned_page = scanned.new_page(width=900, height=320)
    scanned_page.insert_image(scanned_page.rect, stream=image_bytes)

    source.close()
    out = scanned.tobytes()
    scanned.close()
    return out


def _page_image(pdf_bytes: bytes, dpi: int = 144) -> Image.Image:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc[0]
    scale = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    doc.close()
    return img


def _white_ratio(image: Image.Image, rect: fitz.Rect, dpi: int = 144) -> float:
    scale = dpi / 72.0
    left = max(0, int(rect.x0 * scale))
    top = max(0, int(rect.y0 * scale))
    right = min(image.width, int(rect.x1 * scale))
    bottom = min(image.height, int(rect.y1 * scale))

    if right <= left or bottom <= top:
        return 0.0

    crop = image.crop((left, top, right, bottom))
    pixels = list(crop.getdata())
    if not pixels:
        return 0.0

    white = sum(1 for r, g, b in pixels if r > 240 and g > 240 and b > 240)
    return white / len(pixels)


def test_determinism_with_seed() -> None:
    pdf = _make_text_pdf(word_count=140)
    options = RedactionOptions(miss_rate=0.35, seed=1234, ocr_enabled=False)

    out1 = process_pdf_bytes(pdf, "input.pdf", options)
    out2 = process_pdf_bytes(pdf, "input.pdf", options)

    assert out1 == out2


def test_non_determinism_without_seed() -> None:
    pdf = _make_text_pdf(word_count=180)
    options = RedactionOptions(miss_rate=0.5, seed=None, ocr_enabled=False)

    outputs = {process_pdf_bytes(pdf, "input.pdf", options) for _ in range(4)}

    assert len(outputs) > 1


def test_native_text_stays_copyable() -> None:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 100), "alpha beta gamma", fontsize=18, color=(0, 0, 0))
    source = doc.tobytes()
    doc.close()

    out = process_pdf_bytes(
        source,
        "copyable.pdf",
        RedactionOptions(miss_rate=0.0, seed=9, ocr_enabled=False),
    )

    result = fitz.open(stream=out, filetype="pdf")
    text = result[0].get_text("text")
    result.close()

    assert "alpha" in text
    assert "beta" in text
    assert "gamma" in text


def test_image_regions_are_blacked_out() -> None:
    source = _make_image_pdf()
    out = process_pdf_bytes(
        source,
        "image.pdf",
        RedactionOptions(miss_rate=0.0, seed=1, ocr_enabled=False),
    )

    image = _page_image(out, dpi=72)
    center = image.getpixel((160, 110))

    assert center[0] < 25
    assert center[1] < 25
    assert center[2] < 25


def test_miss_behavior_leaves_some_words_visible() -> None:
    source = _make_text_pdf(word_count=160, color=(0, 0, 1))
    out = process_pdf_bytes(
        source,
        "miss.pdf",
        RedactionOptions(miss_rate=0.5, seed=777, ocr_enabled=False),
    )

    src_doc = fitz.open(stream=source, filetype="pdf")
    words = src_doc[0].get_text("words")
    src_doc.close()

    rendered = _page_image(out, dpi=144)

    visible_like = 0
    boxed_like = 0
    for word in words[:80]:
        rect = fitz.Rect(word[0], word[1], word[2], word[3])
        ratio = _white_ratio(rendered, rect, dpi=144)
        if ratio > 0.12:
            visible_like += 1
        if ratio < 0.02:
            boxed_like += 1

    assert visible_like > 0
    assert boxed_like > 0


@pytest.mark.skipif(not tesseract_available(), reason="tesseract is not installed")
def test_ocr_path_adds_extractable_text_for_scanned_pdf() -> None:
    scanned = _make_scanned_pdf("HELLO OCR")

    out = process_pdf_bytes(
        scanned,
        "scanned.pdf",
        RedactionOptions(miss_rate=0.0, seed=10, ocr_enabled=True, ocr_trigger_native_word_count=5),
    )

    result = fitz.open(stream=out, filetype="pdf")
    extracted = result[0].get_text("text").lower().strip()
    result.close()

    assert len(extracted) > 0
    assert "hello" in extracted or "ocr" in extracted
