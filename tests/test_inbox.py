"""F7 · Bandeja multicanal (9.4–9.7): M01–M12 con el mock dan exactamente el resultado esperado."""

from datetime import date

import pytest
from sqlalchemy import select

from tresbarricas.models import AltaCliente, MensajeEntrante, Notificacion, Pedido
from tresbarricas.orders import intake, parser

ESPERADO_REGLAS = {
    "M01": [],
    "M02": ["P02"],
    "M03": [],
    "M04": ["P01", "P09"],
    "M05": [],
    "M06": ["P02", "P04"],
    "M07": ["P06", "P08"],
    "M08": ["P05"],
    "M09": [],
    "M10": ["P07"],
    "M11": [],
    "M12": ["P05"],
}


@pytest.fixture()
def mensajes(session):
    ms = intake.cargar_demo(session, "admin")
    session.commit()
    assert len(ms) == 12
    return {f"M{i + 1:02d}": m for i, m in enumerate(ms)}


def _reglas(m):
    return [h["regla"] for h in m.interpretacion_json["_reglas"]["hallazgos"]]


def test_m01_m12_resultado_esperado(mensajes):
    for k, esperado in ESPERADO_REGLAS.items():
        assert _reglas(mensajes[k]) == esperado, (k, _reglas(mensajes[k]))


def test_detalle_de_interpretaciones(mensajes):
    i = {k: m.interpretacion_json for k, m in mensajes.items()}
    r = {k: m.interpretacion_json["_reglas"] for k, m in mensajes.items()}
    lin = lambda k: [(l["articulo_codigo"], l["bultos"]) for l in i[k]["lineas"]]  # noqa: E731
    assert i["M01"]["cliente_detectado"] == "C007" and lin("M01") == [("05010", 2), ("20101", 1)]
    assert r["M01"]["fecha_propuesta"] == "2026-12-02"
    assert i["M02"]["cliente_detectado"] == "C002" and i["M02"]["lineas"] == [] and i["M02"]["es_pedido"]
    assert "Sugerencia: repetir el último pedido P26-" in i["M02"]["observaciones"]
    assert lin("M03") == [("10210", 3), ("20201", 2), ("20901", 1)] and r["M03"]["fecha_propuesta"] == "2026-12-04"
    assert i["M04"]["es_pedido"] is False and i["M04"]["cliente_detectado"] is None
    assert i["M05"]["cliente_detectado"] == "C017" and lin("M05") == [("20601", 4), ("20301", 2), ("20801", 1)]
    assert lin("M06") == [(None, 1)] and i["M06"]["lineas"][0]["confianza"] < 0.8
    assert lin("M07") == [("05011", 30)] and i["M07"]["fecha_solicitada"] == "2026-12-05"
    assert lin("M08") == [("20201", 1)]
    assert lin("M09") == [("10199", 4), ("20401", 2)] and r["M09"]["fecha_propuesta"] == "2026-12-03"
    assert lin("M10") == [("10211", 1)] and r["M10"]["union_con"]["tipo"] == "mensaje"
    assert lin("M11") == [("20901", 6)] and r["M11"]["fecha_propuesta"] == "2026-12-01"
    assert "urgente" in i["M11"]["observaciones"]
    assert lin("M12") == [("10210", 2)]
    # M12 confirmado tras la hora de corte (19:20 del lunes) en SSR: el martes no, el jueves
    assert r["M12"]["fecha_propuesta"] == "2026-12-03"


def test_coincidencia_mas_larga():
    from tresbarricas import db

    with db.session_scope() as s:
        i = parser.interpretar_mock(s, "3 de petit pittacum y 2 de protos crianza", "+34600000007", date(2026, 11, 30))
    assert [(l.articulo_codigo, l.bultos) for l in i.lineas] == [("05011", 3), ("10211", 2)]


