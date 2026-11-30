"""ZBE (8.4): perímetros de las ZBEDEP Distrito Centro y Plaza Elíptica.

`python tasks.py datos-zbe` los descarga del portal de datos abiertos y del geoportal del Ayuntamiento
(SHP en ETRS89 UTM 30N), los lee con un lector mínimo de polígonos SHP en Python puro y los guarda en
`data/motor/zbe.geojson`. Si la descarga falla, se usa el polígono aproximado de Distrito Centro de la
especificación, marcado «aproximado» en el mapa.
"""

from __future__ import annotations

import io
import json
import math
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .. import config

URL_CENTRO = "https://datos.madrid.es/dataset/300229-0-trafico-madrid-central/resource/300229-5-trafico-madrid-central-zip/download/300229-5-trafico-madrid-central-zip.zip"
URL_ELIPTICA = "https://geoportal.madrid.es/fsdescargas/IDEAM_WBGEOPORTAL/MOVILIDAD/ZBEDEP/ZBEDEP_Plaza_Eliptica.zip"
ATRIBUCION = "ZBE: Ayuntamiento de Madrid, portal de datos abiertos y geoportal"
# Polígono aproximado de Distrito Centro (literal de 8.4), [lat, lon]
APROXIMADO_CENTRO = [[40.4246, -3.7140], [40.4262, -3.7020], [40.4240, -3.6930], [40.4150, -3.6920], [40.4060, -3.6960], [40.4050, -3.7080], [40.4120, -3.7170], [40.4246, -3.7140]]


@dataclass
class Zona:
    nombre: str
    anillos: list[list[tuple[float, float]]]  # [(lat, lon), …] por anillo
    aproximado: bool = False

    def contiene(self, lat: float, lon: float) -> bool:
        dentro = False
        for anillo in self.anillos:
            if _punto_en_poligono(lat, lon, anillo):
                dentro = not dentro
        return dentro


