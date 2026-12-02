"""Perfil de tráfico aprendido de los datos abiertos del Ayuntamiento de Madrid (7.3).

Conjuntos (localizados con la API CKAN de `datos.madrid.es`, búsqueda por título):
- «Tráfico. Histórico de datos del tráfico desde 2013»: ZIP mensuales con `id`, `fecha`, `intensidad`,
  `ocupacion`, `carga`, `vmed`… por periodos de 15 min.
- «Tráfico. Ubicación de los puntos de medida del tráfico»: CSV con `tipo_elem`, `id`, `longitud`, `latitud`.

Cada punto se asocia a la arista más cercana a ≤ 30 m con grupo compatible (`M30` → vía rápida; `URB` →
principal o local). Factor por punto y franja: si `vmed` > 0, p50(vmed) / p95(vmed) del punto; si no,
máx(0,35; 1 − 0,0065 × mediana de `carga`) (**supuesto de conversión**). Se agregan por (grupo, anillo,
tipo de día, franja) con la mediana ponderada por nº de muestras; sin datos se mantiene el perfil por
defecto. Si algo falla (catálogo, formato), se registra el motivo y se sigue con el perfil por defecto.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import numpy as np

from .. import config
from . import perfil as perfiles

API = "https://datos.madrid.es/api/3/action/package_search"
TITULO_HISTORICO = "Tráfico. Histórico de datos del tráfico desde 2013"
TITULO_PUNTOS = "Tráfico. Ubicación de los puntos de medida del tráfico"
ATRIBUCION = "Datos de tráfico: Ayuntamiento de Madrid, portal de datos abiertos"
MAX_DIST_M = 30.0
RE_MES = re.compile(r"(\d{2})-(\d{4})\.zip$", re.IGNORECASE)
# v4 (11.13): nombres antiguos del catálogo. Patrones reconocidos (mes y año en cualquier orden, separados o
# no, o el mes escrito): «10-2026.zip», «2026-10.zip», «202610.zip», «10_2026.zip», «octubre-2018.zip»,
# «OCT_2018.zip», «2018_octubre.zip». Lo que no encaja se anota como «no reconocido» en el registro.
MESES_TEXTO = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
               "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
               "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6, "jul": 7, "ago": 8, "sep": 9, "oct": 10, "nov": 11, "dic": 12}
PATRONES_MES = [
    (re.compile(r"(?<!\d)(\d{1,2})[-_.](\d{4})(?!\d)"), "mm_aaaa"),
    (re.compile(r"(?<!\d)(\d{4})[-_.](\d{1,2})(?!\d)"), "aaaa_mm"),
    (re.compile(r"(?<!\d)(20\d{2})(\d{2})(?!\d)"), "aaaamm"),
    (re.compile(r"([a-záéíóú]+)[-_ .]?(\d{4})", re.IGNORECASE), "texto_aaaa"),
    (re.compile(r"(\d{4})[-_ .]{0,3}([a-záéíóú]+)", re.IGNORECASE), "aaaa_texto"),
]


def mes_de_nombre(nombre: str) -> str | None:
    """«AAAAMM» a partir del nombre de un fichero del catálogo; None si no se reconoce."""
    base = nombre.rsplit("/", 1)[-1]
    base = re.sub(r"\.(zip|csv)$", "", base, flags=re.IGNORECASE)
    for rx, tipo in PATRONES_MES:
        for m in rx.finditer(base):
            a, b = m.group(1), m.group(2)
            try:
                if tipo == "mm_aaaa":
                    mes, ano = int(a), int(b)
                elif tipo in ("aaaa_mm", "aaaamm"):
                    ano, mes = int(a), int(b)
                elif tipo == "texto_aaaa":
                    mes, ano = MESES_TEXTO.get(a.lower()), int(b)
                else:
                    ano, mes = int(a), MESES_TEXTO.get(b.lower())
            except ValueError:
                continue
            if mes and 1 <= mes <= 12 and 2000 <= ano <= 2100:
                return f"{ano}{mes:02d}"
    return None


def dir_descargas() -> Path:
    return perfiles.dir_trafico() / "descargas"


def _registro(mensaje: str) -> None:
    perfiles.dir_trafico().mkdir(parents=True, exist_ok=True)
    with (perfiles.dir_trafico() / "registro.txt").open("a", encoding="utf-8") as fh:
        fh.write(f"{datetime.now().isoformat(timespec='seconds')} {mensaje}\n")
    print(mensaje, flush=True)


# ---------------------------------------------------------------------------
# Catálogo
# ---------------------------------------------------------------------------


def _buscar(titulo: str) -> dict:
    from .. import descargas

    j = descargas.obtener_json(API, {"q": titulo, "rows": 10})
    resultados = j.get("result", {}).get("results", [])
    for r in resultados:
        if r.get("title", "").strip().lower() == titulo.lower():
            return r
    if resultados:
        return resultados[0]
    raise LookupError(f"No se encuentra el conjunto «{titulo}» en el catálogo")


def recursos_mensuales() -> list[tuple[str, str]]:
    """[(«AAAAMM», url)] de los ZIP mensuales, del más antiguo al más reciente."""
    paquete = _buscar(TITULO_HISTORICO)
    out = []
    no_reconocidos = []
    for res in paquete.get("resources", []):
        url = res.get("url") or ""
        if (res.get("format") or "").upper() != "ZIP" and not url.lower().endswith(".zip"):
            continue
        # Los ZIP antiguos (208627-N-…zip) no llevan la fecha en la URL, sino en la descripción («… Diciembre 2022»).
        mes = mes_de_nombre(url) or mes_de_nombre(res.get("description") or "") or mes_de_nombre(res.get("name") or "")
        if mes:
            out.append((mes, url))
        else:
            no_reconocidos.append(url.rsplit("/", 1)[-1])
    if no_reconocidos:
        _registro(f"Tráfico Madrid: {len(no_reconocidos)} ficheros no reconocidos: {', '.join(no_reconocidos[:20])}")
    return sorted(set(out))


def url_puntos() -> str:
    paquete = _buscar(TITULO_PUNTOS)
    csvs = [r for r in paquete.get("resources", []) if (r.get("format") or "").upper() == "CSV" and "ubicacion" in (r.get("url") or "")]
    if not csvs:
        raise LookupError("El conjunto de ubicaciones no tiene CSV")

    def clave(r):
        m = re.search(r"(\d{2})-(\d{4})\.csv", r["url"])
        return (m.group(2), m.group(1)) if m else ("0", "0")

    return sorted(csvs, key=clave)[-1]["url"]


# ---------------------------------------------------------------------------
# Lectura de ficheros
# ---------------------------------------------------------------------------


def _decodificar(b: bytes) -> str:
    for enc in ("utf-8-sig", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("latin-1", errors="replace")


@dataclass
class Punto:
    id: int
    tipo: str  # URB | M30
    lat: float
    lon: float


def leer_puntos(texto: str) -> list[Punto]:
    lector = csv.DictReader(io.StringIO(texto), delimiter=";")
    out = []
    for r in lector:
        try:
            out.append(Punto(int(r["id"]), (r.get("tipo_elem") or "").strip().upper(), float(r["latitud"]), float(r["longitud"])))
        except (KeyError, ValueError, TypeError):
            continue
    return out


def _franja_y_tipo(fechas: list[str]) -> tuple[np.ndarray, np.ndarray]:
    franja = np.zeros(len(fechas), dtype=np.int16)
    tipo = np.zeros(len(fechas), dtype=np.int8)
    cache_tipo: dict[str, int] = {}
    for i, f in enumerate(fechas):
        dia = f[:10]
        t = cache_tipo.get(dia)
        if t is None:
            t = perfiles.TIPOS_DIA.index(perfiles.tipo_dia(date.fromisoformat(dia)))
            cache_tipo[dia] = t
        tipo[i] = t
        hh, mm = int(f[11:13]), int(f[14:16])
        franja[i] = (hh * 60 + mm) // 15
    return franja, tipo


def resumir_csv_mensual(texto_o_lineas, puntos_validos: set[int] | None = None) -> dict[str, np.ndarray]:
    """Mediana de `vmed` y `carga` por (punto, tipo de día, franja) y p95 de `vmed` por punto."""
    lector = csv.reader(texto_o_lineas if not isinstance(texto_o_lineas, str) else io.StringIO(texto_o_lineas), delimiter=";")
    cab = [c.strip().strip('"').lower() for c in next(lector)]
    i_id, i_fecha, i_carga, i_vmed = cab.index("id"), cab.index("fecha"), cab.index("carga"), cab.index("vmed")
    i_err = cab.index("error") if "error" in cab else None
    ids, fechas, carga, vmed = [], [], [], []
    for fila in lector:
        if len(fila) <= max(i_id, i_fecha, i_carga, i_vmed):
            continue
        if i_err is not None and fila[i_err].strip().strip('"').upper() not in {"N", ""}:
            continue
        try:
            pid = int(fila[i_id])
        except ValueError:
            continue
        if puntos_validos is not None and pid not in puntos_validos:
            continue
        ids.append(pid)
        fechas.append(fila[i_fecha].strip().strip('"'))
        try:
            carga.append(float(fila[i_carga] or 0))
            vmed.append(float(fila[i_vmed] or 0))
        except ValueError:
            carga.append(np.nan)
            vmed.append(np.nan)
    ids_a = np.asarray(ids, dtype=np.int64)
    franja, tipo = _franja_y_tipo(fechas)
    carga_a = np.asarray(carga, dtype=np.float32)
    vmed_a = np.asarray(vmed, dtype=np.float32)
    ok = np.isfinite(carga_a) & np.isfinite(vmed_a)
    ids_a, franja, tipo, carga_a, vmed_a = ids_a[ok], franja[ok], tipo[ok], carga_a[ok], vmed_a[ok]
    upuntos, pidx = np.unique(ids_a, return_inverse=True)
    clave = (pidx.astype(np.int64) * 3 + tipo) * perfiles.N_FRANJAS + franja
    med_carga, ucl, cnt = _mediana_por_grupo(clave, carga_a)
    med_vmed, _, _ = _mediana_por_grupo(clave, vmed_a)
    p95 = np.zeros(len(upuntos))
    orden = np.lexsort((vmed_a, pidx))
    v_ord, p_ord = vmed_a[orden], pidx[orden]
    limites = np.searchsorted(p_ord, np.arange(len(upuntos) + 1))
    for k in range(len(upuntos)):
        seg = v_ord[limites[k] : limites[k + 1]]
        seg = seg[seg > 0]
        p95[k] = float(np.percentile(seg, 95)) if len(seg) else 0.0
    return {
        "puntos": upuntos,
        "clave": ucl,
        "mediana_carga": med_carga,
        "mediana_vmed": med_vmed,
        "muestras": cnt,
        "p95_vmed": p95,
    }


def _mediana_por_grupo(clave: np.ndarray, valores: np.ndarray):
    orden = np.lexsort((valores, clave))
    c, v = clave[orden], valores[orden]
    ucl, inicio, cnt = np.unique(c, return_index=True, return_counts=True)
    bajo = inicio + (cnt - 1) // 2
    alto = inicio + cnt // 2
    return (v[bajo] + v[alto]) / 2, ucl, cnt


def factores_puntos(res: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Factor por (punto, tipo, franja) según 7.3."""
    nf = perfiles.N_FRANJAS
    pidx = res["clave"] // (3 * nf)
    con_vmed = res["p95_vmed"][pidx] > 0
    f_vmed = np.where(con_vmed, res["mediana_vmed"] / np.maximum(res["p95_vmed"][pidx], 1e-6), 0)
    f_carga = np.maximum(0.35, 1 - 0.0065 * res["mediana_carga"])
    f = np.where(con_vmed & (res["mediana_vmed"] > 0), f_vmed, f_carga)
    return {**res, "factor": np.clip(f, 0.05, 1.0)}


