"""Ajuste de puntos al grafo (6.2): árbol KD sobre nodos proyectados; nunca a vías rápidas."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .grafo import GRUPO_RAPIDA, Grafo

COS_LAT = math.cos(math.radians(40.45))
MAX_SNAP_M = 150.0


def proyectar(lat, lon) -> tuple[np.ndarray, np.ndarray]:
    return np.asarray(lon, dtype=np.float64) * COS_LAT * 111320.0, np.asarray(lat, dtype=np.float64) * 110540.0


@dataclass
class Ajuste:
    nodo: int
    lat: float
    lon: float
    distancia_m: float

    @property
    def revisar(self) -> bool:
        return self.distancia_m > MAX_SNAP_M


_arboles: dict[tuple[str, str], tuple[cKDTree, np.ndarray]] = {}


def _arbol(g: Grafo, todos: bool = False) -> tuple[cKDTree, np.ndarray]:
    clave = (g.version + str(g.dir), "todos" if todos else "no_rapida")
    if clave not in _arboles:
        if todos:
            candidatos = np.arange(g.n)
        else:
            mask = g.grupo != GRUPO_RAPIDA
            candidatos = np.unique(np.concatenate([g.origen[mask], g.destino[mask]]))
        x, y = proyectar(g.lat[candidatos], g.lon[candidatos])
        _arboles[clave] = (cKDTree(np.column_stack([x, y])), candidatos)
    return _arboles[clave]


def ajustar(g: Grafo, lat: float, lon: float) -> Ajuste:
    """Nodo más cercano que pertenezca a una arista `local` o `principal`."""
    arbol, cand = _arbol(g)
    x, y = proyectar(lat, lon)
    d, i = arbol.query([float(x), float(y)])
    n = int(cand[int(i)])
    return Ajuste(nodo=n, lat=float(g.lat[n]), lon=float(g.lon[n]), distancia_m=float(d))


def ajustar_varios(g: Grafo, puntos: list[tuple[float, float]]) -> list[Ajuste]:
    if not puntos:
        return []
    arbol, cand = _arbol(g)
    x, y = proyectar([p[0] for p in puntos], [p[1] for p in puntos])
    d, idx = arbol.query(np.column_stack([x, y]))
    out = []
    for dist, i in zip(np.atleast_1d(d), np.atleast_1d(idx), strict=True):
        n = int(cand[int(i)])
        out.append(Ajuste(nodo=n, lat=float(g.lat[n]), lon=float(g.lon[n]), distancia_m=float(dist)))
    return out


def cercanos(g: Grafo, lat: float, lon: float, radio_m: float, todos: bool = True) -> list[int]:
    arbol, cand = _arbol(g, todos=todos)
    x, y = proyectar(lat, lon)
    return [int(cand[i]) for i in arbol.query_ball_point([float(x), float(y)], radio_m)]
