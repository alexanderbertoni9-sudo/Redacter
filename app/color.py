from __future__ import annotations

from PIL import Image

from app.models import RGB


def clamp_rgb(rgb: RGB) -> RGB:
    return (
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def normalize_rgb(rgb: RGB) -> tuple[float, float, float]:
    r, g, b = clamp_rgb(rgb)
    return (r / 255.0, g / 255.0, b / 255.0)


def int_color_to_rgb(color_value: int | None) -> RGB:
    if color_value is None:
        return (0, 0, 0)
    color_value = int(color_value)
    return (
        (color_value >> 16) & 0xFF,
        (color_value >> 8) & 0xFF,
        color_value & 0xFF,
    )


def _median_from_histogram(histogram: list[int]) -> int:
    if not histogram:
        return 0
    total = sum(histogram)
    if total <= 0:
        return 0

    midpoint = total / 2.0
    cumulative = 0
    for value, count in enumerate(histogram):
        cumulative += count
        if cumulative >= midpoint:
            return value
    return 0


def median_rgb_from_pil(image: Image.Image) -> RGB:
    if image.width <= 0 or image.height <= 0:
        return (0, 0, 0)

    rgb_image = image.convert("RGB")
    histogram = rgb_image.histogram()
    if len(histogram) < 768:
        return (0, 0, 0)

    r = _median_from_histogram(histogram[0:256])
    g = _median_from_histogram(histogram[256:512])
    b = _median_from_histogram(histogram[512:768])
    return (r, g, b)