# ---------------------------------------------------------------------------
# Puntos → aristas
# ---------------------------------------------------------------------------


def asociar_puntos(g, puntos: list[Punto]) -> dict[int, tuple[int, int]]:
    """{id punto: (grupo, anillo)} de la arista compatible más cercana a ≤ 30 m."""
    from scipy.spatial import cKDTree

    from ..geo.snap import proyectar

    n_pos = len(g.geo_lat)
    largo = (g.geo_fin - g.geo_ini + 1).astype(np.int64)
    arista_de_pos = np.full(n_pos, -1, dtype=np.int64)
    arista_de_pos[np.repeat(g.geo_ini, largo) + (np.arange(largo.sum()) - np.repeat(np.cumsum(largo) - largo, largo))] = np.repeat(np.arange(len(largo)), largo)
    x, y = proyectar(g.geo_lat, g.geo_lon)
    arbol = cKDTree(np.column_stack([x, y]))
    out: dict[int, tuple[int, int]] = {}
    for p in puntos:
        px, py = proyectar(p.lat, p.lon)
        px, py = float(px), float(py)
        cand = arbol.query_ball_point([px, py], 250.0)
        mejor = (MAX_DIST_M + 1, None)
        for e in {int(arista_de_pos[c]) for c in cand if arista_de_pos[c] >= 0}:
            grupo = int(g.grupo[e])
            if p.tipo == "M30" and grupo != 0:
                continue
            if p.tipo != "M30" and grupo == 0:
                continue
            a, b = int(g.geo_ini[e]), int(g.geo_fin[e])
            xs, ys = x[a : b + 1], y[a : b + 1]
            d = _dist_polilinea(px, py, xs, ys)
            if d < mejor[0]:
                mejor = (d, e)
        if mejor[1] is not None and mejor[0] <= MAX_DIST_M:
            e = mejor[1]
            out[p.id] = (int(g.grupo[e]), int(g.anillo[e]))
    return out


