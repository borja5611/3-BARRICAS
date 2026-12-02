"""Datos del Centro de mando (v4, 10.1) y del ciclo de compra de los clientes (10.5)."""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config, utils
from ..models import (
    AltaCliente,
    Cliente,
    IncidenciaPedido,
    Llamada,
    MensajeEntrante,
    ParadaV3,
    Pedido,
    PlanV3,
    VersionMotor,
)

ESTADO_PLAN = {"borrador": "borrador", "aprobado": "aprobado", "en_curso": "en ruta", "cerrado": "terminado"}


def _cnt(session, modelo, *cond) -> int:
    return int(session.scalar(select(func.count()).select_from(modelo).where(*cond)) or 0)


def reparto_de(session: Session, fecha: date) -> list[dict]:
    from ..routing_v3 import planes

    out = []
    for rp in planes.rutas(session):
        p = session.scalar(select(PlanV3).where(PlanV3.fecha == fecha, PlanV3.ruta_codigo == rp.codigo).order_by(PlanV3.id.desc()))
        if p is None:
            out.append({"ruta": rp.codigo, "estado": "sin plan", "plan": None})
            continue
        k = (p.kpis_json or {}).get("kpis") or {}
        hechas = sum(1 for x in p.paradas if x.estado in ("entregada", "parcial", "no_entregada"))
        estado = ESTADO_PLAN.get(p.estado, p.estado)
        if p.paradas and hechas == len(p.paradas):
            estado = "terminado"
        out.append({"ruta": rp.codigo, "estado": estado, "plan": p, "paradas": len(p.paradas), "hechas": hechas,
                    "cajas": sum(x.cajas for x in p.paradas), "salida": p.salida, "fin": k.get("fin", "—"),
                    "salida_real": p.salida_real_ts.strftime("%H:%M") if p.salida_real_ts else None})
    return out


def manana(session: Session, fecha: date) -> dict:
    from ..routing_v3 import organizer, planes

    capacidad = int(float(utils.param(session, "capacidad_furgoneta_cajas", "60") or 60))
    rutas = []
    for rp in planes.rutas(session):
        peds = planes.pedidos_ruta(session, fecha, rp.codigo)
        rutas.append({"ruta": rp.codigo, "pedidos": len(peds), "cajas": sum(p.total_cajas for p in peds), "capacidad": capacidad,
                      "plan": planes.plan_de(session, fecha, rp.codigo)})
    try:
        llamar = organizer.avisos_llamar(session, fecha)
    except Exception:  # noqa: BLE001
        llamar = []
    return {"fecha": fecha, "rutas": rutas, "llamar": llamar, "corte": utils.param(session, "hora_corte_pedidos", "18:00")}


def pedidos(session: Session, hoy: date) -> dict:
    return {
        "por_validar": _cnt(session, Pedido, Pedido.estado.in_(["RECIBIDO", "PENDIENTE_CONFIRMACION"])),
        "con_incidencia": _cnt(session, IncidenciaPedido, IncidenciaPedido.estado == "abierta", IncidenciaPedido.pedido_id.is_not(None)),
        "entregados_hoy": _cnt(session, Pedido, Pedido.estado.in_(["ENTREGADO", "ENTREGADO_CON_INCIDENCIA"]), Pedido.fecha_entrega == hoy),
        "confirmados_hoy": _cnt(session, Pedido, Pedido.estado.in_(["CONFIRMADO", "PLANIFICADO", "EN_RUTA"]), Pedido.fecha_entrega == hoy),
    }


def llamadas(session: Session) -> dict:
    return {
        "por_revisar": _cnt(session, Llamada, Llamada.estado.in_(["nueva", "transcrita"])),
        "como_pedido": _cnt(session, Llamada, Llamada.clasificacion == "pedido", Llamada.mensaje_id.is_not(None)),
        "sin_clasificar": _cnt(session, Llamada, Llamada.clasificacion.is_(None)),
        "bandeja": _cnt(session, MensajeEntrante, MensajeEntrante.estado.in_(["nuevo", "interpretado"])),
    }


