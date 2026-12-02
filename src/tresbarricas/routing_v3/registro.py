"""Horas reales del conductor (10, último punto): sin GPS, solo con lo que marca en la app.

- «Voy de camino» a la parada k: hora de salida del punto anterior (`parada_v3.salida_real` de k−1, o la
  salida real de Algete si k es la primera).
- «Entregar» en k: llegada y salida reales de k en `parada_v3` y una fila en `tramo_real` con el tramo
  anterior → k (minutos previstos y km del plan; minutos reales de las marcas). Esas filas alimentan la
  corrección de tiempos por tramos (7.4) en el entrenador.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import utils
from ..models import Parada, ParadaV3, PlanV3, TramoReal
from ..traffic import perfil as perfiles
from . import planes


def _contexto(session: Session, par: Parada) -> tuple[PlanV3, ParadaV3, ParadaV3 | None] | None:
    pv3 = planes.parada_v3_de(session, par)
    if pv3 is None:
        return None
    plan = pv3.plan
    anterior = session.scalar(select(ParadaV3).where(ParadaV3.plan_id == plan.id, ParadaV3.orden < pv3.orden).order_by(ParadaV3.orden.desc()))
    return plan, pv3, anterior


def voy_de_camino(session: Session, par: Parada, ahora: datetime) -> None:
    ctx = _contexto(session, par)
    if ctx is None:
        return
    plan, pv3, anterior = ctx
    if plan.estado == "aprobado":
        plan.estado = "en_curso"
    pv3.estado = "en_camino"
    if anterior is not None:
        if anterior.salida_real is None:
            anterior.salida_real = ahora
    else:
        datos = dict(plan.kpis_json or {})
        datos.setdefault("salida_real_algete", ahora.isoformat(timespec="seconds"))
        plan.kpis_json = datos


def entrega(session: Session, par: Parada, ahora: datetime) -> TramoReal | None:
    ctx = _contexto(session, par)
    if ctx is None:
        return None
    plan, pv3, anterior = ctx
    pv3.llegada_real = par.llegada_real or ahora
    pv3.salida_real = ahora
    # v4 (8.1): estados del móvil; la app con usuario marca con origen «conductor»
    pv3.estado = {"entregada_con_incidencia": "parcial"}.get(par.estado, par.estado)
    pv3.entregada_ts = ahora
    pv3.origen_marca = "conductor"
    if anterior is not None:
        salida = anterior.salida_real
        desde = anterior.cliente_codigo
    else:
        salida_txt = (plan.kpis_json or {}).get("salida_real_algete")
        salida = datetime.fromisoformat(salida_txt) if salida_txt else datetime.combine(plan.fecha, utils.parse_hhmm(plan.salida))
        desde = "ALG"
    tramo = None
    if salida is not None and pv3.llegada_real is not None and pv3.llegada_real > salida:
        previstos, km = _previsto(plan, desde, pv3.cliente_codigo)
        tramo = TramoReal(
            fecha=plan.fecha, ruta_codigo=plan.ruta_codigo, desde=desde, hasta=pv3.cliente_codigo, salida_real=salida,
            llegada_real=pv3.llegada_real, minutos_previstos=previstos,
            minutos_reales=round((pv3.llegada_real - salida).total_seconds() / 60, 2), km_previstos=km,
            franja=perfiles.franja_de_minuto(salida.hour * 60 + salida.minute), origen="entrega",
            perfil_ref=str((plan.kpis_json or {}).get("plan", {}).get("perfil_trafico", "")),
        )
        session.add(tramo)
    if all(p.estado not in {"pendiente", "en_camino", "en_curso"} for p in plan.paradas):
        plan.estado = "cerrado"
    return tramo


def _previsto(plan: PlanV3, desde: str, hasta: str) -> tuple[float, float]:
    for f in (plan.geometria_json or {}).get("features", []):
        pr = f.get("properties", {})
        if pr.get("desde") == desde and pr.get("hasta") == hasta:
            return float(pr.get("minutos", 0)), float(pr.get("km", 0))
    for f in (plan.geometria_json or {}).get("features", []):
        pr = f.get("properties", {})
        if pr.get("hasta") == hasta:
            return float(pr.get("minutos", 0)), float(pr.get("km", 0))
    return 0.0, 0.0
