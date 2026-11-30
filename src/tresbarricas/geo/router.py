"""Caminos y matrices sobre el grafo (6.3).

- Matriz de tiempos para ≤ 60 puntos con `scipy.sparse.csgraph.dijkstra(indices=fuentes)` sobre una CSR de
  segundos construida para una franja de 15 min.
- Metros y metros por vía rápida de cada camino elegido (recorriendo la matriz de predecesores).
- Geometría GeoJSON del camino, simplificada con Douglas-Peucker a 5 m.
- Caché en disco por (versión del grafo, versión de tráfico, franja, conjunto de nodos).
"""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

from .. import config
from .build_graph import douglas_peucker
from .grafo import GRUPO_RAPIDA, Grafo
from .snap import proyectar

MAX_PUNTOS = 60
FactoresFn = Callable[[int], np.ndarray]


@dataclass
class Matriz:
    nodos: list[int]
    franjas: list[int]
    segundos: np.ndarray  # n × n
    metros: np.ndarray  # n × n
    metros_rapida: np.ndarray  # n × n

    @property
    def n(self) -> int:
        return len(self.nodos)


@dataclass
class Camino:
    nodos: list[int]
    aristas: np.ndarray
    segundos: float
    metros: float
    metros_rapida: float
    coords: list[list[float]]  # [[lon, lat], …] simplificado
    factores: list[float]  # factor de tráfico medio ponderado por tramo de la geometría simplificada

    def geojson(self, **props) -> dict:
        return {"type": "Feature", "properties": props, "geometry": {"type": "LineString", "coordinates": self.coords}}


def sin_trafico(g: Grafo) -> FactoresFn:
    unos = np.ones(len(g.metros))
    return lambda franja: unos


class Router:
    def __init__(self, g: Grafo, factores: FactoresFn | None = None, version_trafico: str = "libre", cache_dir: Path | None = None):
        self.g = g
        self.factores = factores or sin_trafico(g)
        self.version_trafico = version_trafico
        self.cache_dir = cache_dir if cache_dir is not None else (config.settings.motor_dir / "cache" / "matrices")
        self._csr: dict[int, csr_matrix] = {}
        self._seg: dict[int, np.ndarray] = {}
        self._lock = threading.Lock()

    # --- pesos ---
    def segundos_aristas(self, franja: int) -> np.ndarray:
        with self._lock:
            if franja not in self._seg:
                f = np.clip(self.factores(franja), 0.05, 1.0)
                self._seg[franja] = self.g.metros / (self.g.kmh * f / 3.6)
            return self._seg[franja]

    def csr(self, franja: int) -> csr_matrix:
        seg = self.segundos_aristas(franja)
        with self._lock:
            if franja not in self._csr:
                n = self.g.n
                self._csr[franja] = csr_matrix((seg + 1e-6, (self.g.origen, self.g.destino)), shape=(n, n))
            return self._csr[franja]

    # --- matrices ---
    def _clave_cache(self, nodos: list[int], franjas: list[int]) -> str:
        texto = f"{self.g.version}|{self.version_trafico}|{','.join(map(str, franjas))}|{','.join(map(str, nodos))}"
        return hashlib.sha1(texto.encode()).hexdigest()

    def matriz(self, nodos: list[int], franjas: int | list[int], usar_cache: bool = True) -> Matriz:
        n = len(nodos)
        if n > MAX_PUNTOS:
            raise ValueError(f"Como máximo {MAX_PUNTOS} puntos por matriz")
        fr = list(franjas) if isinstance(franjas, list) else [int(franjas)] * n
        ruta_cache = self.cache_dir / f"{self._clave_cache(nodos, fr)}.npz" if usar_cache and self.cache_dir else None
        if ruta_cache is not None and ruta_cache.exists():
            z = np.load(ruta_cache)
            return Matriz(list(nodos), fr, z["segundos"], z["metros"], z["metros_rapida"])
        seg = np.zeros((n, n))
        met = np.zeros((n, n))
        rap = np.zeros((n, n))
        destinos = np.asarray(nodos, dtype=np.int64)
        for franja in sorted(set(fr)):
            filas = [i for i in range(n) if fr[i] == franja]
            fuentes = [nodos[i] for i in filas]
            uniq = sorted(set(fuentes))
            dist, pred = dijkstra(self.csr(franja), directed=True, indices=uniq, return_predecessors=True)
            pos = {u: k for k, u in enumerate(uniq)}
            seg_ar = self.segundos_aristas(franja)
            for i in filas:
                k = pos[nodos[i]]
                seg[i, :] = dist[k, destinos]
                for j in range(n):
                    if i == j or nodos[i] == nodos[j]:
                        continue
                    camino = _reconstruir(pred[k], nodos[i], nodos[j])
                    e = self.g.aristas_de_camino(camino)
                    met[i, j] = float(self.g.metros[e].sum())
                    rap[i, j] = float(self.g.metros[e][self.g.grupo[e] == GRUPO_RAPIDA].sum())
                    seg[i, j] = float(seg_ar[e].sum())
        seg[~np.isfinite(seg)] = 1e7
        np.fill_diagonal(seg, 0)
        if ruta_cache is not None:
            ruta_cache.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(ruta_cache, segundos=seg, metros=met, metros_rapida=rap)
        return Matriz(list(nodos), fr, seg, met, rap)

    # --- caminos ---
    def camino(self, u: int, v: int, franja: int, tolerancia_m: float = 5.0) -> Camino:
        if u == v:
            la, lo = float(self.g.lat[u]), float(self.g.lon[u])
            return Camino([u], np.zeros(0, dtype=np.int64), 0.0, 0.0, 0.0, [[lo, la], [lo, la]], [1.0])
        _, pred = dijkstra(self.csr(franja), directed=True, indices=[u], return_predecessors=True)
        nodos = _reconstruir(pred[0], u, v)
        e = self.g.aristas_de_camino(nodos)
        seg = self.segundos_aristas(franja)[e]
        f = np.clip(self.factores(franja)[e], 0.05, 1.0)
        lats, lons, fs = [], [], []
        for k, arista in enumerate(e):
            la, lo = self.g.geometria_arista(int(arista))
            if k > 0:
                la, lo = la[1:], lo[1:]
            lats.append(la)
            lons.append(lo)
            fs.append(np.full(len(la), f[k]))
        la = np.concatenate(lats)
        lo = np.concatenate(lons)
        fa = np.concatenate(fs)
        x, y = proyectar(la, lo)
        idx = douglas_peucker(x, y, tolerancia_m)
        coords = [[round(float(lo[i]), 6), round(float(la[i]), 6)] for i in idx]
        factores = [round(float(fa[min(idx[i + 1], len(fa) - 1)]), 2) for i in range(len(idx) - 1)]
        return Camino(
            nodos=nodos,
            aristas=e,
            segundos=float(seg.sum()),
            metros=float(self.g.metros[e].sum()),
            metros_rapida=float(self.g.metros[e][self.g.grupo[e] == GRUPO_RAPIDA].sum()),
            coords=coords,
            factores=factores,
        )


def _reconstruir(pred_fila: np.ndarray, u: int, v: int) -> list[int]:
    camino = [int(v)]
    actual = int(v)
    for _ in range(len(pred_fila)):
        if actual == u:
            break
        p = int(pred_fila[actual])
        if p < 0:
            raise ValueError(f"Sin camino de {u} a {v}")
        camino.append(p)
        actual = p
    camino.reverse()
    return camino
