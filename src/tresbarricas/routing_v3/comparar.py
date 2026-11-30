"""Comparación con el orden del conductor (8.3): mismo día, mismos pedidos, mismo mapa y tráfico, dos órdenes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import utils
from ..models import OrdenHabitual, Pedido
from . import optimizer, planes
from .schemas import PlanV3Out

ESTADOS_EXCLUIDOS = ["BORRADOR", "RECHAZADO"]


def pedidos_fecha(session: Session, fecha: date, ruta: str) -> list[Pedido]:
    """Pedidos del día de la ruta, en cualquier estado activo o ya entregado (sirve para días de la historia)."""
    rdc = planes.ruta_de_clientes(session)
    peds = session.scalars(select(Pedido).where(Pedido.fecha_entrega == fecha, Pedido.estado.notin_(ESTADOS_EXCLUIDOS)).order_by(Pedido.id)).all()
    return [p for p in peds if rdc.get(p.cliente_codigo) == ruta]


def orden_habitual(session: Session, fecha: date, ruta: str) -> OrdenHabitual | None:
    return session.scalar(
        select(OrdenHabitual).where(OrdenHabitual.fecha == fecha, OrdenHabitual.ruta_codigo == ruta).order_by(OrdenHabitual.id.desc())
    )


@dataclass
class Comparacion:
    motor: PlanV3Out
    conductor: PlanV3Out
    filas: list[dict]

    @property
    def km_ahorrados(self) -> float:
        return round(self.conductor.kpis.km - self.motor.kpis.km, 1)

    @property
    def minutos_ahorrados(self) -> float:
        return round((self.conductor.kpis.horas_totales - self.motor.kpis.horas_totales) * 60, 0)


def _incumplidas(out: PlanV3Out) -> int:
    return sum(1 for p in out.paradas if not p.ventana_ok)


def comparar(session: Session, fecha: date, ruta: str, secuencia: list[str], segundos: float = 4.0, geometria: bool = True) -> Comparacion | None:
    ctx = planes.contexto(session)
    pedidos = pedidos_fecha(session, fecha, ruta)
    if not pedidos:
        return None
    cfg = planes.config_ruta(session, fecha, ruta, ctx, segundos=segundos)
    paradas = planes.paradas_ruta(session, fecha, ruta, ctx, pedidos=pedidos)
    router = planes.router_para(ctx, fecha)
    motor = optimizer.optimizar(paradas, cfg, router, ctx.perfil.version, ctx.correccion, geometria=geometria)
    conductor = optimizer.evaluar_orden(paradas, cfg, router, secuencia, ctx.perfil.version, ctx.correccion)
    if not geometria:
        pass
    filas = []
    for nombre, m, c, fmt in [
        ("Kilómetros", motor.kpis.km, conductor.kpis.km, "km"),
        ("Minutos de jornada", round(motor.kpis.horas_totales * 60), round(conductor.kpis.horas_totales * 60), "min"),
        ("Litros de gasóleo", motor.kpis.litros, conductor.kpis.litros, "l"),
        ("Ventanas incumplidas", _incumplidas(motor), _incumplidas(conductor), ""),
        ("Coste estimado (€)", motor.kpis.coste_eur, conductor.kpis.coste_eur, "€"),
    ]:
        filas.append({"indicador": nombre, "motor": m, "conductor": c, "diferencia": round(c - m, 1), "unidad": fmt})
    filas.append({
        "indicador": "Hora de fin", "motor": motor.kpis.fin, "conductor": conductor.kpis.fin,
        "diferencia": utils.hhmm_to_min(conductor.kpis.fin) - utils.hhmm_to_min(motor.kpis.fin), "unidad": "min",
    })
    return Comparacion(motor, conductor, filas)


def guardar_orden(session: Session, fecha: date, ruta: str, secuencia: list[str], usuario: str) -> OrdenHabitual:
    from .. import audit

    oh = OrdenHabitual(fecha=fecha, ruta_codigo=ruta, secuencia_json=list(secuencia), registrado_por=usuario)
    session.add(oh)
    session.flush()
    audit.log(session, usuario, "registrar_orden_habitual", f"orden_habitual:{oh.id}", fecha=fecha.isoformat(), ruta=ruta, paradas=len(secuencia))
    return oh
