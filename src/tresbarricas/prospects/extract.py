"""Captación por densidad de ruta (13): `python tasks.py captar`.

1. Extrae del mismo PBF de OpenStreetMap los establecimientos de la tabla 13.1 (sin cadenas, sin nombre ni
   `disused:*`, sin comida rápida) con su peso y la afinidad de su cocina.
2. Para cada ruta y día, la «ruta tipo» es el plan medio de las últimas 8 semanas de ese día (los clientes
   que más se repiten, en su orden medio). A ≤ 25 min en coche de alguna de sus paradas, el desvío es el
   mínimo coste de inserción: minutos extra de conducción + aparcar + 6 min de servicio.
3. puntuación = 100 × peso × afinidad × 1 / (1 + desvío / 6) × (1,1 si tiene web u horario).

Datos de OpenStreetMap (ODbL). No verificado: puede estar cerrado o ser ya cliente.
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

import numpy as np
from scipy.sparse.csgraph import dijkstra
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config, db, utils
from ..geo import grafo as grafo_mod
from ..geo import snap
from ..models import Cliente, ParadaV3, PlanV3, Prospecto
from ..routing_v3 import planes
from ..traffic import perfil as perfiles

TEXTO_FIJO = "Datos de OpenStreetMap (ODbL). No verificado: puede estar cerrado o ser ya cliente. Contactar solo por canales profesionales públicos."
MAX_MIN = 25.0
SERVICIO_MIN = 6.0
FRANJA_REFERENCIA = 40  # 10:00, en mitad del reparto
AFINIDAD_ALTA = {"spanish", "regional", "tapas", "mediterranean", "seafood", "steak_house", "grill", "basque", "galician", "asturian", "wine"}
AFINIDAD_MEDIA = {"italian", "french", "international"}
PALABRAS_VINO = ("vino", "wine", "enoteca", "bodega")


@dataclass
class Establecimiento:
    osm_id: str
    nombre: str
    tipo: str
    peso: float
    cocina: str
    lat: float
    lon: float
    municipio: str = ""
    direccion: str = ""
    web: str = ""
    telefono: str = ""
    horario: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def afinidad(self) -> float:
        cocinas = {c.strip().lower() for c in self.cocina.replace(",", ";").split(";") if c.strip()}
        if cocinas & AFINIDAD_ALTA:
            return 1.0
        if cocinas & AFINIDAD_MEDIA:
            return 0.7
        return 0.5


def clasificar(tags) -> tuple[str, float] | None:
    """Tipo interno y peso según la tabla 13.1; None si se excluye."""
    nombre = tags.get("name")
    if not nombre:
        return None
    if tags.get("amenity") == "fast_food" or tags.get("brand") or tags.get("brand:wikidata"):
        return None
    claves = [t.k if hasattr(t, "k") else t for t in tags]  # TagList de osmium o dict
    if any(k.startswith("disused:") for k in claves):
        return None
    amenity, shop, tourism = tags.get("amenity"), tags.get("shop"), tags.get("tourism")
    if amenity == "restaurant":
        return "restaurante", 1.00
    if shop in {"wine", "alcohol"}:
        return "tienda de vinos", 1.00
    if amenity == "bar" and any(p in f"{tags.get('cuisine', '')} {nombre}".lower() for p in PALABRAS_VINO):
        return "bar de vinos", 1.00
    if tourism == "hotel":
        return "hotel", 0.90
    if amenity in {"bar", "pub"}:
        return "bar", 0.60
    if amenity == "cafe":
        return "cafetería", 0.30
    return None


def extraer(pbf: Path) -> list[Establecimiento]:
    import osmium

    out: list[Establecimiento] = []
    filtro = osmium.filter.KeyFilter("amenity", "shop", "tourism")
    for obj in osmium.FileProcessor(str(pbf)).with_locations().with_filter(filtro):
        if obj.is_relation():
            continue
        tags = obj.tags
        cl = clasificar(tags)
        if cl is None:
            continue
        if obj.is_node():
            if not obj.location.valid():
                continue
            lat, lon, oid = obj.location.lat, obj.location.lon, f"n{obj.id}"
        else:
            pts = [(n.lat, n.lon) for n in obj.nodes if n.location.valid()]
            if not pts:
                continue
            lat, lon, oid = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts), f"w{obj.id}"
        calle = tags.get("addr:street", "")
        numero = tags.get("addr:housenumber", "")
        out.append(Establecimiento(
            osm_id=oid, nombre=tags.get("name", ""), tipo=cl[0], peso=cl[1], cocina=tags.get("cuisine", ""), lat=lat, lon=lon,
            municipio=tags.get("addr:city", "") or tags.get("addr:suburb", ""), direccion=f"{calle} {numero}".strip(),
            web=tags.get("website", "") or tags.get("contact:website", ""), telefono=tags.get("phone", "") or tags.get("contact:phone", ""),
            horario=tags.get("opening_hours", ""),
        ))
    return out


# ---------------------------------------------------------------------------
# Rutas tipo y desvío
# ---------------------------------------------------------------------------


def rutas_tipo(session: Session) -> dict[tuple[str, int], list[str]]:
    """(ruta, día) → clientes del plan medio de las últimas 8 semanas, en su orden medio."""
    hoy = config.today()
    desde = hoy - timedelta(weeks=8)
    apariciones: dict[tuple[str, int], dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    n_planes: dict[tuple[str, int], int] = defaultdict(int)
    for plan in session.scalars(select(PlanV3).where(PlanV3.fecha >= desde, PlanV3.fecha < hoy)):
        clave = (plan.ruta_codigo, plan.fecha.weekday())
        n_planes[clave] += 1
        for p in session.scalars(select(ParadaV3).where(ParadaV3.plan_id == plan.id)):
            apariciones[clave][p.cliente_codigo].append(p.orden)
    out = {}
    for clave, por_cliente in apariciones.items():
        minimo = max(1, n_planes[clave] // 2)  # clientes presentes en al menos la mitad de los planes del día
        frecuentes = [(c, float(np.mean(o))) for c, o in por_cliente.items() if len(o) >= minimo]
        out[clave] = [c for c, _ in sorted(frecuentes, key=lambda x: x[1])]
    return out


def puntuar(session: Session, establecimientos: list[Establecimiento], g=None, progreso: bool = False) -> list[dict]:
    g = g or grafo_mod.cargar(grafo_mod.directorio())
    ctx = planes.contexto(session)
    router = planes.router_para(ctx, utils.siguiente_laborable(config.today()))
    csr = router.csr(FRANJA_REFERENCIA)
    csr_t = csr.transpose().tocsr()
    params = utils.all_params(session)
    ajustes = snap.ajustar_varios(g, [(e.lat, e.lon) for e in establecimientos])
    nodo_p = np.array([a.nodo for a in ajustes], dtype=np.int64)
    anillo_p = g.anillo_nodo[nodo_p]
    aparcar_p = np.array([float(params.get(f"aparcar_A{int(a)}", [7, 5, 3, 2][int(a)])) for a in anillo_p])
    mejor = np.full(len(establecimientos), np.inf)
    mejor_ruta: list[str | None] = [None] * len(establecimientos)
    mejor_dia: list[int | None] = [None] * len(establecimientos)
    alg = snap.ajustar(g, *planes.ALGETE).nodo
    tipos = rutas_tipo(session)
    t0 = time.time()
    for (ruta, dia), clientes in sorted(tipos.items()):
        nodos = [alg] + [planes.nodo_de(session, g, session.get(Cliente, c))[0] for c in clientes] + [alg]
        unicos = sorted(set(nodos))
        ida = dijkstra(csr, directed=True, indices=unicos) / 60  # desde cada parada a todos los nodos (min)
        vuelta = dijkstra(csr_t, directed=True, indices=unicos) / 60  # desde todos los nodos a cada parada
        pos = {n: k for k, n in enumerate(unicos)}
        cerca = np.min(ida[:, nodo_p], axis=0) <= MAX_MIN
        desvio = np.full(len(establecimientos), np.inf)
        for a, b in zip(nodos[:-1], nodos[1:], strict=True):
            directo = ida[pos[a], b]
            extra = ida[pos[a], nodo_p] + vuelta[pos[b], nodo_p] - directo
            desvio = np.minimum(desvio, extra)
        desvio = np.maximum(desvio, 0) + aparcar_p + SERVICIO_MIN
        desvio[~cerca] = np.inf
        mejora = desvio < mejor
        mejor[mejora] = desvio[mejora]
        for i in np.nonzero(mejora)[0]:
            mejor_ruta[i], mejor_dia[i] = ruta, dia
        if progreso:
            print(f"  ruta {ruta}, {utils.DIAS[dia]}: {len(clientes)} paradas tipo, {int(cerca.sum())} establecimientos a ≤ {MAX_MIN:.0f} min ({time.time() - t0:.0f} s)", flush=True)
    out = []
    for e, d, r, di in zip(establecimientos, mejor, mejor_ruta, mejor_dia, strict=True):
        if not np.isfinite(d):
            continue
        bonus = 1.1 if (e.web or e.horario) else 1.0
        punt = 100 * e.peso * e.afinidad * (1 / (1 + d / 6)) * bonus
        out.append({"e": e, "desvio": round(float(d), 1), "puntuacion": round(float(punt), 2), "ruta": r, "dia": di})
    out.sort(key=lambda x: -x["puntuacion"])
    return out


def municipio_cercano(lat: float, lon: float) -> str:
    from ..world_v3 import MUNICIPIOS
    from ..logistics.geo import haversine_km

    return min(MUNICIPIOS, key=lambda m: haversine_km(lat, lon, m[2], m[3]))[1]


def guardar(session: Session, puntuados: list[dict]) -> int:
    n = 0
    for x in puntuados:
        e = x["e"]
        p = session.get(Prospecto, e.osm_id)
        if p is None:
            p = Prospecto(osm_id=e.osm_id, estado="nuevo", nota="")
            session.add(p)
        p.nombre, p.tipo, p.cocina = e.nombre[:200], e.tipo, e.cocina[:120]
        p.municipio = (e.municipio or municipio_cercano(e.lat, e.lon))[:120]
        p.direccion, p.lat, p.lon = e.direccion[:255], e.lat, e.lon
        p.web, p.telefono_publico, p.horario = e.web[:255], e.telefono[:64], e.horario[:255]
        p.puntuacion, p.desvio_min, p.ruta_sugerida, p.dia_sugerido = x["puntuacion"], x["desvio"], x["ruta"], x["dia"]
        n += 1
    session.flush()
    return n


def captar(session: Session, pbf: Path | None = None, progreso: bool = True) -> dict:
    pbf = pbf or (config.settings.osm_dir / "madrid-latest.osm.pbf")
    if not pbf.exists():
        raise FileNotFoundError("Falta el mapa: ejecuta «python tasks.py datos-mapa».")
    t0 = time.time()
    est = extraer(pbf)
    if progreso:
        print(f"{len(est)} establecimientos candidatos en el PBF ({time.time() - t0:.0f} s)", flush=True)
    puntuados = puntuar(session, est, progreso=progreso)
    n = guardar(session, puntuados)
    top = [{"nombre": x["e"].nombre, "tipo": x["e"].tipo, "municipio": x["e"].municipio or municipio_cercano(x["e"].lat, x["e"].lon),
            "ruta": x["ruta"], "dia": utils.DIAS[x["dia"]], "desvio_min": x["desvio"], "puntuacion": x["puntuacion"]} for x in puntuados[:10]]
    return {"candidatos": len(est), "prospectos": n, "top10": top, "segundos": round(time.time() - t0, 1), "perfil": perfiles.perfil_activo().version}


def main_cli() -> None:
    db.configure(config.settings.db_url)
    with db.session_scope() as s:
        r = captar(s)
    print(f"Prospectos guardados: {r['prospectos']} de {r['candidatos']} candidatos ({r['segundos']} s). {TEXTO_FIJO}", flush=True)
    for k, t in enumerate(r["top10"], start=1):
        print(f"  {k:2d}. {t['nombre']} ({t['tipo']}, {t['municipio']}) · ruta {t['ruta']} el {t['dia']} · desvío {t['desvio_min']} min · {t['puntuacion']}", flush=True)
