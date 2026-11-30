"""G4 · Mundo sintético v3 (sección 14) sobre el mini-mundo."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime

from sqlalchemy import func, select

from tresbarricas import world_v3
from tresbarricas.geo import snap
from tresbarricas.logistics import zones
from tresbarricas.models import (
    Cliente,
    ClienteDia,
    EntregaHistorica,
    NodoCliente,
    OrdenHabitual,
    Parametro,
    Pedido,
    PlanV3,
    RutaPlantilla,
    TramoReal,
    Usuario,
    Vehiculo,
    VersionMotor,
)


def test_90_clientes_ajustados_o_marcados(mundo):
    clientes = mundo.scalars(select(Cliente)).all()
    assert len(clientes) == 90
    nodos = {n.cliente_codigo: n for n in mundo.scalars(select(NodoCliente))}
    assert set(nodos) == {c.codigo for c in clientes}
    # Los que superan 150 m quedan marcados para revisión manual en /maestros
    assert sum(1 for n in nodos.values() if n.distancia_snap_m <= snap.MAX_SNAP_M) >= 85
    assert all(c.nombre.endswith("Demo") for c in clientes)
    assert all(c.telefono_whatsapp == f"+34{600000000 + int(c.codigo[1:])}" for c in clientes)
    tipos = defaultdict(int)
    for c in clientes:
        tipos[c.tipo] += 1
    assert tipos == {"bar": 32, "restaurante": 36, "hotel": 7, "cafeteria": 9, "vinoteca": 6}
    por_zona = defaultdict(int)
    for c in clientes:
        por_zona[c.zona_codigo] += 1
    assert dict(por_zona) == {m[0]: m[5] for m in world_v3.MUNICIPIOS}


def test_rutas_flota_y_parametros(mundo):
    rutas = {r.codigo: r for r in mundo.scalars(select(RutaPlantilla))}
    assert (rutas["NORTE"].vehiculo_codigo, rutas["NORTE"].conductor_usuario) == ("FA", "conductor1")
    assert (rutas["MADRID"].vehiculo_codigo, rutas["MADRID"].conductor_usuario) == ("FB", "conductor2")
    assert mundo.get(Vehiculo, "FB").etiqueta_dgt == "C" and mundo.get(Vehiculo, "FA").etiqueta_dgt == "ECO"
    assert mundo.get(Vehiculo, "FA").capacidad_cajas == 60
    for clave, valor, *_ in world_v3.PARAMETROS_V3:
        assert mundo.get(Parametro, clave).valor == valor
    assert mundo.get(Usuario, "c007").nombre == mundo.get(Cliente, "C007").nombre


def test_calendario_entre_28_y_37_cajas_esperadas(mundo):
    esperadas = world_v3.cajas_esperadas_calendario(mundo)
    assert len(esperadas) == 10
    assert all(28 <= v <= 37 for v in esperadas.values()), esperadas
    dos = mundo.execute(select(ClienteDia.cliente_codigo, func.count()).group_by(ClienteDia.cliente_codigo)).all()
    n_dos = sum(1 for _, n in dos if n == 2)
    assert len(dos) == 90 and n_dos == 36  # 40 % con dos visitas
    # La fecha de entrega usa el calendario del cliente (cliente_dia manda sobre zona_dia)
    c = mundo.get(Cliente, "C001")
    assert zones.dias_cliente(mundo, c) == {cd.dia_semana for cd in mundo.scalars(select(ClienteDia).where(ClienteDia.cliente_codigo == "C001"))}


def test_cada_dia_y_ruta_entre_30_y_35_cajas(mundo):
    ruta = {cd.cliente_codigo: cd.ruta_codigo for cd in mundo.scalars(select(ClienteDia))}
    total: dict[tuple, int] = defaultdict(int)
    for p in mundo.scalars(select(Pedido).where(Pedido.estado == "ENTREGADO")):
        total[(p.fecha_entrega, ruta[p.cliente_codigo])] += p.total_cajas
    assert len(total) == 2 * 2 * 5  # 2 semanas × 5 días × 2 rutas
    assert all(30 <= v <= 35 for v in total.values()), {k: v for k, v in total.items() if not 30 <= v <= 35}
    # Cartera de mañana: solo los pedidos recibidos antes de las 16:00 de hoy (el resto, a la lista «Llamar»)
    manana = mundo.scalars(select(Pedido).where(Pedido.estado == "CONFIRMADO", Pedido.fecha_entrega == date(2026, 12, 1))).all()
    assert 5 < len(manana) and all(p.creado_en <= datetime(2026, 11, 30, 16, 0) for p in manana)
    assert mundo.scalar(select(func.count()).select_from(Pedido).where(Pedido.fecha_entrega == date(2026, 12, 2))) == 0
    assert mundo.scalar(select(func.count()).select_from(Pedido).where(Pedido.urgente.is_(True))) >= 1


def test_historia_con_tramos_y_sesgo_oculto(mundo):
    assert mundo.scalar(select(func.count()).select_from(PlanV3).where(PlanV3.estado == "cerrado")) == 20
    tramos = mundo.scalars(select(TramoReal)).all()
    assert len(tramos) > 150
    assert all(t.minutos_previstos >= 0 and t.franja in range(96) for t in tramos)
    assert mundo.scalar(select(func.count()).select_from(EntregaHistorica)) > 100
    assert mundo.scalar(select(func.count()).select_from(OrdenHabitual)) == 20
    assert world_v3.sesgo_oculto(0, 33) == 1.25 and world_v3.sesgo_oculto(3, 40) == 0.90 and world_v3.sesgo_oculto(1, 33) == 1.0
    # Ninguna parada histórica de la ruta MADRID en la ZBE (FB no entra)
    cen = {c.codigo for c in mundo.scalars(select(Cliente).where(Cliente.zona_codigo == "CEN"))}
    assert not {t.hasta for t in tramos} & cen


def test_motor_inicial_campeon(mundo):
    v = mundo.scalars(select(VersionMotor)).all()
    assert len(v) == 1 and v[0].estado == "campeon" and v[0].nombre.startswith("motor-")


def test_maestros_marca_ajustes_lejanos(mundo_login, mundo):
    n = mundo.get(NodoCliente, "C005")
    n.distancia_snap_m = 320.0
    mundo.commit()
    r = mundo_login("gerencia").get("/maestros?seccion=clientes")
    assert r.status_code == 200
    assert "Revisar ubicación" in r.text and "a más de 150 m" in r.text