def _dist_polilinea(px: float, py: float, xs: np.ndarray, ys: np.ndarray) -> float:
    if len(xs) == 1:
        return float(np.hypot(px - xs[0], py - ys[0]))
    ax, ay, bx, by = xs[:-1], ys[:-1], xs[1:], ys[1:]
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    t = np.clip(((px - ax) * dx + (py - ay) * dy) / np.where(l2 == 0, 1, l2), 0, 1)
    return float(np.min(np.hypot(px - (ax + t * dx), py - (ay + t * dy))))


# ---------------------------------------------------------------------------
# Agregación en perfil
# ---------------------------------------------------------------------------


def _mediana_ponderada(valores: np.ndarray, pesos: np.ndarray) -> float:
    orden = np.argsort(valores)
    v, w = valores[orden], pesos[orden]
    acum = np.cumsum(w)
    return float(v[np.searchsorted(acum, acum[-1] / 2)])


def construir_perfil(resumenes: list[dict[str, np.ndarray]], asociacion: dict[int, tuple[int, int]], etiqueta_mes: str) -> perfiles.Perfil:
    base = perfiles.perfil_defecto()
    f = base.factores.copy()
    muestras = np.zeros_like(f, dtype=np.int64)
    nf = perfiles.N_FRANJAS
    celdas: dict[tuple[int, int, int, int], tuple[list[float], list[float]]] = {}
    usados: set[int] = set()
    for res in resumenes:
        res = factores_puntos(res)
        pidx = res["clave"] // (3 * nf)
        tipo = (res["clave"] // nf) % 3
        franja = res["clave"] % nf
        ids = res["puntos"][pidx]
        for pid, t, fr, val, n in zip(ids.tolist(), tipo.tolist(), franja.tolist(), res["factor"].tolist(), res["muestras"].tolist(), strict=True):
            ga = asociacion.get(pid)
            if ga is None:
                continue
            usados.add(pid)
            vals, pesos = celdas.setdefault((t, ga[0], ga[1], fr), ([], []))
            vals.append(val)
            pesos.append(n)
    for (t, gr, an, fr), (vals, pesos) in celdas.items():
        f[t, gr, an, fr] = _mediana_ponderada(np.asarray(vals), np.asarray(pesos, dtype=float))
        muestras[t, gr, an, fr] = int(sum(pesos))
    return perfiles.Perfil(
        version=f"trafico-madrid-{etiqueta_mes}",
        factores=f,
        fuente="Datos abiertos del Ayuntamiento de Madrid (vmed p50/p95; carga con supuesto de conversión 1 − 0,0065 × carga, mínimo 0,35)",
        atribucion=ATRIBUCION,
        muestras=muestras,
        puntos=len(usados),
        extra={"meses": etiqueta_mes},
    )


# ---------------------------------------------------------------------------
# Comando `datos-trafico`
# ---------------------------------------------------------------------------


def _resumen_mes(mes: str, url: str, puntos_validos: set[int]) -> dict[str, np.ndarray] | None:
    from .. import descargas

    d = dir_descargas()
    npz = d / f"resumen_{mes}.npz"
    if npz.exists():
        z = np.load(npz)
        return {k: z[k] for k in z.files}
    zip_path = d / f"{mes}.zip"
    if not zip_path.exists():
        print(f"Descargando tráfico {mes}…", flush=True)
        descargas.descargar(url, zip_path)
    with zipfile.ZipFile(zip_path) as zf:
        nombres = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if not nombres:
            raise ValueError(f"El ZIP {mes} no contiene CSV")
        with zf.open(nombres[0]) as fh:
            texto = io.TextIOWrapper(fh, encoding="latin-1", newline="")
            res = resumir_csv_mensual(texto, puntos_validos)
    np.savez_compressed(npz, **res)
    zip_path.unlink()  # el resumen basta; el ZIP original se puede volver a descargar
    return res


def datos_trafico(meses: int = 12) -> dict:
    """Descarga los últimos `meses` meses y construye `perfil_madrid_<AAAAMM>.json` (o sigue con el defecto)."""
    from .. import descargas
    from ..geo import grafo as grafo_mod

    d = dir_descargas()
    d.mkdir(parents=True, exist_ok=True)
    perfiles.guardar_defecto()
    try:
        recursos = recursos_mensuales()[-meses:]
        if not recursos:
            raise LookupError("El catálogo no lista ficheros mensuales")
        texto_puntos = _decodificar(descargas.obtener_bytes(url_puntos()))
        puntos = leer_puntos(texto_puntos)
        if not puntos:
            raise ValueError("El fichero de ubicaciones no tiene el formato esperado")
        g = grafo_mod.cargar()
        asociacion = asociar_puntos(g, puntos)
        _registro(f"Tráfico Madrid: {len(puntos)} puntos de medida, {len(asociacion)} asociados a aristas a ≤ 30 m")
        resumenes = []
        for mes, url in recursos:
            try:
                r = _resumen_mes(mes, url, set(asociacion))
                if r is not None:
                    resumenes.append(r)
            except Exception as exc:  # noqa: BLE001 - un mes con formato distinto no para el resto
                _registro(f"Tráfico Madrid: mes {mes} omitido ({exc})")
        if not resumenes:
            raise ValueError("Ningún mes se ha podido procesar")
        etiqueta = recursos[-1][0]
        perfil = construir_perfil(resumenes, asociacion, etiqueta)
        path = perfiles.guardar_versionado(perfil, etiqueta)  # nunca sobrescribe ni cambia al campeón (11.14)
        info = {"perfil": path.name, "puntos": perfil.puntos, "celdas_con_datos": perfil.celdas_con_datos(), "meses": [m for m, _ in recursos]}
        _registro(f"Perfil Madrid guardado: {json.dumps(info, ensure_ascii=False)}")
        return info
    except Exception as exc:  # noqa: BLE001 - no es de alto riesgo: se sigue con el perfil por defecto
        _registro(f"Tráfico Madrid no disponible ({exc}); se mantiene el perfil por defecto")
        return {"perfil": "perfil_defecto.json", "error": str(exc)}


def meses_descargados() -> list[str]:
    d = dir_descargas()
    return sorted(p.stem.removeprefix("resumen_") for p in d.glob("resumen_*.npz")) if d.exists() else []


__all__ = ["datos_trafico", "construir_perfil", "resumir_csv_mensual", "asociar_puntos", "leer_puntos", "config"]
