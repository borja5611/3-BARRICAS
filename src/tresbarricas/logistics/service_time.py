"""Modelo de tiempos de servicio (10.2): GradientBoostingRegressor sobre el historial de entregas."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

import numpy as np
from sklearn.ensemble import GradientBoostingRegressor
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import db
from ..models import Cliente, EntregaHistorica

ACCESOS = ["normal", "escaleras", "peatonal"]
TIPOS = ["bar", "restaurante", "hotel", "cafeteria", "vinoteca"]
MIN_ENTREGAS = 200


def formula(cajas: float, acceso: str, tipo: str) -> float:
    """Fórmula sin ruido (se usa con menos de 200 entregas)."""
    return max(
        2.0,
        4 + 0.6 * cajas + (5 if acceso == "escaleras" else 0) + (3 if acceso == "peatonal" else 0) + (2 if tipo == "hotel" else 0),
    )


def _features(cajas, acceso, tipo, dia_semana) -> list[float]:
    return [float(cajas)] + [1.0 if acceso == a else 0.0 for a in ACCESOS] + [1.0 if tipo == t else 0.0 for t in TIPOS] + [float(dia_semana)]


@dataclass
class ModeloTiempos:
    n_entregas: int
    mae: float | None
    modelo: GradientBoostingRegressor | None = None
    usa_formula: bool = False
    n_validacion: int = 0
    fecha_corte: str | None = None
    importancias: dict[str, float] = field(default_factory=dict)

    def predecir(self, cajas: float, acceso: str, tipo: str, dia_semana: int) -> float:
        if self.modelo is None:
            return formula(cajas, acceso, tipo)
        return max(2.0, float(self.modelo.predict(np.array([_features(cajas, acceso, tipo, dia_semana)]))[0]))

    @property
    def descripcion(self) -> str:
        if self.usa_formula:
            return "Modelo de tiempos: fórmula por defecto (sin datos suficientes)"
        return f"Error medio del modelo de tiempos: {self.mae:.1f} min (datos sintéticos)".replace(".", ",")


def entrenar(session: Session) -> ModeloTiempos:
    rows = session.execute(
        select(EntregaHistorica.fecha, EntregaHistorica.cajas, EntregaHistorica.minutos_servicio, Cliente.acceso, Cliente.tipo)
        .join(Cliente, Cliente.codigo == EntregaHistorica.cliente_codigo)
        .order_by(EntregaHistorica.fecha, EntregaHistorica.id)
    ).all()
    n = len(rows)
    if n < MIN_ENTREGAS:
        return ModeloTiempos(n_entregas=n, mae=None, usa_formula=True)
    X = np.array([_features(r.cajas, r.acceso, r.tipo, r.fecha.weekday()) for r in rows])
    y = np.array([r.minutos_servicio for r in rows])
    corte = int(n * 0.8)  # 20 % final por fecha para validación
    modelo = GradientBoostingRegressor(n_estimators=200, max_depth=3, random_state=0)
    modelo.fit(X[:corte], y[:corte])
    mae = float(np.mean(np.abs(modelo.predict(X[corte:]) - y[corte:])))
    nombres = ["cajas"] + [f"acceso={a}" for a in ACCESOS] + [f"tipo={t}" for t in TIPOS] + ["dia_semana"]
    importancias = {k: round(float(v), 3) for k, v in zip(nombres, modelo.feature_importances_, strict=True)}
    # Modelo final con todo el historial
    final = GradientBoostingRegressor(n_estimators=200, max_depth=3, random_state=0)
    final.fit(X, y)
    return ModeloTiempos(
        n_entregas=n,
        mae=mae,
        modelo=final,
        n_validacion=n - corte,
        fecha_corte=rows[corte].fecha.isoformat(),
        importancias=importancias,
    )


_cache: dict[str, ModeloTiempos] = {}
_lock = threading.Lock()


def modelo_actual(session: Session, forzar: bool = False) -> ModeloTiempos:
    """Modelo cacheado por base de datos. Solo se reentrena con el botón «Reentrenar» (`forzar`)."""
    clave = str(db.get_engine().url)
    with _lock:
        if forzar or clave not in _cache:
            _cache[clave] = entrenar(session)
        return _cache[clave]


def entregas_registradas(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(EntregaHistorica)) or 0
