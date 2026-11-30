"""Puente entre la base de datos y el motor: pedidos → paradas, flota, depósito y parámetros."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import utils
from ..models import Cliente, Pedido, Vehiculo, Zona
from . import service_time, solver

CAJAS_OBLIGATORIO = 8


def deposito(session: Session) -> tuple[float, float]:
    z = session.get(Zona, "ALG")
    return (z.lat, z.lon)


def parametros(session: Session) -> solver.Parametros:
    return solver.Parametros.desde(utils.all_params(session))


def vehiculos(session: Session, codigos: list[str] | None = None) -> list[solver.VehiculoIn]:
    q = select(Vehiculo).where(Vehiculo.activo.is_(True)).order_by(Vehiculo.codigo)
    if codigos is not None:
        q = q.where(Vehiculo.codigo.in_(codigos))
    return [
        solver.VehiculoIn(v.codigo, v.nombre, v.capacidad_cajas, v.etiqueta_dgt, v.jornada_inicio, v.jornada_fin)
        for v in session.scalars(q)
    ]


def es_obligatorio(cliente: Cliente, cajas: int, urgente: bool) -> bool:
    return cliente.tipo == "hotel" or cajas >= CAJAS_OBLIGATORIO or urgente


def parada(
    session: Session,
    cliente: Cliente,
    cajas: int,
    fecha: date,
    ref: int,
    urgente: bool = False,
    numero: str | None = None,
    modelo: service_time.ModeloTiempos | None = None,
    zonas: dict[str, Zona] | None = None,
) -> solver.ParadaIn:
    modelo = modelo or service_time.modelo_actual(session)
    zona = (zonas or {}).get(cliente.zona_codigo) or session.get(Zona, cliente.zona_codigo)
    return solver.ParadaIn(
        ref=ref,
        cliente=cliente.codigo,
        nombre=cliente.nombre,
        lat=cliente.lat,
        lon=cliente.lon,
        zona=cliente.zona_codigo,
        urbana=zona.urbana,
        zbe=zona.zbe_centro,
        ventana_inicio=cliente.ventana_inicio,
        ventana_fin=cliente.ventana_fin,
        cajas=int(cajas),
        servicio_min=modelo.predecir(cajas, cliente.acceso, cliente.tipo, fecha.weekday()),
        obligatorio=es_obligatorio(cliente, cajas, urgente),
        numero=numero,
    )


def paradas_de_pedidos(session: Session, pedidos: list[Pedido], fecha: date) -> list[solver.ParadaIn]:
    modelo = service_time.modelo_actual(session)
    zonas = {z.codigo: z for z in session.scalars(select(Zona))}
    return [
        parada(session, p.cliente, p.total_cajas, fecha, p.id, p.urgente, p.numero, modelo, zonas)
        for p in sorted(pedidos, key=lambda x: x.id)
    ]


def pedidos_confirmados(session: Session, fecha: date) -> list[Pedido]:
    """El plan del día D toma los pedidos CONFIRMADO con fecha_entrega = D (10.3)."""
    return list(
        session.scalars(
            select(Pedido).where(Pedido.estado == "CONFIRMADO", Pedido.fecha_entrega == fecha).order_by(Pedido.id)
        )
    )
