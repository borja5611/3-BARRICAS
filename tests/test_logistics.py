"""F8 · Logística: matriz por franja, modelo de tiempos y motor (10.1–10.5)."""

from datetime import date

import pytest
from sqlalchemy import select

from tresbarricas.logistics import datos, geo, service_time, solver, traffic
from tresbarricas.models import Cliente


def test_franjas_literales():
    assert traffic.velocidad(7 * 60, True) == 15 and traffic.velocidad(8 * 60 + 59, False) == 40
    assert traffic.velocidad(9 * 60, True) == 19 and traffic.velocidad(10 * 60 + 30, False) == 50
    assert traffic.velocidad(12 * 60, True) == 22 and traffic.velocidad(13 * 60, False) == 55
    assert traffic.velocidad(14 * 60, True) == 18 and traffic.velocidad(15 * 60, False) == 45


def test_matriz_haversine_y_franja():
    alg = geo.Punto("ALG", 40.5970, -3.4970, False)
    cen = geo.Punto("C001", 40.4152, -3.7071, True)
    tor = geo.Punto("C024", 40.4560, -3.4800, False)
    prov = geo.HaversineTrafficProvider(1.35)
    dist, dur = prov.matrix([alg, cen, tor], 0)
    km = geo.haversine_km(alg.lat, alg.lon, cen.lat, cen.lon)
    assert dist[0][1] == int(round(km * 1.35 * 1000))
    # Urbana si algún extremo está en zona urbana: ALG→centro a 15 km/h en 07:00–08:59
    assert dur[0][1] == int(round(dist[0][1] / 1000 / 15 * 3600))
    assert dur[0][2] == int(round(dist[0][2] / 1000 / 40 * 3600))
    _, dur3 = prov.matrix([alg, cen, tor], 2)  # 11:00–13:59
    assert dur3[0][1] < dur[0][1]
    with pytest.raises(NotImplementedError):
        geo.GoogleRouteMatrixProvider().matrix([alg], 0)


def test_modelo_tiempos(session):
    m = service_time.modelo_actual(session, forzar=True)
    assert not m.usa_formula and m.n_entregas > 1500
    assert 0 < m.mae < 2.0
    assert m.predecir(10, "escaleras", "hotel", 1) > m.predecir(2, "normal", "bar", 1)
    assert "Error medio del modelo de tiempos" in m.descripcion


def test_formula_sin_datos():
    m = service_time.ModeloTiempos(n_entregas=10, mae=None, usa_formula=True)
    assert m.predecir(5, "peatonal", "bar", 0) == pytest.approx(4 + 3 + 3)
    assert "fórmula por defecto" in m.descripcion


def _plan_sintetico(session, codigos_cajas):
    clientes = {c.codigo: c for c in session.scalars(select(Cliente))}
    fecha = date(2026, 12, 2)
    paradas = [datos.parada(session, clientes[c], cajas, fecha, i) for i, (c, cajas) in enumerate(codigos_cajas)]
    return solver.resolver(paradas, datos.vehiculos(session, ["FA", "FB"]), datos.parametros(session), datos.deposito(session))


@pytest.fixture()
def resultado(session):
    # Centro + periferia con suficiente volumen para obligar a dos vueltas
    pedidos = [
        ("C001", 4), ("C002", 8), ("C003", 3), ("C004", 10), ("C005", 5), ("C006", 2), ("C007", 6),
        ("C008", 3), ("C009", 4), ("C024", 4), ("C025", 7), ("C026", 9), ("C027", 2), ("C017", 8),
        ("C018", 11), ("C021", 3), ("C022", 6), ("C028", 7),
    ]
    return _plan_sintetico(session, pedidos)


def test_fb_nunca_visita_cen(resultado):
    for v in resultado["vehiculos"]:
        if v["codigo"] == "FB":
            assert all(p["zona"] != "CEN" for vu in v["vueltas"] for p in vu["paradas"])
    assert any("no entra en Madrid Centro" in a for a in resultado["avisos"])


def test_capacidad_por_vuelta(resultado):
    for v in resultado["vehiculos"]:
        for vu in v["vueltas"]:
            assert vu["cajas"] <= 30
            assert vu["cajas"] == sum(p["cajas"] for p in vu["paradas"])


def test_llegadas_en_ventana(resultado):
    paradas = [p for v in resultado["vehiculos"] for vu in v["vueltas"] for p in vu["paradas"]]
    assert paradas
    assert all(p["en_ventana"] for p in paradas)
    assert resultado["kpis"]["cumplimiento_ventanas"] == 1.0


def test_dos_pasadas(resultado):
    assert [p["pasada"] for p in resultado["pasadas"]] == [1, 2]


def test_atendidos_mas_aplazados_cuadran(resultado):
    k = resultado["kpis"]
    assert k["pedidos_atendidos"] + k["aplazados"] == k["pedidos_totales"] == 18
    assert k["km"] > 0 and k["litros"] == pytest.approx(k["km"] * 9 / 100, abs=0.1)
    assert k["co2_kg"] == pytest.approx(k["litros"] * 2.64, abs=0.2)


def test_obligatorios_atendidos_o_aviso(resultado):
    obligatorios_aplazados = [a for a in resultado["aplazados"] if a["obligatorio"]]
    if obligatorios_aplazados:
        assert any("obligatorios" in a for a in resultado["avisos"])


def test_orden_de_carga_inverso(resultado):
    for v in resultado["vehiculos"]:
        for vu, carga in zip(v["vueltas"], resultado["orden_carga"][v["codigo"]], strict=True):
            assert carga == [p["cliente"] for p in reversed(vu["paradas"])]


def test_pedido_mayor_que_la_furgoneta(session):
    r = _plan_sintetico(session, [("C024", 31), ("C025", 5)])
    assert any(a["cliente"] == "C024" and "capacidad" in a["motivo"] for a in r["aplazados"])
