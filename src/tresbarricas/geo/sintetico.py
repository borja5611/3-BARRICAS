"""Grafo sintético en rejilla («mini-mundo»), con el mismo formato que el grafo de OpenStreetMap.

Cubre los 15 municipios del mundo v3 con calles cada 200 m (locales), avenidas cada 1,2 km (principales) y
cuatro ejes rápidos de doble sentido. Se usa en los tests del mundo, del optimizador y del entrenador, y
como respaldo sin conexión si no se ha ejecutado `python tasks.py datos-mapa` (la interfaz lo avisa:
«Mapa sintético: no son calles reales»).
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from .build_graph import FACTOR_LIBRE, SOL, VELOCIDAD_CLASE, anillo_de, base_simplificada, haversine_m

ATRIBUCION_SINTETICA = "Mapa sintético de prueba (rejilla): no son calles reales"
BBOX = (40.395, 40.625, -3.735, -3.330)  # lat_min, lat_max, lon_min, lon_max
EJES_LAT = [40.470, 40.560]  # ejes rápidos este-oeste (tipo A-2 y M-12)
EJES_LON = [-3.660, -3.480]  # ejes rápidos norte-sur (tipo A-1 y M-50)


def construir(salida: Path, paso_m: float = 200.0, bbox: tuple[float, float, float, float] = BBOX, cada_avenida: int = 6) -> dict:
    lat0, lat1, lon0, lon1 = bbox
    dlat = paso_m / 110540.0
    dlon = paso_m / (111320.0 * math.cos(math.radians(40.45)))
    filas = int((lat1 - lat0) / dlat) + 1
    cols = int((lon1 - lon0) / dlon) + 1
    lat = np.repeat(lat0 + np.arange(filas) * dlat, cols)
    lon = np.tile(lon0 + np.arange(cols) * dlon, filas)
    idx = np.arange(filas * cols).reshape(filas, cols)
    fila_rapida = {int(round((x - lat0) / dlat)) for x in EJES_LAT}
    col_rapida = {int(round((x - lon0) / dlon)) for x in EJES_LON}

    def clase_fila(r: int) -> str:
        return "trunk" if r in fila_rapida else ("secondary" if r % cada_avenida == 0 else "residential")

    def clase_col(c: int) -> str:
        return "trunk" if c in col_rapida else ("secondary" if c % cada_avenida == 0 else "residential")

    o, d, cl, nom = [], [], [], []
    nombres = [""]
    nombre_idx: dict[str, int] = {"": 0}

    def nombre(texto: str) -> int:
        if texto not in nombre_idx:
            nombre_idx[texto] = len(nombres)
            nombres.append(texto)
        return nombre_idx[texto]

    for r in range(filas):
        c_ = clase_fila(r)
        n_ = nombre(f"{'Autovía' if c_ == 'trunk' else ('Avenida' if c_ == 'secondary' else 'Calle')} Sintética E{r}")
        a, b = idx[r, :-1], idx[r, 1:]
        o += [a, b]
        d += [b, a]
        cl += [c_] * (2 * len(a))
        nom += [n_] * (2 * len(a))
    for c in range(cols):
        c_ = clase_col(c)
        n_ = nombre(f"{'Autovía' if c_ == 'trunk' else ('Avenida' if c_ == 'secondary' else 'Calle')} Sintética N{c}")
        a, b = idx[:-1, c], idx[1:, c]
        o += [a, b]
        d += [b, a]
        cl += [c_] * (2 * len(a))
        nom += [n_] * (2 * len(a))
    origen = np.concatenate(o).astype(np.int32)
    destino = np.concatenate(d).astype(np.int32)
    clases = np.asarray(cl)
    metros = haversine_m(lat[origen], lon[origen], lat[destino], lon[destino]).astype(np.float32)
    kmh = np.asarray([VELOCIDAD_CLASE[c] * FACTOR_LIBRE for c in clases], dtype=np.float32)
    grupo = np.where(clases == "trunk", 0, np.where(clases == "secondary", 1, 2)).astype(np.int8)
    mid_lat = (lat[origen] + lat[destino]) / 2
    mid_lon = (lon[origen] + lon[destino]) / 2
    anillo = anillo_de(haversine_m(mid_lat, mid_lon, SOL[0], SOL[1]) / 1000)
    orden = np.argsort(origen.astype(np.int64) * len(lat) + destino, kind="stable")
    n_ar = len(origen)
    # Geometría: dos puntos por arista (origen y destino)
    geo_lat = np.empty(2 * n_ar)
    geo_lon = np.empty(2 * n_ar)
    geo_lat[0::2], geo_lat[1::2] = lat[origen[orden]], lat[destino[orden]]
    geo_lon[0::2], geo_lon[1::2] = lon[origen[orden]], lon[destino[orden]]
    salida.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(salida / "nodos.npz", osm_id=-(np.arange(len(lat), dtype=np.int64) + 1), lat=lat, lon=lon)
    np.savez_compressed(
        salida / "aristas.npz",
        origen=origen[orden],
        destino=destino[orden],
        metros=metros[orden],
        kmh=kmh[orden],
        grupo=grupo[orden],
        anillo=anillo[orden],
        clase=np.zeros(n_ar, dtype=np.int8),
        nombre=np.asarray(nom, dtype=np.int32)[orden],
        geo_ini=np.arange(0, 2 * n_ar, 2, dtype=np.int64),
        geo_fin=np.arange(1, 2 * n_ar, 2, dtype=np.int64),
        invertida=np.zeros(n_ar, dtype=bool),
        geo_lat=geo_lat,
        geo_lon=geo_lon,
    )
    (salida / "nombres.json").write_text(json.dumps(nombres, ensure_ascii=False), encoding="utf-8")
    meta = {
        "fuente": "rejilla sintética",
        "fecha_pbf": None,
        "nodos": int(len(lat)),
        "nodos_osm": 0,
        "aristas": int(n_ar),
        "paso_m": paso_m,
        "construido_en": datetime.now(tz=UTC).isoformat(timespec="seconds"),
        "atribucion": ATRIBUCION_SINTETICA,
        "sintetico": True,
    }
    meta["version"] = "sintetico-" + hashlib.sha1(json.dumps([paso_m, bbox]).encode()).hexdigest()[:8]
    (salida / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    base_simplificada(salida)
    return meta
