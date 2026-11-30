"""Fuentes para Pillow en el orden de la sección 3.3 (portabilidad Windows/macOS/Linux)."""

from __future__ import annotations

from functools import lru_cache

from PIL import ImageFont

CANDIDATAS = [
    "DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]
CANDIDATAS_NEGRITA = [
    "DejaVuSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]


@lru_cache(maxsize=64)
def font(size: int, bold: bool = False) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    for name in (CANDIDATAS_NEGRITA if bold else []) + CANDIDATAS:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # pragma: no cover - Pillow antiguo
        return ImageFont.load_default()
