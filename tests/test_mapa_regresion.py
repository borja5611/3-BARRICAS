"""H0 · Regresión del mapa de rutas (v4, sección 2.4).

Causa raíz (docs/DIAGNOSTICO_v4.md): `rutas_mapa.js` añadía la capa vectorial de la ZBE antes de que el mapa
tuviera vista. Leaflet aplaza esas capas al evento «load» y, al añadir los polígonos, su renderizador SVG
no tiene límites todavía (TypeError en `_clipPoints`): el script se cortaba y no se dibujaba ni la ruta, ni
las paradas, ni la furgoneta. El plan va incrustado en la página, por eso no se pedía el GeoJSON.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import date
from pathlib import Path

import pytest

from tresbarricas.routing_v3 import planes
from tresbarricas.web.templating import STATIC_DIR

DIA = date(2026, 12, 1)
JS = STATIC_DIR / "rutas_mapa.js"


def _codigo_sin_comentarios(texto: str) -> str:
    texto = re.sub(r"/\*.*?\*/", "", texto, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$", "", texto)


def test_vista_fijada_antes_de_la_primera_capa():
    """Falla con el código de la v3: la primera capa se añadía sin vista."""
    js = _codigo_sin_comentarios(JS.read_text(encoding="utf-8"))
    vista = min(i for i in (js.find("map.setView("), js.find("map.fitBounds(")) if i >= 0)
    primera_capa = js.find(".addTo(map)")
    assert vista >= 0 and primera_capa >= 0
    assert vista < primera_capa, "rutas_mapa.js añade capas antes de fijar la vista del mapa"


def _plan(mundo):
    p = planes.calcular(mundo, DIA, "NORTE", "almacen", segundos=1.0)
    mundo.commit()
    return p


def test_plan_del_dia_con_geometria_y_coordenadas_lon_lat(mundo_login, mundo):
    plan = _plan(mundo)
    c = mundo_login("almacen")
    gj = c.get(f"/api/rutas/plan/{plan.id}.geojson").json()
    lineas = [f for f in gj["features"] if f["geometry"]["type"] == "LineString"]
    assert lineas and all(len(f["geometry"]["coordinates"]) >= 2 for f in lineas)
    for f in lineas:
        for lon, lat in f["geometry"]["coordinates"]:
            assert 40 < lat < 41 and -4.2 < lon < -3, "coordenadas invertidas o fuera de Madrid"
    r = c.get(f"/rutas/mapa?fecha={DIA.isoformat()}&ruta=NORTE")
    datos = json.loads(r.text.split('id="datos-plan">')[1].split("</script>")[0])
    assert datos["plan_id"] == plan.id
    assert datos["plan"]["tramos"] and all(len(t["coords"]) >= 2 for t in datos["plan"]["tramos"])


def _navegador() -> str | None:
    for c in (
        os.environ.get("BARRICAS_NAVEGADOR_TEST", ""),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        shutil.which("chromium") or "",
        shutil.which("google-chrome") or "",
    ):
        if c and Path(c).exists():
            return c
    return None


@pytest.mark.skipif(_navegador() is None, reason="Sin Edge ni Chrome para la prueba en navegador real")
def test_mapa_en_navegador_real_dibuja_ruta_sin_errores(mundo_login, mundo):
    """Abre la página en un navegador sin interfaz con el Leaflet real (sin teselas: mapa sintético)."""
    _plan(mundo)
    html = mundo_login("almacen").get(f"/rutas/mapa?fecha={DIA.isoformat()}&ruta=NORTE").text
    static = STATIC_DIR.resolve().as_uri()
    html = html.replace('href="/static/', f'href="{static}/').replace('src="/static/', f'src="{static}/')
    html = html.replace("<head>", "<head><script>window.__err=[];window.onerror=function(m){window.__err.push(String(m))};</script>", 1)
    html = html.replace(
        "</body>",
        '<script>setTimeout(function(){var d=document.createElement("pre");d.id="DIAG";'
        'd.textContent="PATHS="+document.querySelectorAll(".leaflet-overlay-pane path").length+'
        '"|MARCAS="+document.querySelectorAll(".rm-marca").length+"|ERR="+JSON.stringify(window.__err);'
        "document.body.appendChild(d)},1500)</script></body>",
    )
    with tempfile.TemporaryDirectory() as tmp:
        pagina = Path(tmp) / "mapa.html"
        pagina.write_text(html, encoding="utf-8")
        r = subprocess.run(
            [_navegador(), "--headless=new", "--disable-gpu", "--no-first-run", "--disable-background-networking",
             "--allow-file-access-from-files", f"--user-data-dir={Path(tmp) / 'perfil'}", "--virtual-time-budget=4000",
             "--window-size=1200,800", "--dump-dom", pagina.as_uri()],
            capture_output=True, text=True, timeout=120, encoding="utf-8", errors="replace",
        )
    m = re.search(r'id="DIAG">([^<]*)', r.stdout)
    assert m, "el navegador no devolvió el diagnóstico"
    partes = dict(p.split("=", 1) for p in m.group(1).split("|"))
    assert json.loads(partes["ERR"]) == [], partes["ERR"]
    assert int(partes["PATHS"]) > 2 and int(partes["MARCAS"]) > 0
