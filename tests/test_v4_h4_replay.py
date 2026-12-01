"""H4 · Replay de ruta tipo Strava (v4, sección 6)."""

from __future__ import annotations

import json
from datetime import date

from tresbarricas.routing_v3 import planes, replay

DIA = date(2026, 12, 1)


def _plan(mundo):
    p = planes.calcular(mundo, DIA, "NORTE", "almacen", segundos=1.0)
    mundo.commit()
    return p


def test_contrato_json(mundo_login, mundo):
    plan = _plan(mundo)
    d = mundo_login("almacen").get(f"/api/rutas/replay?plan={plan.id}").json()
    assert d["version"] == 1
    assert set(d["plan"]) == {"id", "fecha", "ruta", "vehiculo", "salida", "fin_estimado", "fin_en"}
    assert set(d["resumen"]) == {"km", "min_conduccion", "min_servicio", "min_aparcar", "min_espera", "cajas", "paradas"}
    assert {"t", "lat", "lon", "v_kmh", "d_m"} == set(d["trazado"][0])
    claves = {"n", "id", "cliente", "direccion", "municipio", "lat", "lon", "t_llegada", "t_fin", "cajas", "ventana", "espera_s", "zbe"}
    assert all(claves <= set(p) for p in d["paradas"])
    assert all(len(p["ventana"]) == 2 and ":" in p["ventana"][0] for p in d["paradas"])
    assert set(d["calidad"]) == {"geometria", "trafico", "perfil"}
    assert d["plan"]["id"] == plan.id and d["plan"]["ruta"] == "NORTE"
    # por fecha y ruta
    d2 = mundo_login("gerencia").get(f"/api/rutas/replay?fecha={DIA.isoformat()}&ruta=NORTE").json()
    assert d2["plan"]["id"] == plan.id
    assert mundo_login("comercial").get(f"/api/rutas/replay?plan={plan.id}").status_code == 403
    r = mundo_login("almacen").get("/api/rutas/replay?fecha=2026-12-25&ruta=NORTE")
    assert r.status_code == 404 and r.json()["error"] == "sin_plan"


def test_monotonia_paradas_y_vuelta_al_almacen(mundo):
    plan = _plan(mundo)
    d = replay.construir(mundo, plan)
    t = [p["t"] for p in d["trazado"]]
    dm = [p["d_m"] for p in d["trazado"]]
    assert all(a <= b for a, b in zip(t, t[1:])) and all(a <= b for a, b in zip(dm, dm[1:]))
    assert t[0] == 0 and dm[0] == 0
    for p in d["paradas"]:
        # dos puntos en la posición de la parada: llegada y fin de servicio
        en = [x for x in d["trazado"] if abs(x["lat"] - p["lat"]) < 1e-5 and abs(x["lon"] - p["lon"]) < 1e-5]
        assert any(abs(x["t"] - p["t_llegada"]) < 1 for x in en), p["n"]
        assert any(abs(x["t"] - p["t_fin"]) < 1 for x in en), p["n"]
        assert p["t_llegada"] <= p["t_fin"]
    assert d["plan"]["fin_en"] == "almacen"
    ultimo = d["trazado"][-1]
    out = planes.leer_out(plan)
    assert abs(ultimo["lat"] - out.algete[0]) < 1e-4 and abs(ultimo["lon"] - out.algete[1]) < 1e-4
    assert d["calidad"]["geometria"] == "calles"


def test_plan_sin_geometria_es_aproximada(mundo):
    plan = _plan(mundo)
    gj = dict(plan.geometria_json)
    gj["features"] = [dict(f, geometry={"type": "LineString", "coordinates": []}) for f in gj["features"]]
    plan.geometria_json = gj
    mundo.commit()
    d = replay.construir(mundo, plan)
    assert d["calidad"]["geometria"] == "aproximada"
    t = [p["t"] for p in d["trazado"]]
    assert all(a <= b for a, b in zip(t, t[1:]))
    assert len(d["trazado"]) >= 2 * len(d["paradas"])


def test_douglas_peucker_respeta_paradas():
    pts = [{"t": float(i), "lat": 40.5 + i * 1e-6, "lon": -3.6 + (i % 2) * 1e-7, "v_kmh": 30.0, "d_m": float(i)} for i in range(8000)]
    simple = replay._douglas_peucker(pts, {0, 4000, 7999}, 3.0)
    assert len(simple) < 100
    assert pts[4000] in simple and simple[0] is pts[0] and simple[-1] is pts[-1]


def test_paginas_del_replay(mundo_login, mundo):
    plan = _plan(mundo)
    c = mundo_login("almacen")
    r = c.get(f"/rutas/mapa?fecha={DIA.isoformat()}&ruta=NORTE")
    assert r.status_code == 200
    assert "Simulación" in r.text and "Mapa y capas" in r.text and "/static/replay.js" in r.text
    cfg = json.loads(r.text.split('data-config="')[1].split('"')[0].replace("&#34;", '"').replace("&#39;", "'").replace("&amp;", "&"))
    assert cfg["url"] == f"/api/rutas/replay?plan={plan.id}" and cfg["modo"] == "panel" and cfg["puede_generar"] is True
    assert "Seguir furgoneta" in r.text and "Grosor por velocidad" in r.text and "&lt;15" in r.text
    r = c.get(f"/rutas/replay?plan={plan.id}")
    assert r.status_code == 200 and "rpl-completo" in r.text
    r = c.get(f"/rutas/pantalla?fecha={DIA.isoformat()}&ruta=NORTE&replay=1")
    assert r.status_code == 200 and "rpl-pantalla" in r.text
    assert mundo_login("comercial").get(f"/rutas/replay?plan={plan.id}").status_code == 403


def test_sin_plan_ofrece_generar(mundo_login):
    r = mundo_login("almacen").get("/rutas/mapa?fecha=2026-12-25&ruta=NORTE")
    cfg = json.loads(r.text.split('data-config="')[1].split('"')[0].replace("&#34;", '"').replace("&amp;", "&"))
    assert cfg["url"] is None and cfg["puede_generar"] is True


def test_js_sin_geolocalizacion_y_vista_antes_de_capas():
    from tresbarricas.web.templating import STATIC_DIR

    js = (STATIC_DIR / "replay.js").read_text(encoding="utf-8")
    assert "geolocation" not in js
    assert js.index("m.setView(") < js.index(".addTo(m)")
    for vel in ("1, 10, 30, 60, 120, 300, 600",):
        assert vel in js
    for color in ("#d64545", "#e8903a", "#e6c229", "#3aa76d"):
        assert color in js
