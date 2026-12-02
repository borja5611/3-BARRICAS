"""F5 · Pedidos: estados (9.1), fecha de entrega (9.2) y reglas P01–P09 (9.5)."""

import json
from datetime import date, datetime

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from tresbarricas import config
from tresbarricas.logistics import zones
from tresbarricas.models import Cliente, IncidenciaPedido, Notificacion, Pedido
from tresbarricas.orders import pipeline, rules


def test_corte_lunes_1920_ssr_va_al_jueves(session):
    # Confirmar a las 19:20 del lunes en SSR (martes y jueves): el martes no, por la hora de corte; jueves
    assert zones.fecha_entrega(session, "SSR", datetime(2026, 11, 30, 19, 20)) == date(2026, 12, 3)
    assert zones.fecha_entrega(session, "SSR", datetime(2026, 11, 30, 17, 59)) == date(2026, 12, 1)
    assert zones.fecha_entrega(session, "SSR", datetime(2026, 11, 30, 18, 0)) == date(2026, 12, 1)


def test_fecha_estrictamente_posterior(session):
    # CEN reparte lunes y miércoles: confirmado el lunes por la mañana, miércoles
    assert zones.fecha_entrega(session, "CEN", datetime(2026, 11, 30, 9, 0)) == date(2026, 12, 2)
    # Viernes por la tarde antes del corte en CEN: lunes siguiente
    assert zones.fecha_entrega(session, "CEN", datetime(2026, 12, 4, 17, 0)) == date(2026, 12, 7)
    # Urgente: siguiente laborable aunque no sea día de su zona
    assert zones.fecha_entrega(session, "ALH", datetime(2026, 11, 30, 19, 0), urgente=True) == date(2026, 12, 1)
    assert zones.fecha_entrega(session, "ALH", datetime(2026, 12, 4, 10, 0), urgente=True) == date(2026, 12, 7)


def _crear(session, cliente="C007", lineas=(("05010", 2), ("20101", 1)), canal="telefono", **kw):
    c = session.get(Cliente, cliente)
    return pipeline.crear_pedido(session, c, list(lineas), canal, "admin", **kw)


def test_pedido_telefono_pasa_por_pendiente_y_se_confirma(session):
    p = _crear(session)
    assert p.estado == "PENDIENTE_CONFIRMACION"
    assert p.numero.startswith("P26-")
    pipeline.confirmar(session, p, "admin")
    assert p.estado == "CONFIRMADO" and p.confirmado_por == "admin"
    n = session.scalars(select(Notificacion).where(Notificacion.relacion == f"pedido:{p.id}")).one()
    assert n.plantilla == "recibido" and n.estado == "en_bandeja"
    assert f"hemos recibido tu pedido {p.numero} (3 cajas)" in n.texto
    assert "Te lo llevamos el miércoles 2 de diciembre." in n.texto
    out = config.settings.outbox_dir / n.creada_en.date().isoformat() / f"{n.id}.json"
    assert json.loads(out.read_text(encoding="utf-8"))["plantilla"] == "recibido"


def test_portal_sin_incidencias_queda_a_validacion(session):
    """v4 (13): todo pedido del portal entra a validación en la oficina; nunca se aprueba solo."""
    p = _crear(session, canal="portal")
    assert p.estado == "PENDIENTE_CONFIRMACION"


def test_portal_bajo_minimo_queda_pendiente(session):
    p = _crear(session, lineas=(("05010", 1),), canal="portal")
    assert p.estado == "PENDIENTE_CONFIRMACION"
    regs = [i.regla for i in session.scalars(select(IncidenciaPedido).where(IncidenciaPedido.pedido_id == p.id))]
    assert regs == ["P05"]


@pytest.mark.parametrize(
    "origen,destino",
    [
        ("BORRADOR", "CONFIRMADO"),
        ("CONFIRMADO", "ENTREGADO"),
        ("CONFIRMADO", "RECHAZADO"),
        ("ENTREGADO", "CONFIRMADO"),
        ("RECHAZADO", "CONFIRMADO"),
        ("PLANIFICADO", "ENTREGADO"),
        ("PLANIFICADO", "CONFIRMADO"),
        ("EN_RUTA", "CONFIRMADO"),
    ],
)
def test_transiciones_ilegales_409(origen, destino):
    p = Pedido(estado=origen)
    with pytest.raises(HTTPException) as exc:
        pipeline.transicion(p, destino)
    assert exc.value.status_code == 409


