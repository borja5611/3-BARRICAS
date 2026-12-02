"""H7 · Seguimiento GPS y rutas en vivo (v4, sección 9)."""

from __future__ import annotations

import json
from datetime import date

from sqlalchemy import select

from tresbarricas.models import Parametro, ParadaV3, PosicionGps, Usuario
from tresbarricas.routing_v3 import enlaces, planes, vivo

DIA = date(2026, 12, 1)


def _aprobado(mundo):
    p = planes.calcular(mundo, DIA, "NORTE", "almacen", segundos=1.0)
    planes.aprobar(mundo, p, "almacen")
    mundo.commit()
    return p, enlaces.token_vigente(mundo, p)


def _pos(lat, lon, hora, prec=10.0, vel=30.0):
    return {"ts": f"{DIA.isoformat()}T{hora}", "lat": lat, "lon": lon, "precision": prec, "velocidad": vel}


def test_envio_por_lotes_y_descarte_por_precision(mundo_client, mundo):
    plan, tok = _aprobado(mundo)
    out = planes.leer_out(plan)
    a = out.algete
    lote = [_pos(a[0], a[1], "07:41:00"), _pos(a[0] - 0.001, a[1], "07:41:15"), _pos(a[0] - 0.002, a[1], "07:41:30", prec=250),
            {"lat": "x"}, _pos(a[0] - 0.003, a[1], "17:00:00")]
    r = mundo_client.post(f"/c/{tok}/gps", json={"posiciones": lote})
    assert r.status_code == 200 and r.json() == {"aceptadas": 2, "descartadas": 3}
    mundo.expire_all()
    pos = mundo.scalars(select(PosicionGps).where(PosicionGps.plan_id == plan.id)).all()
    assert len(pos) == 2 and all(p.precision_m <= 100 for p in pos)
    assert not hasattr(PosicionGps, "usuario") and not hasattr(PosicionGps, "conductor")


def test_parametro_desactivado_bloquea_el_envio(mundo_client, mundo):
    plan, tok = _aprobado(mundo)
    mundo.get(Parametro, "gps_habilitado").valor = "0"
    mundo.commit()
    a = planes.leer_out(plan).algete
    r = mundo_client.post(f"/c/{tok}/gps", json={"posiciones": [_pos(a[0], a[1], "08:00:00")]})
    assert r.status_code == 403 and r.json()["parar"] is True
    assert mundo.scalar(select(PosicionGps)) is None


def test_eta_recalculada_con_posicion_simulada(mundo):
    plan, _ = _aprobado(mundo)
    base = vivo.estado_ruta(mundo, plan)
    assert base["fuente_eta"] == "plan" and base["retraso_min"] == 0
    a = planes.leer_out(plan).algete
    # La furgoneta sigue en la nave mucho después de la hora prevista de la primera parada: retraso
    primera = sorted(plan.paradas, key=lambda p: p.orden)[0]
    vivo.registrar_posiciones(mundo, plan, [_pos(a[0], a[1], "09:30:00")])
    mundo.commit()
    from datetime import datetime

    e = vivo.estado_ruta(mundo, plan, ahora=datetime(2026, 12, 1, 9, 30, 30))
    assert e["fuente_eta"] == "gps" and e["posicion"]["hace_s"] == 30
    assert e["siguiente"]["n"] == primera.orden and e["siguiente"]["retraso_min"] > 20
    assert any(x["tipo"] == "retraso" for x in e["avisos"])
    e2 = vivo.estado_ruta(mundo, plan, ahora=datetime(2026, 12, 1, 9, 45, 0))
    assert any(x["tipo"] == "sin_posicion" for x in e2["avisos"])


def test_sin_gps_usa_las_marcas_de_entrega(mundo_client, mundo):
    plan, tok = _aprobado(mundo)
    p1 = sorted(plan.paradas, key=lambda p: p.orden)[0]
    mundo_client.post(f"/c/{tok}/parada/{p1.id}/estado", json={"estado": "entregada", "ts_cliente": "2026-12-01T08:10:00"})
    mundo.expire_all()
    e = vivo.estado_ruta(mundo, mundo.get(type(plan), plan.id))
    assert e["fuente_eta"] == "entregas" and e["paradas_hechas"] == 1 and e["posicion"] is None


def test_ningun_endpoint_ni_pantalla_con_datos_por_conductor(mundo_login, mundo):
    plan, tok = _aprobado(mundo)
    a = planes.leer_out(plan).algete
    vivo.registrar_posiciones(mundo, plan, [_pos(a[0], a[1], "08:00:00"), _pos(a[0] - 0.01, a[1], "08:05:00")])
    mundo.commit()
    conductores = [u for u in mundo.scalars(select(Usuario).where(Usuario.rol == "conductor"))]
    c = mundo_login("gerencia")
    textos = [c.get(f"/api/rutas/vivo?fecha={DIA.isoformat()}").text, c.get(f"/rutas/vivo?fecha={DIA.isoformat()}").text,
              c.get(f"/api/rutas/replay?plan={plan.id}&fuente=real").text]
    for t in textos:
        for u in conductores:
            assert u.usuario not in t and u.nombre not in t
        assert "ranking" not in t.lower() and "puntuación" not in t.lower()
    d = json.loads(textos[0])
    assert set(d["rutas"][0]) >= {"ruta", "vehiculo", "posicion", "siguiente", "avisos"} and "conductor" not in d["rutas"][0]
    r = json.loads(textos[2])
    assert r["fuente"] == "real" and len(r["trazado"]) == 2 and r["calidad"]["geometria"] == "gps"
    assert mundo_login("comercial").get("/rutas/vivo").status_code == 403
    assert mundo_login("admin").get(f"/rutas/vivo?fecha={DIA.isoformat()}").status_code == 200


def test_aviso_de_retraso_simulado(mundo_login, mundo):
    plan, _ = _aprobado(mundo)
    pv = sorted(plan.paradas, key=lambda p: p.orden)[0]
    r = mundo_login("almacen").post("/rutas/vivo/aviso", data={"plan": plan.id, "parada": pv.id}, follow_redirects=True)
    assert "Aviso simulado creado" in r.text


def test_pagina_del_conductor_con_aviso_previo_y_https(mundo_client, mundo):
    from tresbarricas.web.templating import STATIC_DIR

    plan, tok = _aprobado(mundo)
    r = mundo_client.get(f"/c/{tok}")
    assert "/static/gps_conductor.js" in r.text and '"corte": "16:30"' in r.text
    js = (STATIC_DIR / "gps_conductor.js").read_text(encoding="utf-8")
    for t in ("Entendido, activar", "3Barricas, S.A.", "30 días", "art. 90 de la LOPDGDD", "64.4.d", "https", "wakeLock", "Dejar de compartir"):
        assert t in js
    assert mundo.get(ParadaV3, sorted(plan.paradas, key=lambda p: p.orden)[0].id) is not None
