"""H12 · Responsive en todas las pantallas (v4, sección 14)."""

from __future__ import annotations

import re
from pathlib import Path

from tresbarricas.config import DOCS_DIR, PROJECT_ROOT
from tresbarricas.web.templating import STATIC_DIR, TEMPLATES_DIR


def _plantillas():
    return sorted(TEMPLATES_DIR.rglob("*.html"))


def test_meta_viewport_con_viewport_fit_en_todas_las_plantillas():
    completas = [f for f in _plantillas() if "<html" in f.read_text(encoding="utf-8")] + [PROJECT_ROOT / "visor" / "index.html"]
    assert len(completas) > 10
    for f in completas:
        t = f.read_text(encoding="utf-8")
        assert re.search(r'<meta name="viewport" content="[^"]*width=device-width[^"]*viewport-fit=cover', t), f


def test_ninguna_anchura_fija_en_linea_mayor_de_480():
    for f in _plantillas():
        for estilo in re.findall(r'style="([^"]*)"', f.read_text(encoding="utf-8")):
            for m in re.finditer(r"(?<![-\w])width:\s*(\d+)px", estilo):
                assert int(m.group(1)) <= 480, (f.name, estilo)


def test_data_label_en_las_tablas_del_panel():
    for f in sorted((TEMPLATES_DIR / "interno").glob("*.html")):
        for tabla in re.findall(r"<table\b.*?</table>", f.read_text(encoding="utf-8"), re.S):
            apertura = tabla.split(">", 1)[0]
            if "sin-tarjetas" in apertura or "calendario-mapa" in apertura:
                continue
            assert "tarjetas" in apertura, (f.name, apertura)
            if "<tbody></tbody>" in tabla:  # se rellena con JavaScript desde una plantilla con data-label
                continue
            assert "data-label" in tabla, (f.name, apertura)


def test_capa_responsive_en_todas_las_bases():
    for f in _plantillas():
        t = f.read_text(encoding="utf-8")
        if "<html" in t and "etiquetas" not in f.name:
            assert "/static/responsive.css" in t, f
    css = (STATIC_DIR / "responsive.css").read_text(encoding="utf-8")
    for regla in ("100dvh", "safe-area-inset", "clamp(", "max(16px", "min-height: 44px", "data-label", "max-width: 100%"):
        assert regla in css, regla


def test_checklist_manual():
    t = (DOCS_DIR / "CHECKLIST_RESPONSIVE.md").read_text(encoding="utf-8")
    for ancho in ("360", "390", "768", "1024", "1440", "1920"):
        assert f"| {ancho} " in t or f" {ancho} |" in t
    assert t.count("☐") >= 100
    assert Path(DOCS_DIR).exists()
