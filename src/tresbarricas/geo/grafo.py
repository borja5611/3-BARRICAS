"""Carga del grafo viario en memoria (una vez por directorio)."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .. import config

GRUPO_RAPIDA, GRUPO_PRINCIPAL, GRUPO_LOCAL = 0, 1, 2


class GrafoNoDisponible(Exception):
    """No hay grafo construido: hay que ejecutar `python tasks.py datos-mapa` (o `demo-v3`)."""


@dataclass
class Grafo:
    dir: Path
    meta: dict
    osm_id: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    origen: np.ndarray
    destino: np.ndarray
    metros: np.ndarray
    kmh: np.ndarray
    grupo: np.ndarray
    anillo: np.ndarray
    clase: np.ndarray
    nombre: np.ndarray
    geo_ini: np.ndarray
    geo_fin: np.ndarray
    invertida: np.ndarray
    geo_lat: np.ndarray
    geo_lon: np.ndarray
    nombres: list[str]
    claves: np.ndarray = field(init=False)
    anillo_nodo: np.ndarray = field(init=False)

    def __post_init__(self) -> None:
        self.claves = self.origen.astype(np.int64) * self.n + self.destino
        if len(self.claves) > 1 and not np.all(self.claves[1:] >= self.claves[:-1]):
            orden = np.argsort(self.claves, kind="stable")
            for nombre in ("origen", "destino", "metros", "kmh", "grupo", "anillo", "clase", "nombre", "geo_ini", "geo_fin", "invertida"):
                setattr(self, nombre, getattr(self, nombre)[orden])
            self.claves = self.claves[orden]
        from .build_graph import SOL, anillo_de, haversine_m

        self.anillo_nodo = anillo_de(haversine_m(self.lat, self.lon, SOL[0], SOL[1]) / 1000)

    @property
    def n(self) -> int:
        return len(self.lat)

    @property
    def version(self) -> str:
        return self.meta.get("version", "grafo")

    @property
    def sintetico(self) -> bool:
        return bool(self.meta.get("sintetico"))

    def arista(self, u: int, v: int) -> int:
        k = int(u) * self.n + int(v)
        i = int(np.searchsorted(self.claves, k))
        if i >= len(self.claves) or self.claves[i] != k:
            raise KeyError((u, v))
        return i

    def aristas_de_camino(self, nodos: list[int]) -> np.ndarray:
        if len(nodos) < 2:
            return np.zeros(0, dtype=np.int64)
        arr = np.asarray(nodos, dtype=np.int64)
        claves = arr[:-1] * self.n + arr[1:]
        return np.searchsorted(self.claves, claves)

    def geometria_arista(self, e: int) -> tuple[np.ndarray, np.ndarray]:
        a, b = int(self.geo_ini[e]), int(self.geo_fin[e])
        la, lo = self.geo_lat[a : b + 1], self.geo_lon[a : b + 1]
        if self.invertida[e]:
            return la[::-1], lo[::-1]
        return la, lo

    def nombre_arista(self, e: int) -> str:
        return self.nombres[int(self.nombre[e])]


_cache: dict[str, Grafo] = {}
_lock = threading.Lock()


def directorio() -> Path:
    """Grafo de OpenStreetMap si existe; si no, el grafo sintético de respaldo (la interfaz lo avisa)."""
    d = config.settings.grafo_dir
    if existe(d):
        return d
    sintetico = config.settings.osm_dir / "grafo_sintetico"
    if existe(sintetico):
        return sintetico
    return d


def existe(d: Path | None = None) -> bool:
    d = d or directorio()
    return (d / "aristas.npz").is_file() and (d / "nodos.npz").is_file()


def cargar(d: Path | None = None) -> Grafo:
    d = Path(d or directorio())
    clave = str(d.resolve())
    with _lock:
        meta_path = d / "meta.json"
        if not existe(d):
            raise GrafoNoDisponible(f"No hay grafo en {d}. Ejecuta «python tasks.py datos-mapa» o «python tasks.py demo-v3».")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        g = _cache.get(clave)
        if g is not None and g.meta.get("version") == meta.get("version"):
            return g
        nd = np.load(d / "nodos.npz")
        ar = np.load(d / "aristas.npz")
        nombres = json.loads((d / "nombres.json").read_text(encoding="utf-8")) if (d / "nombres.json").exists() else [""]
        g = Grafo(
            dir=d,
            meta=meta,
            osm_id=nd["osm_id"],
            lat=nd["lat"],
            lon=nd["lon"],
            origen=ar["origen"],
            destino=ar["destino"],
            metros=ar["metros"].astype(np.float64),
            kmh=ar["kmh"].astype(np.float64),
            grupo=ar["grupo"],
            anillo=ar["anillo"],
            clase=ar["clase"],
            nombre=ar["nombre"],
            geo_ini=ar["geo_ini"],
            geo_fin=ar["geo_fin"],
            invertida=ar["invertida"],
            geo_lat=ar["geo_lat"],
            geo_lon=ar["geo_lon"],
            nombres=nombres,
        )
        _cache[clave] = g
        return g


def olvidar() -> None:
    with _lock:
        _cache.clear()