def _punto_en_poligono(lat: float, lon: float, poli: list[tuple[float, float]]) -> bool:
    dentro = False
    n = len(poli)
    j = n - 1
    for i in range(n):
        yi, xi = poli[i]
        yj, xj = poli[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
            dentro = not dentro
        j = i
    return dentro


# ---------------------------------------------------------------------------
# UTM (ETRS89 ≈ WGS84, huso 30N) → geográficas
# ---------------------------------------------------------------------------


def utm_a_latlon(x: float, y: float, huso: int = 30) -> tuple[float, float]:
    a, f = 6378137.0, 1 / 298.257222101
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    k0 = 0.9996
    x -= 500000.0
    m = y / k0
    mu = m / (a * (1 - e2 / 4 - 3 * e2**2 / 64 - 5 * e2**3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    phi1 = (
        mu
        + (3 * e1 / 2 - 27 * e1**3 / 32) * math.sin(2 * mu)
        + (21 * e1**2 / 16 - 55 * e1**4 / 32) * math.sin(4 * mu)
        + (151 * e1**3 / 96) * math.sin(6 * mu)
        + (1097 * e1**4 / 512) * math.sin(8 * mu)
    )
    n1 = a / math.sqrt(1 - e2 * math.sin(phi1) ** 2)
    t1 = math.tan(phi1) ** 2
    c1 = ep2 * math.cos(phi1) ** 2
    r1 = a * (1 - e2) / (1 - e2 * math.sin(phi1) ** 2) ** 1.5
    d = x / (n1 * k0)
    lat = phi1 - (n1 * math.tan(phi1) / r1) * (
        d**2 / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1**2 - 9 * ep2) * d**4 / 24 + (61 + 90 * t1 + 298 * c1 + 45 * t1**2 - 252 * ep2 - 3 * c1**2) * d**6 / 720
    )
    lon = (d - (1 + 2 * t1 + c1) * d**3 / 6 + (5 - 2 * c1 + 28 * t1 - 3 * c1**2 + 8 * ep2 + 24 * t1**2) * d**5 / 120) / math.cos(phi1)
    return math.degrees(lat), math.degrees(lon) + (huso * 6 - 183)


# ---------------------------------------------------------------------------
# Lector mínimo de polígonos SHP (tipo 5 y 15)
# ---------------------------------------------------------------------------


def leer_poligonos_shp(datos: bytes, utm: bool = True) -> list[list[list[tuple[float, float]]]]:
    """Lista de polígonos; cada uno es una lista de anillos [(lat, lon), …].

    Admite polígonos (tipos 5 y 15) y perímetros dibujados como polilínea (tipos 3 y 13), que se cierran.
    """
    out = []
    pos = 100
    while pos + 8 <= len(datos):
        _num, largo = struct.unpack(">ii", datos[pos : pos + 8])
        cont = datos[pos + 8 : pos + 8 + largo * 2]
        pos += 8 + largo * 2
        if len(cont) < 4:
            continue
        tipo = struct.unpack("<i", cont[:4])[0]
        if tipo not in (3, 5, 13, 15):
            continue
        n_partes, n_puntos = struct.unpack("<ii", cont[36:44])
        partes = list(struct.unpack(f"<{n_partes}i", cont[44 : 44 + 4 * n_partes]))
        base = 44 + 4 * n_partes
        pts = [struct.unpack("<2d", cont[base + 16 * i : base + 16 * (i + 1)]) for i in range(n_puntos)]
        anillos = []
        for k, ini in enumerate(partes):
            fin = partes[k + 1] if k + 1 < len(partes) else n_puntos
            anillo = [utm_a_latlon(x, y) if utm else (y, x) for x, y in pts[ini:fin]]
            if len(anillo) < 3:
                continue
            if anillo[0] != anillo[-1]:
                anillo.append(anillo[0])
            anillos.append([(round(la, 6), round(lo, 6)) for la, lo in anillo])
        out.append(anillos)
    return out


def _shp_de_zip(datos: bytes, contiene: str) -> bytes:
    with zipfile.ZipFile(io.BytesIO(datos)) as z:
        for n in z.namelist():
            if n.lower().endswith(".shp") and contiene.lower() in n.lower():
                return z.read(n)
    raise LookupError(f"No hay SHP con «{contiene}» en el ZIP")


# ---------------------------------------------------------------------------
# Carga y descarga
# ---------------------------------------------------------------------------


def ruta_geojson() -> Path:
    return config.settings.motor_dir / "zbe.geojson"


def _a_geojson(zonas: list[Zona]) -> dict:
    feats = []
    for z in zonas:
        feats.append({
            "type": "Feature",
            "properties": {"nombre": z.nombre, "aproximado": z.aproximado},
            "geometry": {"type": "Polygon", "coordinates": [[[lo, la] for la, lo in an] for an in z.anillos]},
        })
    return {"type": "FeatureCollection", "attribution": ATRIBUCION, "features": feats}


def datos_zbe() -> list[Zona]:
    from .. import descargas

    zonas: list[Zona] = []
    try:
        centro = leer_poligonos_shp(_shp_de_zip(descargas.obtener_bytes(URL_CENTRO), "Madrid_Central"))
        for pol in centro:
            zonas.append(Zona("ZBEDEP Distrito Centro", pol))
        eliptica = leer_poligonos_shp(_shp_de_zip(descargas.obtener_bytes(URL_ELIPTICA), "Limite"))
        for pol in eliptica:
            zonas.append(Zona("ZBEDEP Plaza Elíptica", pol))
        if not zonas:
            raise ValueError("Los SHP no contienen polígonos")
    except Exception as exc:  # noqa: BLE001 - se sigue con el polígono aproximado
        print(f"No se ha podido descargar la ZBE ({exc}); se usa el polígono aproximado de Distrito Centro.", flush=True)
        zonas = [aproximada()]
    ruta = ruta_geojson()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(_a_geojson(zonas), ensure_ascii=False), encoding="utf-8")
    print(f"ZBE guardada en {ruta}: {', '.join(z.nombre for z in zonas)}", flush=True)
    return zonas


def aproximada() -> Zona:
    return Zona("ZBEDEP Distrito Centro (aproximado)", [[(la, lo) for la, lo in APROXIMADO_CENTRO]], aproximado=True)


def zonas() -> list[Zona]:
    ruta = ruta_geojson()
    if ruta.exists():
        try:
            gj = json.loads(ruta.read_text(encoding="utf-8"))
            return [
                Zona(f["properties"]["nombre"], [[(la, lo) for lo, la in an] for an in f["geometry"]["coordinates"]], bool(f["properties"].get("aproximado")))
                for f in gj["features"]
            ]
        except (OSError, KeyError, ValueError):  # pragma: no cover
            pass
    return [aproximada()]


def geojson() -> dict:
    return _a_geojson(zonas())


def en_zbe(lat: float, lon: float, lista: list[Zona] | None = None) -> bool:
    return any(z.contiene(lat, lon) for z in (lista if lista is not None else zonas()))
