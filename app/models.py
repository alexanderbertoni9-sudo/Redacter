from __future__ import annotations

from dataclasses import dataclass

import fitz


RGB = tuple[int, int, int]


@dataclass(frozen=True)
class RedactionOptions:
    miss_rate: float = 0.02
    seed: int | None = None
    ocr_enabled: bool = True
    ocr_trigger_native_word_count: int = 5
    ocr_dpi: int = 300


@dataclass(frozen=True)
class WordBox:
    text: str
    rect: fitz.Rect
    rgb: RGB


@dataclass(frozen=True)
class OCRWord:
    text: str
    rect: fitz.Rect
    rgb: RGB
