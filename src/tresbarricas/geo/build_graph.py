"""Construcción del grafo viario desde el PBF de OpenStreetMap (sección 6.1).

- Vías conducibles por `highway` con las exclusiones de 6.1.2.
- Sentido único (6.1.3), velocidad libre por `maxspeed` o por clase (6.1.5) × 0,90.
- Anillo por la distancia del punto medio a la Puerta del Sol (6.1.6) y grupo de vía (6.1.7).
- Mayor componente fuertemente conexa (6.1.8).

Para que las matrices sean rápidas en toda la Comunidad, los nodos intermedios de cada vía (solo
forma) se contraen: los vértices del grafo son los cruces y los extremos de vía, y cada arista guarda su
geometría completa (`geo_lat`/`geo_lon`). Los vértices conservan su id de OpenStreetMap.

Salida en `data/osm/grafo/`: `nodos.npz`, `aristas.npz`, `nombres.json`, `meta.json` y
`base_simplificada.geojson` (vías rápidas y principales para el mapa sin conexión, ≤ 8 MB).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

ATRIBUCION = "Mapa: © colaboradores de OpenStreetMap, ODbL. Extracto de Geofabrik"
SOL = (40.4168, -3.7038)

CONDUCIBLES = {
    "motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link", "secondary",
    "secondary_link", "tertiary", "tertiary_link", "unclassified", "residential", "living_street", "service",
}
SERVICE_EXCLUIDOS = {"driveway", "parking_aisle", "drive-through", "emergency_access"}
ACCESO_NO = {"no", "private"}
ACCESO_SI = {"destination", "delivery", "yes"}

VELOCIDAD_CLASE = {
    "motorway": 100,
    "trunk": 80,
    "motorway_link": 50,
    "trunk_link": 50,
    "primary": 50,
    "secondary": 45,
    "tertiary": 40,
    "primary_link": 35,
    "secondary_link": 35,
    "tertiary_link": 35,
    "unclassified": 40,
    "residential": 28,
    "living_street": 12,
    "service": 15,
}
MAXSPEED_ES = {"ES:urban": 50, "ES:rural": 90, "ES:motorway": 120, "ES:zone30": 30, "ES:living_street": 20}
FACTOR_LIBRE = 0.90

GRUPOS = ["rapida", "principal", "local"]
ANILLOS = ["A0", "A1", "A2", "A3"]
LIMITES_ANILLO_KM = [4.5, 8.5, 15.0]


def grupo_de(clase: str) -> int:
    if clase in {"motorway", "motorway_link", "trunk", "trunk_link"}:
        return 0
    if clase in {"primary", "primary_link", "secondary", "secondary_link"}:
        return 1
    return 2


def velocidad_libre(clase: str, maxspeed: str | None) -> float:
    """km/h efectivos (valor × 0,90)."""
    v = None
    if maxspeed:
        ms = maxspeed.strip()
        if ms in MAXSPEED_ES:
            v = MAXSPEED_ES[ms]
        else:
            num = ms.split(";")[0].split(" ")[0]
            try:
                v = float(num)
                if "mph" in ms:
                    v *= 1.609
            except ValueError:
                v = None
    if v is None or v <= 0:
        v = VELOCIDAD_CLASE[clase]
    return float(v) * FACTOR_LIBRE


def conducible(tags) -> tuple[bool, str]:
    clase = tags.get("highway")
    if clase not in CONDUCIBLES:
        return False, ""
    if clase == "service" and tags.get("service") in SERVICE_EXCLUIDOS:
        return False, ""
    if tags.get("area") == "yes":
        return False, ""
    excepcion = any(tags.get(k) in ACCESO_SI for k in ("motor_vehicle", "goods", "access"))
    if not excepcion and (tags.get("access") in ACCESO_NO or tags.get("motor_vehicle") in ACCESO_NO):
        return False, ""
    return True, clase


def sentido(tags, clase: str) -> int:
    """1 = solo hacia delante; −1 = solo hacia atrás; 0 = doble sentido."""
    ow = tags.get("oneway")
    if ow in {"yes", "true", "1"}:
        return 1
    if ow == "-1":
        return -1
    if ow == "no":
        return 0
    if tags.get("junction") == "roundabout" or clase == "motorway":
        return 1
    return 0


def anillo_de(dist_km: np.ndarray) -> np.ndarray:
    return np.digitize(dist_km, LIMITES_ANILLO_KM, right=True).astype(np.int8)


def haversine_m(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp = p2 - p1
    dl = np.radians(lon2 - lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * 6371000.0 * np.arcsin(np.sqrt(np.minimum(1.0, a)))


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------


def _leer_vias(pbf: Path, progreso: bool):
    import osmium

    refs: list[int] = []
    lats: list[float] = []
    lons: list[float] = []
    ptr = [0]
    clases: list[str] = []
    kmh: list[float] = []
    sentidos: list[int] = []
    nombres_idx: list[int] = []
    nombres: dict[str, int] = {"": 0}
    t0 = time.time()
    n_vias = 0
    fp = osmium.FileProcessor(str(pbf)).with_locations().with_filter(osmium.filter.KeyFilter("highway"))
    for obj in fp:
        if not obj.is_way():
            continue
        ok, clase = conducible(obj.tags)
        if not ok:
            continue
        nds = obj.nodes
        if len(nds) < 2:
            continue
        validos = [(n.ref, n.lat, n.lon) for n in nds if n.location.valid()]
        if len(validos) < 2:
            continue
        for r, la, lo in validos:
            refs.append(r)
            lats.append(la)
            lons.append(lo)
        ptr.append(len(refs))
        clases.append(clase)
        kmh.append(velocidad_libre(clase, obj.tags.get("maxspeed")))
        sentidos.append(sentido(obj.tags, clase))
        nombre = obj.tags.get("name") or obj.tags.get("ref") or ""
        nombres_idx.append(nombres.setdefault(nombre, len(nombres)))
        n_vias += 1
        if progreso and n_vias % 50000 == 0:
            print(f"  {n_vias:,} vías conducibles leídas ({time.time() - t0:.0f} s)".replace(",", "."), flush=True)
    return (
        np.asarray(refs, dtype=np.int64),
        np.asarray(lats, dtype=np.float64),
        np.asarray(lons, dtype=np.float64),
        np.asarray(ptr, dtype=np.int64),
        clases,
        np.asarray(kmh, dtype=np.float32),
        np.asarray(sentidos, dtype=np.int8),
        np.asarray(nombres_idx, dtype=np.int32),
        [k for k, _ in sorted(nombres.items(), key=lambda kv: kv[1])],
    )


def _fecha_pbf(pbf: Path) -> str:
    try:
        import osmium

        h = osmium.io.Reader(str(pbf), osmium.osm.osm_entity_bits.NOTHING).header()
        ts = h.get("osmosis_replication_timestamp") or h.get("timestamp")
        if ts:
            return ts
    except Exception:  # pragma: no cover - depende del fichero
        pass
    return datetime.fromtimestamp(pbf.stat().st_mtime, tz=UTC).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Construcción
# ---------------------------------------------------------------------------


def construir(pbf: Path, salida: Path, progreso: bool = True) -> dict:
    t0 = time.time()
    if progreso:
        print(f"Leyendo {pbf.name} ({pbf.stat().st_size / 1e6:.1f} MB)…", flush=True)
    refs, lats, lons, ptr, clases, kmh_via, sentido_via, nombre_via, nombres = _leer_vias(pbf, progreso)
    n_vias = len(clases)
    if n_vias == 0:
        raise ValueError("El fichero no contiene vías conducibles")
    clase_cod = {c: i for i, c in enumerate(sorted(CONDUCIBLES))}
    grupo_via = np.asarray([grupo_de(c) for c in clases], dtype=np.int8)
    clase_via = np.asarray([clase_cod[c] for c in clases], dtype=np.int8)

    # Posiciones planas → vía
    via_de_pos = np.repeat(np.arange(n_vias), np.diff(ptr))
    uniq, inv = np.unique(refs, return_inverse=True)
    uso = np.bincount(inv, minlength=len(uniq))
    es_vertice_nodo = uso >= 2
    es_vertice_nodo[inv[ptr[:-1]]] = True  # inicio de vía
    es_vertice_nodo[inv[ptr[1:] - 1]] = True  # fin de vía
    es_vertice_pos = es_vertice_nodo[inv]
    # Vías cerradas (rotondas): un tramo que empieza y acaba en el mismo nodo se parte por la mitad
    for _ in range(3):
        vpos = np.nonzero(es_vertice_pos)[0]
        a, b = vpos[:-1], vpos[1:]
        lazo = (via_de_pos[a] == via_de_pos[b]) & (inv[a] == inv[b]) & (b - a >= 2)
        if not lazo.any():
            break
        es_vertice_pos[(a[lazo] + b[lazo]) // 2] = True
    es_vertice_nodo[inv[es_vertice_pos]] = True
    es_vertice_pos = es_vertice_nodo[inv]
    vpos = np.nonzero(es_vertice_pos)[0]

    # Longitudes acumuladas por vía
    sub = np.zeros(len(refs))
    misma = via_de_pos[1:] == via_de_pos[:-1]
    d = haversine_m(lats[:-1], lons[:-1], lats[1:], lons[1:])
    sub[1:] = np.where(misma, d, 0.0)
    cum = np.cumsum(sub)

    ini = vpos[:-1]
    fin = vpos[1:]
    mismo = via_de_pos[ini] == via_de_pos[fin]
    ini, fin = ini[mismo], fin[mismo]
    via_seg = via_de_pos[ini]
    metros = cum[fin] - cum[ini]
    u_nodo = inv[ini]
    v_nodo = inv[fin]
    # Punto medio aproximado (media de extremos) para el anillo
    mid_lat = (lats[ini] + lats[fin]) / 2
    mid_lon = (lons[ini] + lons[fin]) / 2
    anillo = anillo_de(haversine_m(mid_lat, mid_lon, SOL[0], SOL[1]) / 1000)

    sen = sentido_via[via_seg]
    adelante = sen >= 0
    atras = sen <= 0
    # Aristas dirigidas: (origen, destino, seg_ini, seg_fin, invertida)
    o = np.concatenate([u_nodo[adelante], v_nodo[atras]])
    de = np.concatenate([v_nodo[adelante], u_nodo[atras]])
    s_ini = np.concatenate([ini[adelante], ini[atras]])
    s_fin = np.concatenate([fin[adelante], fin[atras]])
    invertida = np.concatenate([np.zeros(adelante.sum(), bool), np.ones(atras.sum(), bool)])
    seg = np.concatenate([np.nonzero(adelante)[0], np.nonzero(atras)[0]])
    m_ar = metros[seg]
    via_ar = via_seg[seg]
    an_ar = anillo[seg]
    # Sin lazos ni aristas de longitud nula
    ok = (o != de) & (m_ar > 0.1)
    o, de, s_ini, s_fin, invertida, m_ar, via_ar, an_ar = (x[ok] for x in (o, de, s_ini, s_fin, invertida, m_ar, via_ar, an_ar))

    # Mayor componente fuertemente conexa
    n_nodos = len(uniq)
    g = coo_matrix((np.ones(len(o), dtype=np.int8), (o, de)), shape=(n_nodos, n_nodos)).tocsr()
    n_comp, etiquetas = connected_components(g, directed=True, connection="strong")
    # Componentes entre vértices reales (los nodos contraídos quedan aislados en esta matriz)
    n_comp = int(len(np.unique(etiquetas[np.unique(np.concatenate([o, de]))])))
    mayor = np.bincount(etiquetas).argmax()
    en_mayor = etiquetas == mayor
    keep = en_mayor[o] & en_mayor[de]
    usados = np.unique(np.concatenate([o[keep], de[keep]]))
    nuevo = -np.ones(n_nodos, dtype=np.int64)
    nuevo[usados] = np.arange(len(usados))
    o2 = nuevo[o[keep]].astype(np.int32)
    d2 = nuevo[de[keep]].astype(np.int32)
    kmh_ar = kmh_via[via_ar[keep]]
    tiempo_libre = m_ar[keep] / (kmh_ar / 3.6)
    # Aristas paralelas: se queda la más rápida en flujo libre
    clave = o2.astype(np.int64) * len(usados) + d2
    orden = np.lexsort((tiempo_libre, clave))
    primera = np.ones(len(orden), bool)
    primera[1:] = clave[orden][1:] != clave[orden][:-1]
    sel = orden[primera]
    sel = sel[np.argsort(clave[sel], kind="stable")]

    # Geometría: solo las posiciones que usan las aristas conservadas
    seg_ini_k = s_ini[keep][sel]
    seg_fin_k = s_fin[keep][sel]
    pos_usadas = np.zeros(len(refs), bool)
    for a, b in zip(seg_ini_k, seg_fin_k, strict=True):
        pos_usadas[a : b + 1] = True
    nueva_pos = np.cumsum(pos_usadas) - 1

    first_pos = np.full(n_nodos, -1, dtype=np.int64)
    first_pos[inv[::-1]] = np.arange(len(inv))[::-1]
    nodos_lat = lats[first_pos[usados]]
    nodos_lon = lons[first_pos[usados]]

    salida.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(salida / "nodos.npz", osm_id=uniq[usados], lat=nodos_lat, lon=nodos_lon)
    np.savez_compressed(
        salida / "aristas.npz",
        origen=o2[sel],
        destino=d2[sel],
        metros=m_ar[keep][sel].astype(np.float32),
        kmh=kmh_ar[sel].astype(np.float32),
        grupo=grupo_via[via_ar[keep][sel]],
        anillo=an_ar[keep][sel],
        clase=clase_via[via_ar[keep][sel]],
        nombre=nombre_via[via_ar[keep][sel]],
        geo_ini=nueva_pos[seg_ini_k].astype(np.int64),
        geo_fin=nueva_pos[seg_fin_k].astype(np.int64),
        invertida=invertida[keep][sel],
        geo_lat=lats[pos_usadas].astype(np.float64),
        geo_lon=lons[pos_usadas].astype(np.float64),
    )
    (salida / "nombres.json").write_text(json.dumps(nombres, ensure_ascii=False), encoding="utf-8")
    segundos = round(time.time() - t0, 1)
    meta = {
        "fuente": pbf.name,
        "fecha_pbf": _fecha_pbf(pbf),
        "tamano_pbf_bytes": pbf.stat().st_size,
        "nodos": int(len(usados)),
        "nodos_osm": int(len(np.unique(refs[pos_usadas]))),
        "aristas": int(len(sel)),
        "vias_conducibles": int(n_vias),
        "componentes_fuertes": int(n_comp),
        "tiempo_construccion_s": segundos,
        "construido_en": datetime.now(tz=UTC).isoformat(timespec="seconds"),
        "clases": sorted(CONDUCIBLES),
        "grupos": GRUPOS,
        "anillos": ANILLOS,
        "atribucion": ATRIBUCION,
        "sintetico": False,
    }
    meta["version"] = "grafo-" + hashlib.sha1(json.dumps([meta["fuente"], meta["fecha_pbf"], meta["nodos"], meta["aristas"]]).encode()).hexdigest()[:10]
    (salida / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    base_simplificada(salida)
    if progreso:
        print(f"Grafo: {meta['nodos']:,} cruces ({meta['nodos_osm']:,} nodos OSM con los de forma) y {meta['aristas']:,} aristas en {segundos} s".replace(",", "."), flush=True)
    return meta


# ---------------------------------------------------------------------------
# Mapa base simplificado (vías rápidas y principales) para el modo sin conexión
# ---------------------------------------------------------------------------


def douglas_peucker(xs: np.ndarray, ys: np.ndarray, tol: float) -> np.ndarray:
    """Índices de los puntos que se conservan (coordenadas proyectadas en metros)."""
    n = len(xs)
    if n <= 2:
        return np.arange(n)
    keep = np.zeros(n, bool)
    keep[0] = keep[-1] = True
    pila = [(0, n - 1)]
    while pila:
        a, b = pila.pop()
        if b - a < 2:
            continue
        x0, y0, x1, y1 = xs[a], ys[a], xs[b], ys[b]
        dx, dy = x1 - x0, y1 - y0
        seg = math.hypot(dx, dy)
        px, py = xs[a + 1 : b], ys[a + 1 : b]
        if seg == 0:
            dist = np.hypot(px - x0, py - y0)
        else:
            dist = np.abs(dy * px - dx * py + x1 * y0 - y1 * x0) / seg
        k = int(np.argmax(dist))
        if dist[k] > tol:
            idx = a + 1 + k
            keep[idx] = True
            pila.append((a, idx))
            pila.append((idx, b))
    return np.nonzero(keep)[0]


COS_LAT = math.cos(math.radians(40.45))


def proyectar(lat, lon):
    return np.asarray(lon) * COS_LAT * 111320.0, np.asarray(lat) * 110540.0


def base_simplificada(dir_grafo: Path, max_bytes: int = 8_000_000) -> Path:
    a = np.load(dir_grafo / "aristas.npz")
    mask = a["grupo"] <= 1
    # Una sola dirección por tramo (las de doble sentido aparecen dos veces)
    ini, fin, grupo = a["geo_ini"][mask], a["geo_fin"][mask], a["grupo"][mask]
    _, unicos = np.unique(np.stack([np.minimum(ini, fin), np.maximum(ini, fin)]), axis=1, return_index=True)
    glat, glon = a["geo_lat"], a["geo_lon"]
    out = dir_grafo / "base_simplificada.geojson"
    for tol in (15.0, 30.0, 60.0, 120.0, 240.0):
        feats = []
        for k in unicos:
            i0, i1 = int(min(ini[k], fin[k])), int(max(ini[k], fin[k]))
            la, lo = glat[i0 : i1 + 1], glon[i0 : i1 + 1]
            x, y = proyectar(la, lo)
            idx = douglas_peucker(x, y, tol)
            coords = [[round(float(lo[i]), 5), round(float(la[i]), 5)] for i in idx]
            feats.append({"type": "Feature", "properties": {"g": int(grupo[k])}, "geometry": {"type": "LineString", "coordinates": coords}})
        texto = json.dumps({"type": "FeatureCollection", "attribution": ATRIBUCION, "features": feats}, separators=(",", ":"))
        if len(texto.encode()) <= max_bytes:
            break
    out.write_text(texto, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> None:
    from .. import config

    p = argparse.ArgumentParser(description="Construye el grafo viario desde un PBF de OpenStreetMap")
    p.add_argument("pbf", nargs="?", default=str(config.settings.osm_dir / "madrid-latest.osm.pbf"))
    p.add_argument("--salida", default=str(config.settings.osm_dir / "grafo"))
    a = p.parse_args(argv)
    construir(Path(a.pbf), Path(a.salida))


if __name__ == "__main__":
    main()
