"""G7 · Navegación en el coche (10): enlaces exactos, tramos ≤ 3 intermedias, GPX/KML, QR y modo conducción."""

from __future__ import annotations

import base64
import io
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

from PIL import Image, ImageDraw
from sqlalchemy import func, select

from tresbarricas.models import Parada, ParadaV3, PlanReparto, TramoReal
from tresbarricas.routing_v3 import navegacion, planes

DIA = date(2026, 12, 1)


def test_enlaces_con_formato_exacto():
    assert navegacion.google_maps(40.4168, -3.7038) == "https://www.google.com/maps/dir/?api=1&destination=40.416800,-3.703800&travelmode=driving&dir_action=navigate"
    assert navegacion.waze(40.4168, -3.7038) == "https://waze.com/ul?ll=40.416800,-3.703800&navigate=yes"
    assert navegacion.apple_maps(40.4168, -3.7038) == "https://maps.apple.com/?daddr=40.416800,-3.703800&dirflg=d"


def test_tramos_con_como_maximo_3_intermedias_encadenados():
    puntos = [(40.0 + i / 100, -3.0 - i / 100) for i in range(12)]
    enlaces = navegacion.tramos_google(puntos)
    assert len(enlaces) == 3
    anterior_destino = None
    visitados = []
    for url in enlaces:
        assert url.startswith("https://www.google.com/maps/dir/?api=1&origin=")
        origen = re.search(r"origin=([^&]+)", url).group(1)
        destino = re.search(r"destination=([^&]+)", url).group(1)
        m = re.search(r"waypoints=([^&]+)", url)
        intermedias = m.group(1).split("|") if m else []
        assert len(intermedias) <= 3
        if anterior_destino:
            assert origen == anterior_destino  # empieza en el destino del anterior
        anterior_destino = destino
        visitados += [origen, *intermedias]
    visitados.append(anterior_destino)
    assert visitados == [f"{la:.6f},{lo:.6f}" for la, lo in puntos]


def _plan_aprobado(mundo):
    plan = planes.calcular(mundo, DIA, "NORTE", "almacen", segundos=1.0)
    planes.aprobar(mundo, plan, "almacen")
    mundo.commit()
    return plan


def test_gpx_y_kml_validos(mundo_login, mundo):
    plan = _plan_aprobado(mundo)
    out = planes.leer_out(plan)
    raiz = ET.fromstring(navegacion.gpx(out))
    ns = {"g": "http://www.topografix.com/GPX/1/1"}
    assert len(raiz.findall("g:wpt", ns)) == len(out.paradas) + 1
    assert len(raiz.findall("g:trk/g:trkseg/g:trkpt", ns)) > 10
    ET.fromstring(navegacion.kml(out))
    c = mundo_login("conductor1")
    r = c.get(f"/rutas/plan/{plan.id}.gpx")
    assert r.status_code == 200 and "gpx" in r.headers["content-type"]
    ET.fromstring(r.text)
    assert mundo_login("conductor2").get(f"/rutas/plan/{plan.id}.gpx").status_code == 403  # no es su furgoneta
    assert mundo_login("almacen").get(f"/rutas/plan/{plan.id}.kml").status_code == 200


def test_qr_png(mundo_login, mundo):
    # v4 (7.1): el QR se genera por plan; /rutas/qr.png?plan= redirige al elegido
    from datetime import date

    from tresbarricas.routing_v3 import planes

    plan = planes.calcular(mundo, date(2026, 12, 1), "NORTE", "almacen", segundos=1.0)
    mundo.commit()
    r = mundo_login("almacen").get(f"/rutas/qr.png?plan={plan.id}")
    img = Image.open(io.BytesIO(r.content))
    assert img.format == "PNG" and img.size[0] == img.size[1]


def _firma() -> str:
    img = Image.new("RGBA", (300, 120), (255, 255, 255, 0))
    ImageDraw.Draw(img).line([(10, 100), (290, 20)], fill="black", width=4)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def test_hoja_con_navegacion_modo_conduccion_y_tramo_real(mundo_login, mundo):
    plan = _plan_aprobado(mundo)
    c = mundo_login("conductor1")
    r = c.get("/conductor")
    assert r.status_code == 200
    assert "https://www.google.com/maps/dir/?api=1&amp;destination=" in r.text or "https://www.google.com/maps/dir/?api=1&destination=" in r.text
    assert "waze.com/ul?ll=" in r.text and "maps.apple.com/?daddr=" in r.text
    assert "Ir a la siguiente parada" in r.text and "Ruta completa en Google Maps" in r.text
    assert f"/rutas/plan/{plan.id}.gpx" in r.text
    v2 = mundo.get(PlanReparto, plan.kpis_json["plan_reparto_id"])
    par = sorted(v2.paradas, key=lambda p: p.orden)[0]
    r = c.post(f"/conductor/parada/{par.id}/camino", follow_redirects=True)
    assert "Estoy parado" in r.text and "Navegar" in r.text
    assert f'href="/conductor/parada/{par.id}"' not in r.text  # «Entregar» exige «Estoy parado»
    assert "conduccion-nombre" in r.text
    mundo.expire_all()
    p3 = mundo.get(type(plan), plan.id)
    salida = datetime.fromisoformat(p3.kpis_json["salida_real_algete"])
    # El viaje dura: se simula que salió de Algete una hora antes de entregar
    p3.kpis_json = {**p3.kpis_json, "salida_real_algete": (salida - timedelta(hours=1)).isoformat(timespec="seconds")}
    mundo.commit()
    form = {"receptor": "Ana", "firma": _firma(), "incidencia": "ninguna"}
    r = c.post(f"/conductor/parada/{par.id}/entregar", data=form, headers={"Accept": "application/json"})
    assert r.status_code == 200, r.text
    mundo.expire_all()
    pv3 = mundo.scalar(select(ParadaV3).where(ParadaV3.plan_id == plan.id, ParadaV3.orden == 1))
    assert pv3.llegada_real is not None and pv3.salida_real is not None and pv3.estado == "entregada"
    t = mundo.scalar(select(TramoReal).where(TramoReal.fecha == DIA).order_by(TramoReal.id.desc()))
    assert t.desde == "ALG" and t.hasta == pv3.cliente_codigo and t.minutos_previstos > 0 and t.km_previstos > 0
    # «Voy de camino» a la segunda marca la salida real de la primera
    par2 = sorted(v2.paradas, key=lambda p: p.orden)[1]
    c.post(f"/conductor/parada/{par2.id}/camino")
    mundo.expire_all()
    assert mundo.scalar(select(ParadaV3).where(ParadaV3.plan_id == plan.id, ParadaV3.orden == 1)).salida_real is not None
