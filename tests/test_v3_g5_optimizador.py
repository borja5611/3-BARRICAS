"""G5 · Optimizador v3 (8.1–8.4) en el mini-mundo: una vuelta, ZBE, fin de ruta y orden de carga."""

from __future__ import annotations

from datetime import date, datetime

import pytest
from sqlalchemy import select

from tresbarricas.geo import zbe
from tresbarricas.models import Cliente, ClienteDia, LineaPedido, Notificacion, Parada, Parametro, Pedido, PlanReparto
from tresbarricas.routing_v3 import optimizer, planes

DIA = date(2026, 12, 1)
SEG = 1.0  # segundos de optimización en los tests


def _out(mundo, ruta, **kw):
    return planes.calcular_out(mundo, DIA, ruta, segundos=SEG, **kw)


def _poner(mundo, clave, valor):
    mundo.get(Parametro, clave).valor = valor
    mundo.flush()


def _pedido(mundo, cliente: str, cajas: int, fecha: date = DIA, urgente: bool = False) -> Pedido:
    n = mundo.scalar(select(Pedido.id).order_by(Pedido.id.desc())) + 1
    p = Pedido(numero=f"P26-9{n:05d}", cliente_codigo=cliente, canal="telefono", creado_en=datetime(2026, 11, 30, 10), fecha_entrega=fecha,
               estado="CONFIRMADO", urgente=urgente, total_cajas=cajas, importe_base=0)
    p.lineas.append(LineaPedido(articulo_codigo="10210", bultos=cajas, unidades=cajas * 12, precio_unidad=8.9, importe=0))
    mundo.add(p)
    mundo.flush()
    return p


def test_una_vuelta_y_orden_de_carga_inverso(mundo):
    out = _out(mundo, "NORTE")
    assert out.paradas and not out.kpis.recarga
    assert {p.vuelta for p in out.paradas} == {1}
    entrega = [p.cliente for p in sorted(out.paradas, key=lambda x: x.orden)]
    assert out.orden_carga == [list(reversed(entrega))]  # lo primero en entregarse, junto a la puerta
    assert out.paradas[0].posicion_carga == len(out.paradas)  # la primera parada se carga la última
    assert out.kpis.cajas == sum(p.total_cajas for p in planes.pedidos_ruta(mundo, DIA, "NORTE"))
    assert out.tramos[0].desde == "ALG" and out.tramos[-1].hasta == "ALG"
    assert out.salida == "07:40" and out.kpis.pasadas <= 3
    assert all(t.coords for t in out.tramos)


def test_recarga_solo_si_supera_capacidad(mundo):
    total = sum(p.total_cajas for p in planes.pedidos_ruta(mundo, DIA, "NORTE"))
    cap = total // 2 + 3
    _poner(mundo, "capacidad_furgoneta_cajas", str(cap))
    out = _out(mundo, "NORTE")
    assert out.kpis.recarga and out.avisos[0] == "Hace falta volver a Algete: la carga supera la capacidad"
    vueltas = {}
    for p in out.paradas:
        vueltas[p.vuelta] = vueltas.get(p.vuelta, 0) + p.cajas
    assert set(vueltas) == {1, 2} and all(v <= cap for v in vueltas.values())
    assert len(out.orden_carga) == 2
    assert any(t.hasta == "ALG" for t in out.tramos[:-1])  # vuelta intermedia a Algete


def test_fb_nunca_en_zbe(mundo):
    zonas = zbe.zonas()
    cen = [c for c in mundo.scalars(select(Cliente).where(Cliente.zona_codigo == "CEN")) if zbe.en_zbe(c.lat, c.lon, zonas)]
    assert cen, "el mini-mundo debe tener clientes de Centro dentro de la ZBE"
    _pedido(mundo, cen[0].codigo, 3)
    out = _out(mundo, "MADRID")
    assert out.vehiculo == "FB" and out.etiqueta == "C"
    assert not any(p.zbe for p in out.paradas)
    assert all(not zbe.en_zbe(p.lat, p.lon, zonas) for p in out.paradas)
    assert cen[0].codigo in {n["cliente"] for n in out.no_servibles}
    assert "no servible con este vehículo" in out.no_servibles[0]["motivo"]
    assert any("ZBE" in a for a in out.avisos)


@pytest.mark.parametrize("fin, ultimo", [("almacen", "ALG"), ("ultima_parada", None), ("punto", "FIN")])
def test_fin_segun_parametro(mundo, fin, ultimo):
    _poner(mundo, "fin_ruta", fin)
    if fin == "punto":
        _poner(mundo, "fin_ruta_lat", "40.4400")
        _poner(mundo, "fin_ruta_lon", "-3.6300")
    out = _out(mundo, "NORTE")
    assert out.fin_tipo == fin
    ultima = max(out.paradas, key=lambda p: p.orden).cliente
    if ultimo is None:
        assert out.tramos[-1].hasta == ultima  # sin vuelta a Algete
    else:
        assert out.tramos[-1].hasta == ultimo and out.tramos[-2].hasta == ultima
    if fin == "punto":
        assert out.fin_punto == [40.44, -3.63]


def test_ventanas_duras_para_hoteles_y_urgentes(mundo):
    paradas = planes.paradas_ruta(mundo, DIA, "NORTE", planes.contexto(mundo))
    clientes = {c.codigo: c for c in mundo.scalars(select(Cliente))}
    for p in paradas:
        assert p.dura == (clientes[p.cliente].tipo == "hotel" or p.urgente)
        assert p.aparcar_min in (7, 5, 3, 2)


def test_evaluacion_penaliza_retraso_blando():
    p = optimizer.ParadaIn("C1", "Bar", 1, 0, 0, 3, 2, 480, 490, False, 2, 5)
    cfg = optimizer.ConfigRuta(ruta="R", fecha=DIA, vehiculo="FA", vehiculo_nombre="A", etiqueta="ECO", capacidad=60, salida_min=460,
                               fin_tipo="almacen", fin_jornada_min=930, coste_km=0.25, coste_hora=18, litros_100km=9,
                               penalizacion_recarga=80, minutos_recarga=20)
    import numpy as np

    seg = np.array([[0, 3600.0], [3600.0, 0]])
    met = np.array([[0, 30000.0], [30000.0, 0]])
    ev = optimizer.evaluar([1], [p], cfg, seg, met)
    assert ev.factible and ev.retraso == pytest.approx(30)  # llega 08:40, ventana hasta 08:10
    assert ev.coste == pytest.approx(60 * 0.25 + (ev.fin - 460) / 60 * 18 + 30 * 2)
    p.dura = True
    assert not optimizer.evaluar([1], [p], cfg, seg, met).factible


def test_guardar_y_aprobar_genera_hoja_v2(mundo):
    plan = planes.calcular(mundo, DIA, "NORTE", "almacen", segundos=SEG)
    assert plan.estado == "borrador" and len(plan.paradas) == len(planes.leer_out(plan).paradas)
    assert plan.geometria_json["type"] == "FeatureCollection"
    n = planes.aprobar(mundo, plan, "almacen")
    assert plan.estado == "aprobado" and n > 0
    v2 = mundo.get(PlanReparto, plan.kpis_json["plan_reparto_id"])
    assert v2.estado == "aprobado" and all(p.vehiculo_codigo == "FA" for p in v2.paradas)
    assert all(p.pedido.estado == "PLANIFICADO" for p in v2.paradas)
    assert mundo.scalar(select(Notificacion).where(Notificacion.plantilla == "franja")) is not None
    with pytest.raises(Exception):
        planes.aprobar(mundo, plan, "almacen")
