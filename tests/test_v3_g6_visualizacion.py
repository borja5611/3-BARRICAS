"""G6 · Visualización (9): páginas 200, GeoJSON válido y atribuciones presentes."""

from __future__ import annotations

import json
from datetime import date

from tresbarricas.routing_v3 import planes

DIA = date(2026, 12, 1)


def _plan(mundo):
    p = planes.calcular(mundo, DIA, "NORTE", "almacen", segundos=1.0)
    mundo.commit()
    return p


def _geojson_valido(gj: dict) -> None:
    assert gj["type"] == "FeatureCollection"
    for f in gj["features"]:
        assert f["type"] == "Feature" and "properties" in f
        g = f["geometry"]
        assert g["type"] in {"LineString", "Point", "Polygon"}
        if g["type"] == "LineString":
            assert len(g["coordinates"]) >= 2
            for lon, lat in g["coordinates"]:
                assert -180 <= lon <= 180 and -90 <= lat <= 90
        elif g["type"] == "Point":
            lon, lat = g["coordinates"]
            assert 40 < lat < 41 and -4 < lon < -3


def test_mapa_200_con_plan_y_atribuciones(mundo_login, mundo):
    plan = _plan(mundo)
    for usuario in ("gerencia", "almacen"):
        r = mundo_login(usuario).get(f"/rutas/mapa?fecha={DIA.isoformat()}&ruta=NORTE")
        assert r.status_code == 200
        assert "© colaboradores de OpenStreetMap" in r.text
        assert "Ayuntamiento de Madrid" in r.text
        assert "/static/vendor/leaflet/leaflet.js" in r.text and "cdn" not in r.text.lower()
        assert "Mapa sin conexión" in r.text and "Recalcular con salida a las…" in r.text
        assert "Comparar con el conductor" in r.text
    datos = json.loads(r.text.split('id="datos-plan">')[1].split("</script>")[0])
    assert datos["plan_id"] == plan.id and datos["plan"]["paradas"]
    assert mundo_login("comercial").get("/rutas/mapa").status_code == 403


def test_simulacion_de_salida_no_guarda(mundo_login, mundo):
    plan = _plan(mundo)
    c = mundo_login("gerencia")
    r = c.get(f"/rutas/mapa?fecha={DIA.isoformat()}&ruta=NORTE&salida=09:00")
    assert r.status_code == 200 and "Simulación sin guardar" in r.text
    datos = json.loads(r.text.split('id="datos-plan">')[1].split("</script>")[0])
    assert datos["plan"]["salida"] == "09:00"
    mundo.refresh(plan)
    assert plan.salida == "07:40"


def test_geojson_del_plan_zbe_base_y_trafico(mundo_login, mundo):
    plan = _plan(mundo)
    c = mundo_login("almacen")
    gj = c.get(f"/api/rutas/plan/{plan.id}.geojson").json()
    _geojson_valido(gj)
    tipos = {f["properties"]["tipo"] for f in gj["features"]}
    assert tipos == {"tramo", "parada", "almacen"}
    tramos = [f for f in gj["features"] if f["properties"]["tipo"] == "tramo"]
    assert all(0 < x <= 1 for f in tramos for x in f["properties"]["factores"])
    z = c.get("/api/rutas/zbe.geojson").json()
    assert z["features"] and z["features"][0]["geometry"]["type"] == "Polygon"
    base = c.get("/api/rutas/base.geojson").json()
    _geojson_valido(base)
    t8 = c.get("/api/rutas/trafico.geojson?franja=32&bbox=-3.75,40.38,-3.6,40.48").json()
    _geojson_valido(t8)
    assert t8["features"] and "Ayuntamiento de Madrid" in t8["attribution"]
    assert c.get("/api/rutas/prospectos.geojson").json()["type"] == "FeatureCollection"


def test_pantalla_nave_con_orden_de_carga_y_qr(mundo_login, mundo):
    plan = _plan(mundo)
    c = mundo_login("almacen")
    r = c.get(f"/rutas/pantalla?fecha={DIA.isoformat()}&ruta=NORTE")
    assert r.status_code == 200
    assert "Orden de carga" in r.text and "FONDO DE LA FURGONETA" in r.text and "PUERTA" in r.text
    assert 'http-equiv="refresh" content="60"' in r.text
    # v4 (7.1): el QR va por plan y nunca apunta a localhost
    assert f"/rutas/qr/{plan.id}/0.png" in r.text and "© colaboradores de OpenStreetMap" in r.text
    png = c.get(f"/rutas/qr/{plan.id}/0.png")
    assert png.status_code == 200 and png.headers["content-type"] == "image/png" and png.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_sin_plan_ni_pedidos(mundo_login):
    r = mundo_login("gerencia").get("/rutas/mapa?fecha=2026-12-12&ruta=NORTE")
    assert r.status_code == 200 and "No hay pedidos confirmados" in r.text
