"""Simulación de semanas de reparto para evaluar calendarios (E4), parámetros del optimizador (E5) y versiones (E6).

- Una matriz base (Algete + todos los clientes) con el tráfico de las 09:00 y la corrección de tramos si la hay.
- Números aleatorios comunes: para cada semana simulada, día y cliente se sortean de antemano «pide o no» y
  «cuántas cajas»; un calendario solo decide qué clientes tienen reparto ese día. Así dos calendarios se
  comparan con la misma demanda.
- Cada día y ruta se resuelve con el optimizador v3 (PyVRP + búsqueda local). Los días ya resueltos se
  memorizan por su conjunto de paradas: un movimiento del recocido solo recalcula los días que cambian.
"""

from __future__ import annotations

from concurrent.futures import Executor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from ..routing_v3 import optimizer

PENALIZACION_FUERA_RANGO_EUR_CAJA = 10.0  # supuesto (parámetro penal_caja_fuera_rango_eur): solo guía la búsqueda
COSTE_CAMBIO_CLIENTE_EUR = 0.5  # 11.3: para no marear a los clientes (solo guía la búsqueda)


@dataclass
class Base:
    clientes: list[str]
    idx: dict[str, int]  # cliente → índice en la matriz (0 = Algete)
    seg: np.ndarray
    met: np.ndarray
    info: dict[str, dict]  # cliente → {nombre, ventana_ini, ventana_fin, dura, aparcar, descarga_por_caja, base_descarga, zbe, ruta}
    rutas: dict[str, dict]  # ruta → {vehiculo, etiqueta, capacidad}
    cfg: dict  # parámetros comunes de ConfigRuta
    rango: tuple[int, int] = (30, 35)

    @property
    def firma(self) -> str:
        """Huella de la matriz (cambia con el perfil de tráfico y la corrección): parte de la clave de la caché."""
        import hashlib

        if not hasattr(self, "_firma"):
            h = hashlib.sha256()
            h.update(np.round(self.seg, 1).tobytes())
            h.update(np.round(self.met, 0).tobytes())
            h.update(repr(sorted((c, i["ruta"], i["ventana_ini"], i["ventana_fin"]) for c, i in self.info.items())).encode())
            object.__setattr__(self, "_firma", h.hexdigest()[:16])
        return self._firma


@dataclass
class Demanda:
    """Sorteos por (semana, día, cliente): u ∈ [0,1) y cajas. Con `veces` (demanda histórica real), cada
    cliente se sirve como mucho `veces[semana, cliente]` días de su calendario esa semana."""

    u: np.ndarray  # semanas × 5 × clientes
    cajas: np.ndarray
    prob: dict[str, float]
    veces: np.ndarray | None = None  # semanas × clientes
    etiqueta: str = ""

    @classmethod
    def sortear(cls, clientes: list[str], prob: dict[str, float], media: dict[str, float], semanas: int, semilla: int) -> Demanda:
        rng = np.random.default_rng(semilla)
        u = rng.random((semanas, 5, len(clientes)))
        lam = np.array([max(0.5, media.get(c, 3.0) - 1) for c in clientes])
        cajas = 1 + rng.poisson(lam, size=(semanas, 5, len(clientes)))
        return cls(u, np.minimum(cajas, 12), prob, etiqueta=f"semilla {semilla}")

    @classmethod
    def historica(cls, clientes: list[str], pedidos: dict, lunes: list) -> Demanda:
        """Semanas reales: `pedidos[fecha][cliente] = cajas`. Mismos pedidos para cualquier calendario."""
        from datetime import timedelta

        n = len(lunes)
        u = np.ones((n, 5, len(clientes)))
        cajas = np.ones((n, 5, len(clientes)), dtype=int)
        veces = np.zeros((n, len(clientes)), dtype=int)
        for w, l0 in enumerate(lunes):
            for k, c in enumerate(clientes):
                cs = [pedidos.get(l0 + timedelta(days=d), {}).get(c, 0) for d in range(5)]
                cs = [x for x in cs if x > 0]
                if cs:
                    veces[w, k] = len(cs)
                    u[w, :, k] = 0.0
                    cajas[w, :, k] = int(round(sum(cs) / len(cs)))
        return cls(u, np.minimum(cajas, 12), {c: 0.5 for c in clientes}, veces, etiqueta="semanas históricas")


