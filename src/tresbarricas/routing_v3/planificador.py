"""Planificador de rutas (v4, 10.3): la persona decide, el motor propone.

- `simular(fecha, {ruta: [clientes en orden]})` recalcula horas, km, cajas y ventanas de cada ruta con ese
  orden **sin guardar nada** (también si una parada pasa de una ruta a otra ese día).
- `guardar(...)` guarda el orden manual en los planes en borrador; `optimizar` vuelve a la propuesta del motor.
- `desaprobar` solo si la ruta no ha salido (sin marcas de entrega): enlaces revocados, pedidos a CONFIRMADO.
"""

from __future__ import annotations

from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, utils
from ..models import PlanReparto, PlanV3
from . import enlaces, optimizer, planes


def _paradas_del_dia(session: Session, fecha: date, rutas: list[str], ctx: planes.Contexto) -> dict[str, optimizer.ParadaIn]:
    todas: dict[str, optimizer.ParadaIn] = {}
    for r in rutas:
        for p in planes.paradas_ruta(session, fecha, r, ctx):
            todas[p.cliente] = p
    return todas


def _resumen(out, capacidad: int) -> dict:
    return {
        "km": out.kpis.km, "horas": out.kpis.horas_totales, "fin": out.kpis.fin, "cajas": out.kpis.cajas, "paradas": out.kpis.paradas,
        "ventanas_incumplidas": sum(1 for p in out.paradas if not p.ventana_ok), "capacidad": capacidad, "excede_capacidad": out.kpis.cajas > capacidad,
        "coste_eur": out.kpis.coste_eur,
        "orden": [{"cliente": p.cliente, "nombre": p.nombre, "n": p.orden, "llegada": p.llegada, "ventana": p.ventana, "ventana_ok": p.ventana_ok,
                   "cajas": p.cajas, "lat": p.lat, "lon": p.lon} for p in out.paradas],
    }


def simular(session: Session, fecha: date, asignacion: dict[str, list[str]], geometria: bool = False) -> dict:
    ctx = planes.contexto(session)
    rutas = [r.codigo for r in planes.rutas(session)]
    todas = _paradas_del_dia(session, fecha, rutas, ctx)
    vistos = [c for lista in asignacion.values() for c in lista]
    if len(vistos) != len(set(vistos)):
        raise HTTPException(422, "Una parada aparece en dos rutas.")
    desconocidos = [c for c in vistos if c not in todas]
    if desconocidos:
        raise HTTPException(422, f"Paradas que no son de este día: {', '.join(desconocidos)}")
    router = planes.router_para(ctx, fecha)
    res = {}
    for ruta, secuencia in asignacion.items():
        if ruta not in rutas:
            raise HTTPException(422, f"Ruta desconocida: {ruta}")
        cfg = planes.config_ruta(session, fecha, ruta, ctx, segundos=1.0)
        paradas = [todas[c] for c in secuencia]
        if not paradas:
            res[ruta] = {"km": 0, "horas": 0, "fin": "—", "cajas": 0, "paradas": 0, "ventanas_incumplidas": 0, "capacidad": cfg.capacidad,
                         "excede_capacidad": False, "coste_eur": 0, "orden": []}
            continue
        out = optimizer.optimizar(paradas, cfg, router, ctx.perfil.version, ctx.correccion, geometria=geometria, secuencia_fija=list(secuencia))
        res[ruta] = _resumen(out, cfg.capacidad) | ({"_out": out} if geometria else {})
    return res


def propuesta(session: Session, fecha: date) -> dict:
    """Lo que tiene guardado cada plan (la propuesta del motor o el último orden guardado)."""
    out = {}
    for r in planes.rutas(session):
        p = planes.plan_de(session, fecha, r.codigo)
        if p is not None:
            o = planes.leer_out(p)
            out[r.codigo] = _resumen(o, o.capacidad) | {"plan": p.id, "estado": p.estado, "motor": dict((p.kpis_json or {}).get("motor") or {})}
    return out


