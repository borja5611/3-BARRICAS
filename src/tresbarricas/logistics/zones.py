"""Días fijos de reparto por zona y cálculo de la fecha de entrega (sección 9.2)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import utils
from ..models import ZonaDia


def dias_por_zona(session: Session) -> dict[str, set[int]]:
    out: dict[str, set[int]] = {}
    for zd in session.scalars(select(ZonaDia)):
        out.setdefault(zd.zona_codigo, set()).add(zd.dia_semana)
    return out


def dias_cliente(session: Session, cliente) -> set[int]:
    """Días de reparto de un cliente: `cliente_dia` (v3) si tiene filas; si no, los de su zona (v2)."""
    from ..models import ClienteDia

    codigo = cliente if isinstance(cliente, str) else cliente.codigo
    dias = {cd.dia_semana for cd in session.scalars(select(ClienteDia).where(ClienteDia.cliente_codigo == codigo))}
    if dias:
        return dias
    if isinstance(cliente, str):
        from ..models import Cliente

        cliente = session.get(Cliente, codigo)
    return dias_por_zona(session).get(cliente.zona_codigo, set()) if cliente is not None else set()


def zonas_por_dia(session: Session) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {i: [] for i in range(5)}
    for zona, dias in dias_por_zona(session).items():
        for d in dias:
            out.setdefault(d, []).append(zona)
    for d in out:
        out[d].sort()
    return out


def es_dia_de_zona(session: Session, zona: str, d: date, cliente: str | None = None) -> bool:
    if cliente is not None:
        return d.weekday() in dias_cliente(session, cliente)
    return d.weekday() in dias_por_zona(session).get(zona, set())


def siguiente_dia_zona(dias: set[int], desde: date, incluido: bool = False) -> date:
    """Primer día de reparto de la zona posterior a `desde` (o igual si `incluido`)."""
    if not dias:
        raise ValueError("La zona no tiene días de reparto")
    d = desde if incluido else desde + timedelta(days=1)
    for _ in range(14):
        if d.weekday() in dias:
            return d
        d += timedelta(days=1)
    raise ValueError("Sin día de reparto en dos semanas")  # pragma: no cover


def fecha_entrega(
    session: Session,
    zona: str,
    confirmado_en: datetime,
    urgente: bool = False,
    hora_corte: str | None = None,
    cliente: str | None = None,
) -> date:
    """Regla 9.2.

    Primer día de reparto de la zona estrictamente posterior al día de confirmación; si se
    confirma después de la hora de corte, se cuenta desde el día siguiente. Urgente: siguiente
    día laborable aunque no sea día de su zona.
    """
    dia = confirmado_en.date()
    if urgente:
        return utils.siguiente_laborable(dia)
    corte = hora_corte or utils.param(session, "hora_corte_pedidos", "18:00")
    if confirmado_en.time() > utils.parse_hhmm(corte):
        dia = dia + timedelta(days=1)
    dias = dias_cliente(session, cliente) if cliente is not None else dias_por_zona(session)[zona]
    return siguiente_dia_zona(dias, dia)


def proximos_dias_zona(session: Session, zona: str, desde: date, n: int = 3) -> list[date]:
    dias = dias_por_zona(session).get(zona, set())
    out = []
    d = desde
    while len(out) < n and dias:
        d = siguiente_dia_zona(dias, d)
        out.append(d)
    return out
