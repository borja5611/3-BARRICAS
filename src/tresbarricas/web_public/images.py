"""Imágenes de producto genéricas (sin logotipos ni etiquetas reales), en WebP."""

from __future__ import annotations

import io
import textwrap
from functools import lru_cache

from PIL import Image, ImageDraw

from ..fonts import font

FONDO = "#f6f3ee"
COLORES = {
    "tinto": "#6b1e2e",
    "blanco": "#d9c77a",
    "rosado": "#e8a0a8",
    "espumoso": "#c9b37e",
    "generoso": "#8a4b2a",
    "otro": "#9a9a9f",
}


def _botella(draw: ImageDraw.ImageDraw, color: str, cx: int, top: int) -> None:
    # Cuello, hombros y cuerpo de una botella genérica.
    draw.rounded_rectangle([cx - 18, top, cx + 18, top + 120], radius=8, fill=color)
    draw.rectangle([cx - 22, top + 10, cx + 22, top + 26], fill="#2b2b2b")
    draw.ellipse([cx - 70, top + 100, cx + 70, top + 220], fill=color)
    draw.rounded_rectangle([cx - 70, top + 160, cx + 70, top + 480], radius=22, fill=color)
    # Etiqueta neutra
    draw.rounded_rectangle([cx - 56, top + 280, cx + 56, top + 380], radius=6, fill="#fbf9f4", outline="#d8d2c4")


@lru_cache(maxsize=64)
def imagen_producto(codigo: str, bodega: str, denominacion: str, tipo: str) -> bytes:
    img = Image.new("RGB", (600, 800), FONDO)
    d = ImageDraw.Draw(img)
    _botella(d, COLORES.get(tipo, COLORES["otro"]), 300, 80)
    d.text((300, 610), bodega.upper(), fill="#1d1d1f", font=font(30, bold=True), anchor="mm")
    y = 655
    for linea in textwrap.wrap(denominacion, width=26)[:3]:
        d.text((300, y), linea, fill="#6e6e73", font=font(24), anchor="mm")
        y += 32
    d.text((300, 770), "Imagen genérica de demostración", fill="#9a9a9f", font=font(16), anchor="mm")
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=80, method=4)
    return buf.getvalue()