def _resolver_dia(args) -> dict:
    """Trabajo independiente (picklable): resuelve una ruta y un día de la simulación."""
    paradas, cfg_dict, sub_seg, sub_met, segundos, semilla = args
    cfg = optimizer.ConfigRuta(**{**cfg_dict, "semilla": semilla})
    seq, aplazadas = optimizer.resolver_secuencia(paradas, cfg, sub_seg, sub_met, segundos)
    ev = optimizer.evaluar(seq, paradas, cfg, sub_seg, sub_met)
    incumplidas = sum(1 for k, p in enumerate(paradas, start=1) if k in ev.inicios and ev.inicios[k] > p.ventana_fin + 1e-6)
    return {
        "coste": ev.coste if ev.factible else ev.coste - 1e6 + 200 * len(aplazadas),
        "km": ev.metros / 1000,
        "horas": (ev.fin - cfg.salida_min) / 60,
        "incumplidas": incumplidas + len(aplazadas),
        "cajas": sum(p.cajas for p in paradas),
    }


@dataclass
class Evaluador:
    base: Base
    demanda: Demanda
    segundos: float
    semilla: int = 1
    nucleos: int = 1
    executor: Executor | None = None  # grupo de procesos compartido durante el ciclo
    sin_mejora: int | None = None  # parada sin mejora de PyVRP (None: la de la base)
    penal_caja: float = PENALIZACION_FUERA_RANGO_EUR_CAJA
    cache: object | None = None  # CacheDias persistente (11.4)
    memo: dict = field(default_factory=dict)
    resueltos: int = 0

    @property
    def _sin_mejora(self) -> int:
        return int(self.sin_mejora if self.sin_mejora is not None else self.base.cfg.get("sin_mejora", 500))

    def _trabajos(self, calendario: dict[str, list[int]]):
        b = self.base
        trabajos = {}
        n_sem = self.demanda.u.shape[0]
        veces = self.demanda.veces
        for w in range(n_sem):
            servidos: dict[int, int] = {}
            for d in range(5):
                for ruta, rinfo in b.rutas.items():
                    paradas = []
                    for k, c in enumerate(b.clientes):
                        info = b.info[c]
                        if info["ruta"] != ruta or d not in calendario.get(c, []):
                            continue
                        if info["zbe"] and rinfo["etiqueta"].upper() in optimizer.ETIQUETAS_SIN_ZBE:
                            continue
                        if self.demanda.u[w, d, k] >= self.demanda.prob.get(c, 0.85):
                            continue
                        if veces is not None:
                            if servidos.get(k, 0) >= veces[w, k]:
                                continue
                            servidos[k] = servidos.get(k, 0) + 1
                        cajas = int(self.demanda.cajas[w, d, k])
                        paradas.append((c, cajas))
                    clave = (ruta, d, tuple(paradas), self.segundos, self.semilla, self._sin_mejora)
                    trabajos[(w, d, ruta)] = clave
        return trabajos

    def _args(self, clave):
        ruta, d, paradas, segundos, semilla, sin_mejora = clave
        b = self.base
        idxs = [0] + [b.idx[c] for c, _ in paradas]
        sub_seg = b.seg[np.ix_(idxs, idxs)]
        sub_met = b.met[np.ix_(idxs, idxs)]
        ps = []
        for k, (c, cajas) in enumerate(paradas, start=1):
            i = b.info[c]
            ps.append(optimizer.ParadaIn(cliente=c, nombre=i["nombre"], nodo=k, lat=0.0, lon=0.0, anillo=i["anillo"], cajas=cajas,
                                         ventana_ini=i["ventana_ini"], ventana_fin=i["ventana_fin"], dura=i["dura"],
                                         aparcar_min=i["aparcar"], descarga_min=i["base_descarga"] + 0.6 * cajas))
        rinfo = b.rutas[ruta]
        cfg = {**b.cfg, "ruta": ruta, "vehiculo": rinfo["vehiculo"], "vehiculo_nombre": rinfo["vehiculo"], "etiqueta": rinfo["etiqueta"],
               "capacidad": rinfo["capacidad"], "sin_mejora": int(sin_mejora)}
        return (ps, cfg, sub_seg, sub_met, segundos, semilla)

    def _hash(self, k) -> str:
        from .cache_dias import clave as clave_cache

        ruta, d, paradas, segundos, semilla, sin_mejora = k
        return clave_cache(ruta, d, paradas, self.base.firma, segundos, sin_mejora, semilla)

    def evaluar(self, calendario: dict[str, list[int]], actual: dict[str, list[int]] | None = None) -> dict:
        trabajos = self._trabajos(calendario)
        pendientes = sorted({k for k in trabajos.values() if k not in self.memo and k[2]}, key=str)
        if pendientes and self.cache is not None:
            hashes = {k: self._hash(k) for k in pendientes}
            encontrados = self.cache.obtener(list(hashes.values()))
            for k, h in hashes.items():
                if h in encontrados:
                    self.memo[k] = encontrados[h]
            pendientes = [k for k in pendientes if k not in self.memo]
        if pendientes:
            args = [self._args(k) for k in pendientes]
            resultados = None
            if self.executor is not None and len(args) > 1:
                try:
                    resultados = list(self.executor.map(_resolver_dia, args, chunksize=max(1, len(args) // (4 * max(1, self.nucleos)))))
                except BrokenProcessPool:
                    self.executor = None  # sin memoria para los procesos: se sigue en secuencia
            if resultados is None:
                resultados = [_resolver_dia(a) for a in args]
            for k, r in zip(pendientes, resultados, strict=True):
                self.memo[k] = r
            if self.cache is not None:
                self.cache.guardar({self._hash(k): r for k, r in zip(pendientes, resultados, strict=True)})
            self.resueltos += len(pendientes)
        vacio = {"coste": 0.0, "km": 0.0, "horas": 0.0, "incumplidas": 0, "cajas": 0}
        n_sem = self.demanda.u.shape[0]
        tot = {"coste": 0.0, "km": 0.0, "horas": 0.0, "incumplidas": 0, "fuera_rango": 0}
        lo, hi = self.base.rango
        por_dia: dict[tuple, dict] = {}
        por_ruta_dia: dict[tuple, dict] = {}
        for (w, d, ruta), clave in trabajos.items():
            r = self.memo.get(clave, vacio) if clave[2] else vacio
            tot["coste"] += r["coste"]
            tot["km"] += r["km"]
            tot["horas"] += r["horas"]
            tot["incumplidas"] += r["incumplidas"]
            fuera = max(0, lo - r["cajas"]) + max(0, r["cajas"] - hi)
            tot["fuera_rango"] += fuera
            pd = por_dia.setdefault((w, d), {"coste": 0.0, "km": 0.0, "incumplidas": 0, "horas": 0.0})
            pd["coste"] += r["coste"]
            pd["km"] += r["km"]
            pd["incumplidas"] += r["incumplidas"]
            pd["horas"] += r["horas"]
            if clave[2]:
                por_ruta_dia[(w, d, ruta)] = {"coste": r["coste"], "km": r["km"], "horas": r["horas"], "incumplidas": r["incumplidas"]}
        cambios = sum(1 for c in calendario if actual is not None and sorted(calendario[c]) != sorted(actual.get(c, [])))
        semanal = {k: v / n_sem for k, v in tot.items()}
        semanal["coste_operativo"] = semanal["coste"]
        semanal["penalizacion_rango"] = semanal["fuera_rango"] * self.penal_caja
        semanal["cambios"] = cambios
        semanal["penalizacion"] = semanal["penalizacion_rango"] + cambios * COSTE_CAMBIO_CLIENTE_EUR
        semanal["objetivo"] = semanal["coste_operativo"] + semanal["penalizacion"]  # solo guía la búsqueda (11.5)
        semanal["por_dia"] = [por_dia[k] for k in sorted(por_dia)]
        semanal["por_ruta_dia"] = por_ruta_dia
        return semanal


def cambios_entre(calendario: dict[str, list[int]], actual: dict[str, list[int]]) -> list[str]:
    return sorted(c for c in calendario if sorted(calendario[c]) != sorted(actual.get(c, [])))


def vecino(calendario: dict[str, list[int]], rng: np.random.Generator, rutas: dict[str, str]) -> tuple[dict[str, list[int]], str]:
    """Movimientos de E4: cambiar día, intercambiar días de dos clientes, mover a día contiguo."""
    cal = {c: list(d) for c, d in calendario.items()}
    clientes = sorted(cal)
    tipo = ["cambiar", "intercambiar", "contiguo"][int(rng.integers(3))]
    c = clientes[int(rng.integers(len(clientes)))]
    if tipo == "intercambiar":
        mismos = [x for x in clientes if x != c and rutas.get(x) == rutas.get(c) and len(cal[x]) == len(cal[c]) and cal[x] != cal[c]]
        if mismos:
            otro = mismos[int(rng.integers(len(mismos)))]
            cal[c], cal[otro] = cal[otro], cal[c]
            return cal, f"intercambiar {c}↔{otro}"
        tipo = "cambiar"
    k = int(rng.integers(len(cal[c])))
    actual = cal[c][k]
    if tipo == "contiguo":
        nuevo = actual + (1 if rng.random() < 0.5 else -1)
        nuevo = min(4, max(0, nuevo))
    else:
        nuevo = int(rng.integers(5))
    if nuevo in cal[c]:
        return cal, "sin cambio"
    cal[c][k] = nuevo
    cal[c].sort()
    return cal, f"{tipo} {c}: {actual}→{nuevo}"


__all__ = ["Base", "Demanda", "Evaluador", "vecino", "cambios_entre", "date"]
