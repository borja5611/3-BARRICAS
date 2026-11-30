"""Mapa SVG propio (10.8): proyección equirectangular, sin teselas externas."""

from __future__ import annotations

from html import escape

LAT_MIN, LAT_MAX = 40.40, 40.61
LON_MIN, LON_MAX = -3.72, -3.35
ANCHO, ALTO = 900, 560
COLORES = {"FA": "#6b1e2e", "FB": "#1f5f8b", "FC": "#2e7d4f"}
DEPOSITO = (40.5970, -3.4970)
ZBE = (40.405, 40.428, -3.716, -3.690)  # recuadro aproximado del distrito Centro


def xy(lat: float, lon: float) -> tuple[float, float]:
    x = (lon - LON_MIN) / (LON_MAX - LON_MIN) * ANCHO
    y = (LAT_MAX - lat) / (LAT_MAX - LAT_MIN) * ALTO
    return round(x, 1), round(y, 1)


def svg(resultado: dict | None, titulo: str = "Mapa de rutas") -> str:
    partes = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ANCHO} {ALTO + 40}" role="img" aria-label="{escape(titulo)}">',
        f"<title>{escape(titulo)}</title>",
        f'<rect width="{ANCHO}" height="{ALTO}" fill="#ffffff"/>',
    ]
    la1, la2, lo1, lo2 = ZBE
    x1, y1 = xy(la2, lo1)
    x2, y2 = xy(la1, lo2)
    partes.append(f'<rect x="{x1}" y="{y1}" width="{x2 - x1}" height="{y2 - y1}" fill="#f3e8ea" stroke="#6b1e2e" stroke-dasharray="4 3"/>')
    partes.append(f'<text x="{x1 + 2}" y="{y1 - 4}" font-size="11" fill="#6b1e2e">ZBE Distrito Centro</text>')
    dx, dy = xy(*DEPOSITO)
    if resultado:
        for v in resultado.get("vehiculos", []):
            color = COLORES.get(v["codigo"], "#6e6e73")
            for vu in v["vueltas"]:
                pts = [(dx, dy)] + [xy(p["lat"], p["lon"]) for p in vu["paradas"]] + [(dx, dy)]
                dash = ' stroke-dasharray="7 5"' if vu["vuelta"] > 1 else ""
                partes.append(
                    f'<polyline points="{" ".join(f"{a},{b}" for a, b in pts)}" fill="none" stroke="{color}" stroke-width="2.2" stroke-opacity=".85"{dash}/>'
                )
                for p in vu["paradas"]:
                    cx, cy = xy(p["lat"], p["lon"])
                    partes.append(
                        f'<circle cx="{cx}" cy="{cy}" r="6" fill="{color}" stroke="#fff" stroke-width="1.5"><title>{escape(p["cliente"])} · {escape(p["nombre"])} · {escape(p["llegada"])}</title></circle>'
                    )
        for a in resultado.get("aplazados", []):
            cx, cy = xy(a["lat"], a["lon"])
            partes.append(
                f'<circle cx="{cx}" cy="{cy}" r="6" fill="#fff" stroke="#6e6e73" stroke-width="2" stroke-dasharray="3 2"><title>{escape(a["cliente"])} · aplazado</title></circle>'
            )
    partes.append(f'<rect x="{dx - 7}" y="{dy - 7}" width="14" height="14" fill="#1d1d1f"/>')
    partes.append(f'<text x="{dx + 10}" y="{dy + 4}" font-size="13" font-weight="700" fill="#1d1d1f">Algete</text>')
    # Leyenda
    y = ALTO + 24
    x = 10
    for cod, color in COLORES.items():
        partes.append(f'<line x1="{x}" y1="{y - 4}" x2="{x + 24}" y2="{y - 4}" stroke="{color}" stroke-width="3"/>')
        partes.append(f'<text x="{x + 30}" y="{y}" font-size="12">{cod}</text>')
        x += 80
    partes.append(f'<line x1="{x}" y1="{y - 4}" x2="{x + 24}" y2="{y - 4}" stroke="#6e6e73" stroke-width="3" stroke-dasharray="7 5"/>')
    partes.append(f'<text x="{x + 30}" y="{y}" font-size="12">2.ª vuelta</text>')
    x += 110
    partes.append(f'<circle cx="{x + 6}" cy="{y - 4}" r="6" fill="#fff" stroke="#6e6e73" stroke-width="2" stroke-dasharray="3 2"/>')
    partes.append(f'<text x="{x + 18}" y="{y}" font-size="12">Aplazado</text>')
    x += 100
    partes.append(f'<rect x="{x}" y="{y - 11}" width="12" height="12" fill="#1d1d1f"/>')
    partes.append(f'<text x="{x + 18}" y="{y}" font-size="12">Almacén</text>')
    partes.append("</svg>")
    return "".join(partes)