def guardar(session: Session, fecha: date, asignacion: dict[str, list[str]], usuario: str) -> list[PlanV3]:
    for ruta in asignacion:
        p = planes.plan_de(session, fecha, ruta)
        if p is not None and p.estado != "borrador":
            raise HTTPException(409, f"El plan de {ruta} ya está aprobado: desapruébalo antes de cambiarlo.")
    sim = simular(session, fecha, asignacion, geometria=True)
    guardados = []
    for ruta, r in sim.items():
        out = r.get("_out")
        if out is None:
            continue
        anterior = planes.plan_de(session, fecha, ruta)
        motor = dict((anterior.kpis_json or {}).get("motor") or {}) if anterior else {}
        if not motor and anterior is not None:
            k = (anterior.kpis_json or {}).get("kpis") or {}
            motor = {"km": k.get("km"), "horas": k.get("horas_totales"), "fin": k.get("fin"),
                     "ventanas_incumplidas": sum(1 for x in ((anterior.kpis_json or {}).get("plan") or {}).get("paradas", []) if not x.get("ventana_ok", True))}
        plan = planes.guardar(session, out, usuario)
        datos = dict(plan.kpis_json or {})
        datos["motor"] = motor
        datos["manual"] = True
        plan.kpis_json = datos
        guardados.append(plan)
    audit.log(session, usuario, "guardar_orden_manual", f"rutas:{fecha.isoformat()}", rutas=list(asignacion))
    return guardados


def optimizar_ruta(session: Session, fecha: date, ruta: str, usuario: str) -> PlanV3:
    p = planes.plan_de(session, fecha, ruta)
    if p is not None and p.estado != "borrador":
        raise HTTPException(409, "El plan ya está aprobado.")
    plan = planes.calcular(session, fecha, ruta, usuario)
    k = (plan.kpis_json or {}).get("kpis") or {}
    datos = dict(plan.kpis_json or {})
    datos["motor"] = {"km": k.get("km"), "horas": k.get("horas_totales"), "fin": k.get("fin"),
                      "ventanas_incumplidas": sum(1 for x in (datos.get("plan") or {}).get("paradas", []) if not x.get("ventana_ok", True))}
    datos["manual"] = False
    plan.kpis_json = datos
    return plan


def ha_salido(plan: PlanV3) -> bool:
    return plan.salida_real_ts is not None or any(p.estado not in ("pendiente",) for p in plan.paradas)


def desaprobar(session: Session, plan: PlanV3, usuario: str) -> None:
    from ..models import Pedido

    if plan.estado == "borrador":
        raise HTTPException(409, "El plan ya está en borrador.")
    if ha_salido(plan):
        raise HTTPException(409, "La ruta ya ha salido: no se puede desaprobar.")
    enlaces.revocar_plan(session, plan, usuario)
    v2_id = (plan.kpis_json or {}).get("plan_reparto_id")
    if v2_id:
        v2 = session.get(PlanReparto, v2_id)
        if v2 is not None:
            v2.estado = "anulado"
    for pp in planes.leer_out(plan).paradas:
        for pid in pp.pedidos:
            ped = session.get(Pedido, pid)
            if ped is not None and ped.estado == "PLANIFICADO":
                ped.estado = "CONFIRMADO"  # vuelta atrás explícita y auditada
    plan.estado = "borrador"
    plan.aprobado_por = None
    plan.aprobado_en = None
    audit.log(session, usuario, "desaprobar_plan_v3", f"plan_v3:{plan.id}", ruta=plan.ruta_codigo, fecha=plan.fecha.isoformat())


def planes_del_dia(session: Session, fecha: date) -> list[PlanV3]:
    return list(session.scalars(select(PlanV3).where(PlanV3.fecha == fecha, PlanV3.estado != "cerrado").order_by(PlanV3.ruta_codigo)))


__all__ = ["simular", "propuesta", "guardar", "optimizar_ruta", "desaprobar", "ha_salido", "utils"]
