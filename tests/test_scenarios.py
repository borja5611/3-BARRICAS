"""F9 · Escenarios (10.6), plan del día y aprobación (10.7), mapa SVG (10.8)."""

from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from tresbarricas.logistics import mapa, plan_dia, scenarios
from tresbarricas.models import Cliente, Notificacion, Pedido
from tresbarricas.orders import pipeline


def test_generar_pedidos_misma_semilla(session):
    a = scenarios.generar_pedidos(session, date(2026, 11, 30), 1.0)
    b = scenarios.generar_pedidos(session, date(2026, 11, 30), 1.0)
    c = scenarios.generar_pedidos(session, date(2026, 11, 30), 1.2)
    assert [(p.cliente, p.cajas) for p in a] == [(p.cliente, p.cajas) for p in b]
    assert [p.cliente for p in a] == [p.cliente for p in c]
    assert sum(p.cajas for p in c) > sum(p.cajas for p in a)


def test_cinco_escenarios(session):
    lote = scenarios.calcular_todos(session, "almacen")
    session.commit()
    assert [e.resultado_json["n"] for e in lote] == [1, 2, 3, 4, 5]
    gen = [e.resultado_json["pedidos_generados"] for e in lote]
    assert len(set(gen)) == 1  # mismos pedidos de partida
    cajas = [e.resultado_json["cajas_generadas"] for e in lote]
    assert cajas[0] == cajas[1] == cajas[4] and cajas[2] == cajas[3] > cajas[0]
    s = [e.resultado_json["semana"] for e in lote]
    for w in s:
        assert w["pedidos_atendidos"] + w["aplazados"] == gen[0]
        assert w["co2_kg"] == pytest.approx(w["litros"] * 2.64, rel=0.01)
    # El escenario 2 (días fijos) recorre menos km que el 1 con la semilla por defecto
    assert s[1]["km"] < s[0]["km"]
    # La furgoneta C solo aparece en el escenario 4
    vehs4 = {v["codigo"] for r in lote[3].resultado_json["por_dia"].values() for v in r["vehiculos"]}
    assert "FC" in vehs4
    for e in lote[:3] + lote[4:]:
        assert "FC" not in {v["codigo"] for r in e.resultado_json["por_dia"].values() for v in r["vehiculos"]}
    # FB nunca en CEN en ningún escenario optimizado
    for e in lote[:4]:
        for r in e.resultado_json["por_dia"].values():
            for v in r["vehiculos"]:
                if v["codigo"] == "FB":
                    assert all(p["zona"] != "CEN" for vu in v["vueltas"] for p in vu["paradas"])
    tabla = scenarios.tabla_comparativa(lote)
    km = next(f for f in tabla if f["clave"] == "km")
    assert km["celdas"][0]["diff"] == 0 and km["celdas"][1]["diff"] < 0
    assert scenarios.ultimos(session)[0].id == lote[0].id


def _preparar_plan(session):
    """Pedido de C007 confirmado para el miércoles 02/12, además de la cartera del 02/12."""
    c = session.get(Cliente, "C007")
    p = pipeline.crear_pedido(session, c, [("05010", 2), ("20101", 1)], "telefono", "admin", confirmar_ahora=True)
    assert p.estado == "CONFIRMADO" and p.fecha_entrega == date(2026, 12, 2)
    return p


