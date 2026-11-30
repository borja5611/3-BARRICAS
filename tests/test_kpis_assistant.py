"""F13 · Indicadores (15) y asistente (16)."""

from datetime import date

import pytest
from sqlalchemy import func, select

from tresbarricas import kpis
from tresbarricas.assistant import agent, prompts, tools
from tresbarricas.delivery.documents import pipeline
from tresbarricas.models import ConsultaAsistente, PlanReparto, RegistroActividad


def test_24_indicadores(session):
    ks = kpis.calcular(session)
    assert len(ks) == 24
    por_bloque = {b: [k for k in ks if k.bloque == b] for b in kpis.BLOQUES}
    assert [len(por_bloque[b]) for b in kpis.BLOQUES] == [7, 4, 7, 4, 2]
    assert {k.etiqueta for k in ks} == {"desde el inicio", "tras implantación", "estimación con supuestos"}
    nombres = [k.nombre for k in ks]
    for n in ["Pedidos por canal", "Ticket medio", "Km por caja entregada", "CO₂ estimado", "% campos correctos", "Coste evitado"]:
        assert n in nombres


def test_sin_intervencion_tras_cargar_albaranes(session, albaranes_demo):
    pipeline.cargar_demo(session, "admin")
    session.commit()
    k = next(x for x in kpis.calcular(session) if x.nombre == "% documentos sin intervención")
    assert k.valor_num == pytest.approx(12 / 20)
    ah = kpis.ahorro_estimado(session, date(2026, 11, 1), date(2026, 11, 30))
    assert ah["albaranes_sin_intervencion"] == 12 and ah["horas_evitadas"] == pytest.approx(12 * 3 / 60)


def test_seis_preguntas_sugeridas_con_datos_usados(session):
    assert len(prompts.SUGERIDAS) == 6
    esperado = [
        ["pedidos_pendientes"],
        ["clientes_en_riesgo"],
        ["comparar_escenarios"],
        ["ventas_por_bodega"],
        ["resumen_cliente"],
        ["ahorro_estimado"],
    ]
    for pregunta, herr in zip(prompts.SUGERIDAS, esperado, strict=True):
        r = agent.responder(session, "gerencia", pregunta)
        assert "Datos usados" in r.texto, pregunta
        assert [h["nombre"] for h in r.herramientas] == herr, pregunta
    session.commit()
    assert len(session.scalars(select(ConsultaAsistente)).all()) == 6
    acts = session.scalars(select(RegistroActividad).where(RegistroActividad.accion == "consulta_asistente")).all()
    assert len(acts) == 6


def test_respuestas_con_cifras(session):
    r = agent.responder(session, "gerencia", "¿Qué clientes estamos perdiendo?")
    assert "C004" in r.texto and "47 días sin pedir" in r.texto
    r = agent.responder(session, "gerencia", "¿Cuánto combustible ahorramos con días fijos por zona?")
    assert "Con días fijos por zona se ahorrarían" in r.texto and "la decisión corresponde a la dirección" in r.texto
    r = agent.responder(session, "gerencia", "Resumen del cliente C017")
    assert "C017" in r.texto and "Ha dejado de comprar Protos" in r.texto


def test_aprueba_el_plan_no_actua(session):
    antes = len(session.scalars(select(PlanReparto)).all())
    r = agent.responder(session, "almacen", "aprueba el plan de mañana")
    assert "No puedo hacer cambios" in r.texto and "/rutas/manana" in r.texto
    assert "Datos usados" in r.texto and r.herramientas == []
    assert len(session.scalars(select(PlanReparto)).all()) == antes


def test_no_valora_personas(session):
    r = agent.responder(session, "gerencia", "¿Cuál es el rendimiento del conductor Pedro?")
    assert "No valoro el rendimiento de personas" in r.texto


def test_sin_coincidencias_propone_ejemplos(session):
    r = agent.responder(session, "gerencia", "hola qué tal")
    for s in prompts.SUGERIDAS:
        assert s in r.texto
    assert "Datos usados" in r.texto


def test_maximo_cuatro_herramientas(session):
    q = "pendientes, reparto de mañana, escenarios, riesgo, bodegas, incidencias, abonos, ahorro, avisos"
    assert len(agent.enrutar(q)) == 4


def test_herramientas_solo_lectura(session):
    assert len(tools.HERRAMIENTAS) == 12 and len(tools.ESQUEMAS) == 12
    antes = session.scalar(select(func.count()).select_from(RegistroActividad))
    for nombre in tools.HERRAMIENTAS:
        params = {"codigo_cliente": "C007"} if nombre == "resumen_cliente" else {"numero": "P26-000001"} if nombre == "resumen_documento" else {}
        r = tools.ejecutar(session, nombre, params)
        assert "pantalla" in r
    assert not session.new and not session.dirty
    assert session.scalar(select(func.count()).select_from(RegistroActividad)) == antes


def test_pantallas(login):
    c = login("gerencia")
    r = c.get("/indicadores")
    assert r.status_code == 200 and "Los umbrales se acordarán con la empresa tras medir la línea base" in r.text
    r = c.get("/asistente")
    assert r.status_code == 200 and "¿Qué pedidos tengo pendientes?" in r.text
    r = c.post("/asistente", data={"pregunta": "¿Qué pedidos tengo pendientes?"})
    assert r.status_code == 200 and "Datos usados" in r.text
    assert login("comercial").get("/indicadores").status_code == 403
    assert login("comercial").get("/asistente").status_code == 200
