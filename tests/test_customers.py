"""F12 · Cliente 360 (13): señales esperadas y tareas sin duplicados."""

from sqlalchemy import func, select

from tresbarricas.customers import c360
from tresbarricas.models import TareaComercial


def _textos(session):
    return {k: [s.texto for s in v] for k, v in c360.senales_todos(session).items()}


def test_senales_esperadas(session):
    t = _textos(session)
    assert "En riesgo: 47 días sin pedir" in t["C004"]
    assert "Caída de compra −55 %" in t["C011"]
    assert "Ha dejado de comprar Protos" in t["C017"]
    assert "Cliente nuevo: primera revisión a los 60 días" in t["C024"]
    assert any(x.startswith("Oportunidad: bodegas no compradas (") and "Terras Gauda" in x and "Quinta Sardonia" in x for x in t["C012"])


def test_prioridades(session):
    s = c360.senales_todos(session)
    pr = {x.tipo: x.prioridad for x in s["C004"]}
    assert pr["riesgo"] == "alta"
    assert {x.tipo: x.prioridad for x in s["C012"]}["oportunidad"] == "baja"
    assert {x.tipo: x.prioridad for x in s["C024"]}["nuevo"] == "media"


def test_modelo_abandono(session):
    m = c360.modelo_abandono(session, forzar=True)
    assert m.modelo is not None and m.auc is not None and 0.5 < m.auc <= 1.0
    probs = c360.probabilidades(session)
    assert probs["C004"] > 0.5
    assert all(p is None or 0 <= p <= 1 for p in probs.values())


def test_tareas_sin_duplicados(session):
    nuevas = c360.generar_tareas(session)
    session.commit()
    assert nuevas
    pares = {(t.cliente_codigo, t.tipo) for t in nuevas}
    assert {("C004", "riesgo"), ("C011", "caida"), ("C017", "caida"), ("C024", "alta"), ("C012", "oportunidad")} <= pares
    assert len(pares) == len(nuevas)
    assert c360.generar_tareas(session) == []
    total = session.scalar(select(func.count()).select_from(TareaComercial))
    c360.generar_tareas(session)
    assert session.scalar(select(func.count()).select_from(TareaComercial)) == total
    t17 = next(t for t in nuevas if t.cliente_codigo == "C017")
    assert "Ha dejado de comprar Protos" in t17.motivo


def test_pantallas_c360(login, session):
    c = login("comercial")
    r = c.get("/clientes")
    assert r.status_code == 200 and "Estimación orientativa entrenada con datos sintéticos" in r.text
    assert "En riesgo: 47 días sin pedir" in c.get("/clientes?solo=senales").text
    for cod in ["C004", "C011", "C017"]:
        r = c.get(f"/clientes/{cod}")
        assert r.status_code == 200 and "<svg" in r.text and "Cajas por semana" in r.text
    r = c.get("/clientes/tareas")
    assert r.status_code == 200 and "C004" in r.text
    t = session.scalars(select(TareaComercial).where(TareaComercial.cliente_codigo == "C004")).first()
    r = c.post(f"/clientes/tareas/{t.id}", data={"estado": "hecha", "nota": "Llamado"}, follow_redirects=True)
    assert "Tarea hecha" in r.text
    assert c.post(f"/clientes/tareas/{t.id}", data={"estado": "hecha"}).status_code == 409
    assert c.get("/clientes/C999").status_code == 404
    assert login("gerencia").get("/clientes/C011").status_code == 200
    assert login("almacen").get("/clientes").status_code == 403