def test_confirmar_y_rechazar_en_estado_final_409(session):
    p = _crear(session)
    pipeline.confirmar(session, p, "admin")
    with pytest.raises(HTTPException) as exc:
        pipeline.rechazar(session, p, "admin")
    assert exc.value.status_code == 409
    with pytest.raises(HTTPException):
        pipeline.confirmar(session, p, "admin")


def test_no_entregado_vuelve_a_confirmado_siguiente_dia_zona(session):
    p = _crear(session)
    pipeline.confirmar(session, p, "admin")
    for e in ["PLANIFICADO", "EN_RUTA", "NO_ENTREGADO"]:
        pipeline.transicion(p, e)
    pipeline.no_entregado_a_confirmado(session, p, date(2026, 12, 2), "almacen")
    assert p.estado == "CONFIRMADO" and p.fecha_entrega == date(2026, 12, 7)


def test_urgente(session):
    p = _crear(session, cliente="C028", lineas=(("10199", 4),))
    pipeline.marcar_urgente(session, p, "admin")
    assert p.urgente and p.fecha_entrega == date(2026, 12, 1)


def _eval(session, interp, cliente="C007", remitente="+34600000007", hora=(10, 0), **kw):
    c = session.get(Cliente, cliente) if cliente else None
    return rules.evaluar(session, interp, c, remitente, datetime(2026, 11, 30, *hora), 0.80, **kw)


def test_reglas_p01_p09(session):
    res = _eval(session, {"es_pedido": False, "lineas": []}, cliente=None, remitente="+34600000099")
    assert res.reglas == ["P01", "P09"]
    assert res.hallazgos[0].mensaje == "No se reconoce el remitente +34600000099"


def test_reglas_p02_p03_p04(session):
    interp = {
        "es_pedido": True,
        "lineas": [
            {"texto_original": "1 de lo bueno", "articulo_codigo": None, "bultos": 1, "confianza": 0.3},
            {"texto_original": "cero de protos", "articulo_codigo": "10210", "bultos": 0, "confianza": 0.9},
        ],
    }
    assert _eval(session, interp).reglas == ["P02", "P03", "P04"]


def test_reglas_p05_p06_p08(session):
    interp = {
        "es_pedido": True,
        "lineas": [{"texto_original": "x", "articulo_codigo": "05011", "bultos": 30, "confianza": 0.95}],
        "fecha_solicitada": "2026-12-05",
    }
    res = _eval(session, interp, cliente="C024", remitente="+34600000024")
    assert res.reglas == ["P06", "P08"]
    assert "El 05/12/2026 no hay reparto en Torrejón de Ardoz; próximo: 09/12/2026" in [h.mensaje for h in res.hallazgos]
    interp = {"es_pedido": True, "lineas": [{"texto_original": "1 de verdejo", "articulo_codigo": "20201", "bultos": 1, "confianza": 0.9}]}
    res = _eval(session, interp, cliente="C006", remitente="+34600000006")
    assert res.reglas == ["P05"] and res.hallazgos[0].mensaje == "Pedido por debajo del mínimo (1 cajas)"


def test_regla_p07_con_pedido_existente(session):
    p = _crear(session)
    pipeline.confirmar(session, p, "admin")
    interp = {"es_pedido": True, "lineas": [{"texto_original": "1 caja de protos crianza", "articulo_codigo": "10211", "bultos": 1, "confianza": 0.95}]}
    res = _eval(session, interp, hora=(12, 30))
    assert res.reglas == ["P07"]
    assert res.union_con["numero"] == p.numero


def test_pantallas_pedidos(login, session):
    p = _crear(session)
    session.commit()
    c = login("admin")
    assert c.get("/pedidos").status_code == 200
    assert c.get("/pedidos?estado=ENTREGADO&canal=whatsapp").status_code == 200
    r = c.get(f"/pedidos/{p.numero}")
    assert r.status_code == 200 and "Pendiente de confirmar" in r.text
    r = c.post(f"/pedidos/{p.numero}/confirmar", follow_redirects=True)
    assert "Pedido confirmado para el 02/12/2026" in r.text
    assert c.post(f"/pedidos/{p.numero}/rechazar").status_code == 409
    c = login("almacen")
    assert c.get(f"/pedidos/{p.numero}").status_code == 200
    assert c.post(f"/pedidos/{p.numero}/urgente").status_code == 403
    c = login("comercial")
    assert c.get("/pedidos").status_code == 403
