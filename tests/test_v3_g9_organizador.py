"""G9 · Organizador del día (15) y comparación con el orden del conductor (8.3)."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select

from tresbarricas.models import OrdenHabitual, PlanReparto, PlanV3
from tresbarricas.routing_v3 import comparar, organizer

MANANA = date(2026, 12, 1)


def test_lista_llamar_no_vacia_y_planes_de_manana(mundo):
    assert organizer.dia_objetivo() == MANANA
    r = organizer.organizar(mundo, MANANA, "almacen", segundos=1.0)
    mundo.commit()
    assert r.llamar, "la demo debe tener clientes a los que llamar"
    a = r.llamar[0]
    assert a.probabilidad >= 0.7 and a.telefono.startswith("+34") and a.habitual
    pedidos_manana = {p for p in mundo.scalars(select(PlanV3.id))}
    assert set(r.planes) == {"NORTE", "MADRID"} and set(r.planes.values()) <= pedidos_manana
    assert all(mundo.get(PlanV3, i).estado == "borrador" for i in r.planes.values())
    # Volver a organizar no duplica planes
    r2 = organizer.organizar(mundo, MANANA, "almacen", segundos=1.0)
    assert r2.planes == r.planes


def test_pantalla_organizar_y_aprobar(mundo_login, mundo):
    c = mundo_login("almacen")
    r = c.get(f"/rutas/manana?fecha={MANANA.isoformat()}")
    assert r.status_code == 200 and "Llamar antes de las 18:00" in r.text and "Organizar mañana" in r.text
    r = c.post("/rutas/manana/organizar", data={"fecha": MANANA.isoformat()}, follow_redirects=True)
    assert "Día organizado" in r.text and "Aprobar plan" in r.text and "Orden de carga" in r.text
    plan = mundo.scalar(select(PlanV3).where(PlanV3.fecha == MANANA, PlanV3.ruta_codigo == "NORTE"))
    r = c.post(f"/rutas/plan_v3/{plan.id}/aprobar", follow_redirects=True)
    assert "aprobado" in r.text and "avisos de franja" in r.text
    mundo.expire_all()
    assert mundo.get(PlanV3, plan.id).estado == "aprobado"
    assert mundo.scalar(select(PlanReparto).where(PlanReparto.fecha == MANANA)).estado == "aprobado"
    # La gerencia lo ve, pero no organiza ni aprueba
    g = mundo_login("gerencia")
    assert g.get(f"/rutas/manana?fecha={MANANA.isoformat()}").status_code == 200
    assert g.post("/rutas/manana/organizar", data={"fecha": MANANA.isoformat()}).status_code == 403


def test_comparacion_muestra_diferencias_en_un_dia_de_la_historia(mundo):
    oh = mundo.scalar(select(OrdenHabitual).order_by(OrdenHabitual.fecha.desc(), OrdenHabitual.id))
    comp = comparar.comparar(mundo, oh.fecha, oh.ruta_codigo, oh.secuencia_json, segundos=1.0, geometria=False)
    assert comp is not None
    assert [p.cliente for p in comp.conductor.paradas] == oh.secuencia_json  # se respeta el orden de memoria
    nombres = [f["indicador"] for f in comp.filas]
    assert nombres == ["Kilómetros", "Minutos de jornada", "Litros de gasóleo", "Ventanas incumplidas", "Coste estimado (€)", "Hora de fin"]
    assert any(f["diferencia"] != 0 for f in comp.filas)
    assert comp.conductor.kpis.coste_eur >= comp.motor.kpis.coste_eur - 0.01  # el motor nunca es peor en su objetivo


def test_pantalla_comparar_guarda_orden_del_conductor(mundo_login, mundo):
    oh = mundo.scalar(select(OrdenHabitual).where(OrdenHabitual.ruta_codigo == "NORTE").order_by(OrdenHabitual.fecha.desc()))
    c = mundo_login("conductor1")
    r = c.get(f"/rutas/comparar?fecha={oh.fecha.isoformat()}&ruta=NORTE")
    assert r.status_code == 200 and "Guardar mi orden y comparar" in r.text
    orden = list(reversed(oh.secuencia_json))
    r = c.post("/rutas/comparar", data={"fecha": oh.fecha.isoformat(), "ruta": "NORTE", "secuencia": ",".join(orden)}, follow_redirects=True)
    assert r.status_code == 200 and "Kilómetros" in r.text and "De memoria" in r.text
    nuevo = mundo.scalar(select(OrdenHabitual).order_by(OrdenHabitual.id.desc()))
    assert nuevo.secuencia_json == orden and nuevo.registrado_por == "conductor1"
    # El conductor solo ordena la ruta de su furgoneta
    assert c.get(f"/rutas/comparar?fecha={oh.fecha.isoformat()}&ruta=MADRID").status_code == 403


def test_capa_comparar_en_el_mapa(mundo_login, mundo):
    oh = mundo.scalar(select(OrdenHabitual).where(OrdenHabitual.ruta_codigo == "NORTE").order_by(OrdenHabitual.fecha.desc()))
    p = mundo.scalar(select(PlanV3).where(PlanV3.fecha == oh.fecha, PlanV3.ruta_codigo == "NORTE"))
    gj = mundo_login("gerencia").get(f"/api/rutas/plan/{p.id}/habitual.geojson").json()
    assert gj["type"] == "FeatureCollection" and any(f["geometry"]["type"] == "LineString" for f in gj["features"])