def test_plan_del_dia_y_aprobacion(session):
    p7 = _preparar_plan(session)
    fecha = date(2026, 12, 2)
    plan = plan_dia.calcular(session, fecha, "almacen")
    asignadas = [x for x in plan.paradas if x.vehiculo_codigo]
    assert asignadas and any(x.pedido_id == p7.id for x in asignadas)
    assert not session.scalars(select(Notificacion).where(Notificacion.plantilla == "franja")).all()
    # Sin aprobación no hay hoja de conductor
    assert plan_dia.hoja_conductor(session, "FA") == (None, [])
    # Mover una parada a la otra furgoneta (si no es de la ZBE) y recalcular horas
    movible = next((x for x in asignadas if x.cliente.zona_codigo != "CEN"), None)
    if movible is not None:
        destino = "FB" if movible.vehiculo_codigo == "FA" else "FA"
        plan_dia.mover(session, plan, movible.id, destino, 1, "almacen")
        assert movible.vehiculo_codigo == destino and movible.llegada_prevista
        assert plan_dia.resultado(session, plan)["modificado_manual"] is True
    # La ZBE impide mover un cliente de Madrid Centro a la furgoneta B
    cen = next((x for x in plan.paradas if x.cliente.zona_codigo == "CEN"), None)
    if cen is not None:
        with pytest.raises(HTTPException) as exc:
            plan_dia.mover(session, plan, cen.id, "FB", 1, "almacen")
        assert exc.value.status_code == 409
    n = plan_dia.aprobar(session, plan, "almacen")
    session.commit()
    asignadas = [x for x in plan.paradas if x.vehiculo_codigo]
    assert n == len(asignadas) > 0
    assert plan.estado == "aprobado"
    for x in asignadas:
        assert x.pedido.estado == "PLANIFICADO"
        assert x.franja_aviso_inicio and x.franja_aviso_fin
    avisos = session.scalars(select(Notificacion).where(Notificacion.plantilla == "franja")).all()
    assert len(avisos) == n
    par7 = next(x for x in plan.paradas if x.pedido_id == p7.id)
    n7 = next(a for a in avisos if a.relacion == f"parada:{par7.id}")
    assert n7.texto == (
        f"3Barricas: mañana 02/12 llegamos a Restaurante Olavide Demo entre las {par7.franja_aviso_inicio} y las {par7.franja_aviso_fin}."
    )
    # Hoja de conductor disponible tras aprobar
    veh = par7.vehiculo_codigo
    plan_h, paradas = plan_dia.hoja_conductor(session, veh)
    assert plan_h.id == plan.id and paradas
    with pytest.raises(HTTPException):
        plan_dia.aprobar(session, plan, "almacen")
    with pytest.raises(HTTPException):
        plan_dia.calcular(session, fecha, "almacen")


def test_mapa_svg():
    res = {
        "vehiculos": [{"codigo": "FA", "vueltas": [
            {"vuelta": 1, "paradas": [{"lat": 40.4152, "lon": -3.7071, "cliente": "C001", "nombre": "T", "llegada": "08:10"}]},
            {"vuelta": 2, "paradas": [{"lat": 40.43, "lon": -3.70, "cliente": "C009", "nombre": "T", "llegada": "11:10"}]},
        ]}],
        "aplazados": [{"lat": 40.45, "lon": -3.48, "cliente": "C024"}],
    }
    s = mapa.svg(res)
    assert s.startswith("<svg") and 'viewBox="0 0 900 600"' in s
    assert "Algete" in s and "ZBE Distrito Centro" in s and "#6b1e2e" in s
    assert 'stroke-dasharray="7 5"' in s  # vuelta 2 discontinua
    assert 'stroke-dasharray="3 2"' in s  # aplazado con borde discontinuo
    assert mapa.xy(40.61, -3.72) == (0.0, 0.0) and mapa.xy(40.40, -3.35) == (900.0, 560.0)


def test_pantallas_rutas(login, session):
    _preparar_plan(session)
    session.commit()
    c = login("almacen")
    r = c.get("/v2/rutas/plan?fecha=2026-12-02")
    assert r.status_code == 200 and "Calcular plan del 02/12/2026" in r.text
    assert "Calcular plan de mañana" in c.get("/v2/rutas/plan").text
    r = c.post("/v2/rutas/plan/calcular", data={"fecha": "2026-12-02"}, follow_redirects=True)
    assert "Plan calculado" in r.text and "<svg" in r.text and "Orden de carga" in r.text
    plan = plan_dia.plan_de(session, date(2026, 12, 2))
    r = c.post(f"/v2/rutas/plan/{plan.id}/aprobar", follow_redirects=True)
    assert "avisos de franja en la bandeja de salida" in r.text
    assert c.get("/v2/rutas/modelo").status_code == 200
    assert "Modelo reentrenado" in c.post("/v2/rutas/modelo/reentrenar", follow_redirects=True).text
    g = login("gerencia")
    assert g.get("/v2/rutas/plan?fecha=2026-12-02").status_code == 200
    assert g.post("/v2/rutas/plan/calcular", data={"fecha": "2026-12-03"}).status_code == 403
    assert g.get("/v2/rutas/modelo").status_code == 403
    r = g.get("/v2/rutas/escenarios")
    assert r.status_code == 200 and "la decisión corresponde a la dirección" in r.text
    r = g.post("/v2/rutas/escenarios/calcular", follow_redirects=True)
    assert "Comparativa semanal" in r.text and "Reparto a demanda (actual)" in r.text and "<svg" in r.text
    lote = scenarios.ultimos(session)
    r = g.get(f"/v2/rutas/escenarios?ver={lote[4].id}&dia=2026-12-02")
    assert "Plan manual simulado, no medido" in r.text
    r = g.post(f"/v2/rutas/escenarios/{lote[1].id}/propuesta", follow_redirects=True)
    assert "propuesta" in r.text
    assert login("comercial").get("/v2/rutas/escenarios").status_code == 403
