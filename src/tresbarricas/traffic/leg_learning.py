"""Corrección de los tiempos de viaje con las entregas reales (7.4).

Con ≥ 200 filas en `tramo_real`, un `GradientBoostingRegressor` predice `log(minutos_reales / minutos_previstos)`
a partir de: franja, día de la semana, anillo de origen y de destino, proporción de km por vía rápida, km
previstos y mes. Tiempo final = tiempo del perfil × exp(predicción), acotado a [0,6; 2,5]. Se entrena en el
entrenador (R8), nunca en caliente.

«MAE de llegada»: error medio, en minutos, de la hora de llegada a cada parada de una ruta y un día cuando
los tiempos de viaje se predicen (y los de servicio son los reales): acumula los errores de los tramos.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
from scipy.sparse.csgraph import dijkstra
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..geo import snap
from ..geo.grafo import GRUPO_RAPIDA, Grafo
from ..models import NodoCliente, TramoReal

MIN_TRAMOS = 200
LIMITES = (0.6, 2.5)
ALGETE = (40.5970, -3.4970)
# Regularizado (hojas mínimas y submuestreo): con pocos tramos el ruido σ = 0,15 no debe sobreajustarse
PARAMS_GBR = {"n_estimators": 200, "max_depth": 3, "learning_rate": 0.03, "min_samples_leaf": 30, "subsample": 1.0, "random_state": 0}
NOMBRES = ["franja", "dia_semana", "anillo_origen", "anillo_destino", "prop_rapida", "km", "mes"]


def matriz_pares(g: Grafo, nodos: list[int]) -> tuple[np.ndarray, np.ndarray]:
    """Metros y metros por vía rápida del camino más corto en flujo libre entre todos los pares."""
    from ..geo.router import Router

    r = Router(g, cache_dir=None)
    csr = r.csr(40)
    n = len(nodos)
    met = np.zeros((n, n))
    rap = np.zeros((n, n))
    _, pred = dijkstra(csr, directed=True, indices=nodos, return_predecessors=True)
    es_rap = g.grupo == GRUPO_RAPIDA
    for i in range(n):
        p = pred[i]
        for j in range(n):
            if i == j or nodos[i] == nodos[j]:
                continue
            camino = [nodos[j]]
            actual = nodos[j]
            while actual != nodos[i]:
                actual = int(p[actual])
                if actual < 0:
                    break
                camino.append(actual)
            camino.reverse()
            e = g.aristas_de_camino(camino)
            met[i, j] = g.metros[e].sum()
            rap[i, j] = g.metros[e][es_rap[e]].sum()
    return met, rap


@dataclass
class DatosTramos:
    X: np.ndarray
    y: np.ndarray  # log(real / previsto)
    previsto: np.ndarray
    real: np.ndarray
    fecha: list[date]
    grupo: list[tuple]  # (fecha, ruta) para el MAE de llegada
    orden: np.ndarray  # orden temporal dentro del grupo


def nodos_clientes(session: Session, g: Grafo) -> dict[str, int]:
    idx = {int(x): i for i, x in enumerate(g.osm_id.tolist())}
    out = {"ALG": snap.ajustar(g, *ALGETE).nodo}
    for nc in session.scalars(select(NodoCliente)):
        i = idx.get(int(nc.nodo_osm))
        out[nc.cliente_codigo] = i if i is not None else snap.ajustar(g, nc.lat_snap, nc.lon_snap).nodo
    return out


def datos(session: Session, g: Grafo, pares: tuple[list[str], np.ndarray, np.ndarray] | None = None) -> DatosTramos:
    nodo = nodos_clientes(session, g)
    codigos = sorted(nodo)
    if pares is None:
        met, rap = matriz_pares(g, [nodo[c] for c in codigos])
    else:
        codigos, met, rap = pares
    pos = {c: i for i, c in enumerate(codigos)}
    filas = session.scalars(select(TramoReal).where(TramoReal.minutos_previstos > 0, TramoReal.minutos_reales > 0).order_by(TramoReal.fecha, TramoReal.ruta_codigo, TramoReal.salida_real)).all()
    X, y, prev, real, fechas, grupos, orden = [], [], [], [], [], [], []
    contador: dict[tuple, int] = defaultdict(int)
    for t in filas:
        if t.desde not in pos or t.hasta not in pos:
            continue
        i, j = pos[t.desde], pos[t.hasta]
        m = met[i, j] or max(1.0, t.km_previstos * 1000)
        X.append([t.franja, t.fecha.weekday(), int(g.anillo_nodo[nodo[t.desde]]), int(g.anillo_nodo[nodo[t.hasta]]), rap[i, j] / m if m else 0.0, t.km_previstos, t.fecha.month])
        y.append(np.log(t.minutos_reales / t.minutos_previstos))
        prev.append(t.minutos_previstos)
        real.append(t.minutos_reales)
        fechas.append(t.fecha)
        clave = (t.fecha, t.ruta_codigo)
        grupos.append(clave)
        orden.append(contador[clave])
        contador[clave] += 1
    return DatosTramos(np.asarray(X, dtype=float).reshape(-1, len(NOMBRES)), np.asarray(y), np.asarray(prev), np.asarray(real), fechas, grupos, np.asarray(orden))


def mae_llegada(previsto: np.ndarray, real: np.ndarray, grupos: list[tuple]) -> float:
    """Error medio de la hora de llegada acumulando los errores de los tramos de cada ruta y día."""
    errores = []
    acumulado: dict[tuple, float] = defaultdict(float)
    for p, r, gk in zip(previsto, real, grupos, strict=True):
        acumulado[gk] += p - r
        errores.append(abs(acumulado[gk]))
    return float(np.mean(errores)) if errores else 0.0


@dataclass
class Correccion:
    modelo: object
    n_tramos: int
    mae_tramo_min: float
    mae_llegada_defecto: float
    mae_llegada_corregido: float
    importancias: dict = field(default_factory=dict)

    def factor(self, X: np.ndarray) -> np.ndarray:
        return np.clip(np.exp(self.modelo.predict(X)), *LIMITES)

    def __call__(self, m, g: Grafo, fecha: date) -> np.ndarray:
        """Multiplicador n × n para una matriz del router (td_matrix.Correccion)."""
        n = m.n
        filas = []
        for i in range(n):
            for j in range(n):
                metros = m.metros[i, j]
                filas.append([m.franjas[i], fecha.weekday(), int(g.anillo_nodo[m.nodos[i]]), int(g.anillo_nodo[m.nodos[j]]),
                              (m.metros_rapida[i, j] / metros) if metros else 0.0, metros / 1000, fecha.month])
        mult = self.factor(np.asarray(filas, dtype=float)).reshape(n, n)
        np.fill_diagonal(mult, 1.0)
        return mult


def entrenar(d: DatosTramos, validacion_desde: date | None = None, excluir: set[date] | None = None) -> Correccion | None:
    from sklearn.ensemble import GradientBoostingRegressor

    excluir = excluir or set()
    usar = np.array([f not in excluir for f in d.fecha], dtype=bool)
    if usar.sum() < MIN_TRAMOS:
        return None
    if validacion_desde is None:
        fechas = sorted({f for f, u in zip(d.fecha, usar, strict=True) if u})
        validacion_desde = fechas[max(0, len(fechas) - 10)]  # 2 semanas laborables
    ent = usar & np.array([f < validacion_desde for f in d.fecha])
    val = usar & ~ent
    if ent.sum() < MIN_TRAMOS // 2 or val.sum() == 0:
        return None
    modelo = GradientBoostingRegressor(**PARAMS_GBR)
    modelo.fit(d.X[ent], d.y[ent])
    pred = d.previsto[val] * np.clip(np.exp(modelo.predict(d.X[val])), *LIMITES)
    grupos_val = [g for g, v in zip(d.grupo, val, strict=True) if v]
    corr = Correccion(
        modelo=modelo,
        n_tramos=int(ent.sum()),
        mae_tramo_min=float(np.mean(np.abs(pred - d.real[val]))),
        mae_llegada_defecto=mae_llegada(d.previsto[val], d.real[val], grupos_val),
        mae_llegada_corregido=mae_llegada(pred, d.real[val], grupos_val),
        importancias={k: round(float(v), 3) for k, v in zip(NOMBRES, modelo.feature_importances_, strict=True)},
    )
    # Modelo final con todos los tramos de entrenamiento y validación (nunca con las semanas reservadas)
    final = GradientBoostingRegressor(**PARAMS_GBR)
    final.fit(d.X[usar], d.y[usar])
    corr.modelo = final
    return corr


def evaluar(corr: Correccion | None, d: DatosTramos, fechas: set[date]) -> float:
    """MAE de llegada en un conjunto de días (p. ej. las semanas reservadas)."""
    sel = np.array([f in fechas for f in d.fecha], dtype=bool)
    if not sel.any():
        return 0.0
    prev = d.previsto[sel]
    if corr is not None:
        prev = prev * corr.factor(d.X[sel])
    return mae_llegada(prev, d.real[sel], [g for g, s in zip(d.grupo, sel, strict=True) if s])


def guardar(corr: Correccion, path: Path) -> Path:
    import joblib

    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(corr, path)
    return path


def cargar_correccion(path: Path) -> Correccion:
    import joblib

    return joblib.load(path)