def test_flujo_guion(mensajes, session):
    m01, m09, m06, m10, m04, m12 = (mensajes[k] for k in ["M01", "M09", "M06", "M10", "M04", "M12"])
    # Convertir M01 y M09
    p1 = intake.crear_pedido(session, m01, [("05010", 2), ("20101", 1)], "admin")
    p9 = intake.crear_pedido(session, m09, [("10199", 4), ("20401", 2)], "admin")
    assert p1.estado == p9.estado == "CONFIRMADO"
    assert p1.fecha_entrega == date(2026, 12, 2) and p9.fecha_entrega == date(2026, 12, 3)
    assert p1.canal == "whatsapp" and p9.canal == "audio"
    assert m01.estado == "convertido" and m01.pedido_id == p1.id
    # M10: ahora la propuesta de unión apunta al pedido de M01
    res = intake.evaluar_mensaje(session, m10)
    assert res.reglas == ["P07"] and res.union_con == {"tipo": "pedido", "id": p1.id, "numero": p1.numero}
    intake.unir_con_pedido(session, m10, p1, [("10211", 1)], "admin")
    assert p1.total_cajas == 4 and {l.articulo_codigo for l in p1.lineas} == {"05010", "20101", "10211"}
    # Pedir aclaración en M06
    n = intake.pedir_aclaracion(session, m06, "admin")
    assert n.plantilla == "aclaracion" and n.texto.startswith("3Barricas: para preparar tu pedido necesitamos que nos confirmes: ")
    # Descartar M04 y crear alta
    alta = intake.descartar(session, m04, "admin", crear_alta_cliente=True)
    assert m04.estado == "descartado" and alta is not None
    assert session.scalars(select(AltaCliente)).one().telefono == "+34600000099"
    # M12 tras la hora de corte: jueves
    p12 = intake.crear_pedido(session, m12, [("10210", 2)], "admin")
    assert p12.fecha_entrega == date(2026, 12, 3)
    # Avisos recibido en la bandeja de salida
    textos = [n.texto for n in session.scalars(select(Notificacion).where(Notificacion.plantilla == "recibido"))]
    assert any(p1.numero in t for t in textos)


def test_m11_urgente_lo_marca_la_persona(mensajes, session):
    p = intake.crear_pedido(session, mensajes["M11"], [("20901", 6)], "admin", urgente=True)
    assert p.urgente and p.fecha_entrega == date(2026, 12, 1)


def test_no_se_crea_pedido_de_remitente_desconocido(mensajes, session):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        intake.crear_pedido(session, mensajes["M04"], [("05010", 1)], "admin")
    assert exc.value.status_code == 409


def test_carga_idempotente(mensajes, session):
    intake.cargar_demo(session, "admin")
    assert len(session.scalars(select(MensajeEntrante)).all()) == 12


def test_pantallas_bandeja(login, session):
    c = login("admin")
    r = c.post("/pedidos/bandeja/demo", follow_redirects=True)
    assert r.status_code == 200 and "Cargados 12 mensajes" in r.text
    m01 = session.scalars(select(MensajeEntrante).order_by(MensajeEntrante.id)).first()
    r = c.get(f"/pedidos/bandeja/{m01.id}")
    assert r.status_code == 200 and "Mensaje original" in r.text and "Pedido propuesto" in r.text
    form = {"art_0": "05010", "bultos_0": "2", "art_1": "20101", "bultos_1": "1", "art_2": "", "bultos_2": "", "fecha": "2026-12-02", "confirmar": "1"}
    r = c.post(f"/pedidos/bandeja/{m01.id}/crear", data=form, follow_redirects=True)
    assert "convertido en el pedido P26-" in r.text
    m02 = session.scalars(select(MensajeEntrante).order_by(MensajeEntrante.id)).all()[1]
    r = c.get(f"/pedidos/bandeja/{m02.id}")
    assert "Usarlo como propuesta" in r.text
    assert "(sugerencia)" in c.get(f"/pedidos/bandeja/{m02.id}?usar=sugerencia").text
    r = c.post(f"/pedidos/bandeja/{m02.id}/aclaracion", follow_redirects=True)
    assert "Petición de aclaración" in r.text
    c = login("almacen")
    assert c.get("/pedidos/bandeja").status_code == 403