def ciclos(session: Session, hoy: date) -> dict[str, dict]:
    """Ciclo habitual de compra (mediana de días entre pedidos) y días desde el último, por cliente."""
    fechas: dict[str, list[date]] = defaultdict(list)
    for cod, f in session.execute(select(Pedido.cliente_codigo, Pedido.fecha_entrega).where(
            Pedido.estado.notin_(["BORRADOR", "RECHAZADO"]), Pedido.fecha_entrega.is_not(None), Pedido.fecha_entrega <= hoy)):
        fechas[cod].append(f)
    out = {}
    for cod, fs in fechas.items():
        fs = sorted(set(fs))
        dif = [(b - a).days for a, b in zip(fs, fs[1:], strict=False) if (b - a).days > 0]
        ciclo = statistics.median(dif) if dif else None
        desde = (hoy - fs[-1]).days
        out[cod] = {"ciclo": ciclo, "ultimo": fs[-1], "dias": desde, "atrasado": bool(ciclo and desde > ciclo * 1.5)}
    return out


def clientes(session: Session, hoy: date) -> dict:
    from ..customers import c360

    cs = ciclos(session, hoy)
    nombres = {c.codigo: c.nombre for c in session.scalars(select(Cliente).where(Cliente.activo.is_(True)))}
    atrasados = sorted([(cod, d) for cod, d in cs.items() if d["atrasado"] and cod in nombres], key=lambda x: -x[1]["dias"])
    try:
        senales = c360.senales_todos(session, hoy)
        riesgo = [c for c, ss in senales.items() if any(s.tipo == "riesgo" for s in ss)]
    except Exception:  # noqa: BLE001
        riesgo = []
    return {"atrasados": [{"codigo": c, "nombre": nombres[c], **d} for c, d in atrasados[:8]], "n_atrasados": len(atrasados),
            "riesgo": len(riesgo), "altas": _cnt(session, AltaCliente, AltaCliente.estado == "nueva")}


def motor(session: Session) -> dict:
    campeon = session.scalar(select(VersionMotor).where(VersionMotor.estado == "campeon").order_by(VersionMotor.id.desc()))
    aspirante = session.scalar(select(VersionMotor).where(VersionMotor.estado == "aspirante").order_by(VersionMotor.id.desc()))
    try:
        from ..trainer import loop

        e = loop.estado_entrenador()
    except Exception:  # noqa: BLE001
        e = {"en_marcha": False}
    return {"campeon": campeon.nombre if campeon else "—", "aspirante": aspirante.nombre if aspirante else None, "entrenador": e}


def semana(session: Session, hoy: date) -> list[dict]:
    """Últimos 7 días con reparto: cajas entregadas, km, % paradas en ventana e incidencias."""
    dias = []
    d = hoy
    while len(dias) < 7 and (hoy - d).days < 30:
        d -= timedelta(days=1)
        planes_d = session.scalars(select(PlanV3).where(PlanV3.fecha == d)).all()
        if not planes_d:
            continue
        paradas = session.scalars(select(ParadaV3).where(ParadaV3.plan_id.in_([p.id for p in planes_d]))).all()
        km = sum(float(((p.kpis_json or {}).get("kpis") or {}).get("km") or 0) for p in planes_d)
        en_ventana = sum(1 for x in paradas if x.ventana_ok)
        inc = sum(1 for x in paradas if x.estado in ("parcial", "no_entregada"))
        dias.append({"fecha": d, "cajas": sum(x.cajas_entregadas if x.cajas_entregadas is not None else x.cajas for x in paradas),
                     "km": round(km, 1), "a_tiempo": en_ventana / len(paradas) if paradas else None, "incidencias": inc})
    return list(reversed(dias))


def sparkline(valores: list[float | None], ancho: int = 160, alto: int = 36) -> str:
    vs = [v for v in valores if v is not None]
    if len(vs) < 2:
        return ""
    lo, hi = min(vs), max(vs)
    rango = (hi - lo) or 1
    pts = []
    n = len(valores)
    for k, v in enumerate(valores):
        if v is None:
            continue
        pts.append(f"{k * (ancho - 4) / (n - 1) + 2:.1f},{alto - 3 - (v - lo) / rango * (alto - 6):.1f}")
    return (f'<svg viewBox="0 0 {ancho} {alto}" width="{ancho}" height="{alto}" role="img" aria-hidden="true">'
            f'<polyline points="{" ".join(pts)}" fill="none" stroke="#6b1e2e" stroke-width="2"/></svg>')


__all__ = ["reparto_de", "manana", "pedidos", "llamadas", "clientes", "motor", "semana", "sparkline", "ciclos", "config"]
