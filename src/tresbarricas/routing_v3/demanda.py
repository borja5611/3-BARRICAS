"""Demanda por cliente: probabilidad de pedir en un día y cajas esperadas.

Si la versión de motor campeona trae un modelo de demanda entrenado (etapa E3 del entrenador), se usa ese.
Si no, se estima con la frecuencia de las últimas 8 semanas en sus días de reparto, con suavizado de Laplace:
(pedidos + 1) / (días programados + 2).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config
from ..models import ClienteDia, Pedido

SEMANAS = 8


@dataclass
class ModeloDemanda:
    origen: str = "frecuencia de las últimas 8 semanas"
    _cache: dict = field(default_factory=dict)
    entrenado: object | None = None  # trainer.models.DemandaEntrenada

    def _datos(self, session: Session, hasta: date) -> tuple[dict, dict, dict]:
        clave = hasta
        if clave not in self._cache:
            # Ventana de 8 semanas, sin contar días anteriores al primer pedido registrado
            primero = session.scalar(select(func.min(Pedido.fecha_entrega)))
            desde = max(hasta - timedelta(weeks=SEMANAS), primero or hasta)
            dias: dict[str, set[int]] = defaultdict(set)
            for cd in session.scalars(select(ClienteDia)):
                dias[cd.cliente_codigo].add(cd.dia_semana)
            pedidos: dict[str, set[date]] = defaultdict(set)
            cajas: dict[str, list[int]] = defaultdict(list)
            for p in session.scalars(
                select(Pedido).where(Pedido.fecha_entrega >= desde, Pedido.fecha_entrega < hasta, Pedido.estado.notin_(["BORRADOR", "RECHAZADO"]))
            ):
                pedidos[p.cliente_codigo].add(p.fecha_entrega)
                cajas[p.cliente_codigo].append(p.total_cajas)
            self._cache[clave] = (dias, pedidos, cajas, desde)
        return self._cache[clave][:3]

    def probabilidad(self, session: Session, cliente: str, fecha: date) -> float:
        if self.entrenado is not None:
            try:
                return float(self.entrenado.probabilidad(session, cliente, fecha))
            except Exception:  # noqa: BLE001 - si el modelo no sabe de este cliente, se usa la frecuencia
                pass
        hasta = min(fecha, config.today() + timedelta(days=1))
        dias, pedidos, _ = self._datos(session, hasta)
        d = dias.get(cliente, set())
        if not d:
            return 0.0
        desde = self._cache[hasta][3]
        programados = [hasta - timedelta(days=k) for k in range(1, SEMANAS * 7 + 1) if (hasta - timedelta(days=k)).weekday() in d and hasta - timedelta(days=k) >= desde]
        n = sum(1 for f in programados if f in pedidos.get(cliente, set()))
        return (n + 1) / (len(programados) + 2)

    def cajas(self, session: Session, cliente: str, fecha: date) -> float:
        if self.entrenado is not None:
            try:
                return float(self.entrenado.cajas(session, cliente, fecha))
            except Exception:  # noqa: BLE001
                pass
        _, _, cajas = self._datos(session, min(fecha, config.today() + timedelta(days=1)))
        c = cajas.get(cliente) or [3]
        return sum(c) / len(c)


def modelo_actual(session: Session) -> ModeloDemanda:
    from . import planes

    v = planes.motor_campeon(session)
    ruta = ((v.componentes_json or {}) if v else {}).get("demanda")
    if ruta and Path(ruta).exists():
        try:
            import joblib

            return ModeloDemanda(origen=f"modelo entrenado ({Path(ruta).name})", entrenado=joblib.load(ruta))
        except Exception:  # noqa: BLE001
            pass
    return ModeloDemanda()
