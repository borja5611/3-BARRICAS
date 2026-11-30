"""Optimizador v3 de una ruta y un día (8.2).

- Salida de Algete a `llegada_conductor_algete + minutos_preparacion_carga`.
- Una vuelta. Si Σ cajas > capacidad, se permite **una** recarga en Algete (PyVRP con depósito de recarga y
  `max_reloads=1`; coste `penalizacion_vuelta_extra_eur`) y el panel lo destaca.
- Fin: `almacen` → vuelta a Algete; `ultima_parada` → sin vuelta; `punto` → depósito final en esas coordenadas.
- Ventanas duras para hoteles y urgentes; blandas con 2 €/min para el resto. PyVRP solo admite ventanas
  duras, así que se resuelven dos variantes (todas duras / blandas abiertas) y una búsqueda local final
  evalúa el objetivo exacto (con la penalización por minuto) y se queda con la mejor.
- Servicio = aparcar (por anillo) + descarga (modelo de tiempos de servicio).
- ZBE: con etiqueta B o C, los clientes dentro del polígono ZBE quedan «no servibles con este vehículo».
- Objetivo: km × coste_km + horas × coste_hora_conductor + penalizaciones.
- Matriz dependiente de la hora (6.4) y geometría real por tramo (6.3).
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass, field
from datetime import date

import numpy as np
from pyvrp import Model, PenaltyParams, SolveParams
from pyvrp.stop import MaxRuntime, MultipleCriteria, NoImprovement

from .. import utils
from ..geo import td_matrix
from ..geo.router import Router
from ..traffic import perfil as perfiles
from .schemas import KpisPlan, ParadaPlan, PlanV3Out, TramoPlan

COSTE_UNIDAD = 1e-5  # 1 unidad de coste del modelo = 0,00001 €
PENALIZACION_BLANDA_EUR_MIN = 2.0
PENALIZACION_FIN_JORNADA_EUR_MIN = 50.0
ETIQUETAS_SIN_ZBE = {"B", "C"}
CO2_KG_POR_LITRO = 2.64
RECARGA = -1  # marca de vuelta a Algete en una secuencia


@dataclass
class ParadaIn:
    cliente: str
    nombre: str
    nodo: int
    lat: float
    lon: float
    anillo: int
    cajas: int
    ventana_ini: float  # minutos
    ventana_fin: float
    dura: bool
    aparcar_min: float
    descarga_min: float
    zbe: bool = False
    pedidos: list[int] = field(default_factory=list)
    numeros: list[str] = field(default_factory=list)
    urgente: bool = False

    @property
    def servicio(self) -> float:
        return self.aparcar_min + self.descarga_min


@dataclass
class ConfigRuta:
    ruta: str
    fecha: date
    vehiculo: str
    vehiculo_nombre: str
    etiqueta: str
    capacidad: int
    salida_min: float
    fin_tipo: str  # almacen | ultima_parada | punto
    fin_jornada_min: float
    coste_km: float
    coste_hora: float
    litros_100km: float
    penalizacion_recarga: float
    minutos_recarga: float
    segundos: float = 20.0
    sin_mejora: int = 1500
    semilla: int = 1
    nodo_algete: int = 0
    algete: tuple[float, float] = (40.5970, -3.4970)
    nodo_fin: int | None = None
    fin_punto: tuple[float, float] | None = None
    version_motor: str = "motor"


# ---------------------------------------------------------------------------
# Evaluación exacta de una secuencia
# ---------------------------------------------------------------------------


@dataclass
class Evaluacion:
    coste: float
    factible: bool
    llegadas: dict[int, float]
    inicios: dict[int, float]
    salidas: dict[int, float]
    fin: float
    metros: float
    seg_conduccion: float
    retraso: float
    espera: float
    recarga: bool
    salida_recarga: float | None = None


def evaluar(seq: list[int], paradas: list[ParadaIn], cfg: ConfigRuta, seg: np.ndarray, met: np.ndarray) -> Evaluacion:
    """`seq` usa índices de punto (1..n) y RECARGA; el punto 0 es Algete y n+1 el fin si `punto`."""
    t = cfg.salida_min
    prev = 0
    carga = 0
    factible = True
    metros = seg_cond = retraso = espera = 0.0
    llegadas, inicios, salidas = {}, {}, {}
    recarga = False
    salida_recarga = None
    # Carga de cada vuelta
    vuelta_cajas = [0]
    for i in seq:
        if i == RECARGA:
            vuelta_cajas.append(0)
        else:
            vuelta_cajas[-1] += paradas[i - 1].cajas
    if any(c > cfg.capacidad for c in vuelta_cajas):
        factible = False
    for i in seq:
        if i == RECARGA:
            seg_cond += seg[prev, 0]
            metros += met[prev, 0]
            t += seg[prev, 0] / 60 + cfg.minutos_recarga
            salida_recarga = t
            prev = 0
            recarga = True
            carga = 0
            continue
        p = paradas[i - 1]
        seg_cond += seg[prev, i]
        metros += met[prev, i]
        t += seg[prev, i] / 60
        llegadas[i] = t
        inicio = max(t, p.ventana_ini)
        espera += inicio - t
        if inicio > p.ventana_fin + 1e-6:
            if p.dura:
                factible = False
            retraso += inicio - p.ventana_fin
        inicios[i] = inicio
        t = inicio + p.servicio
        salidas[i] = t
        carga += p.cajas
        prev = i
    n = len(paradas)
    if cfg.fin_tipo == "almacen":
        seg_cond += seg[prev, 0]
        metros += met[prev, 0]
        t += seg[prev, 0] / 60
    elif cfg.fin_tipo == "punto":
        seg_cond += seg[prev, n + 1]
        metros += met[prev, n + 1]
        t += seg[prev, n + 1] / 60
    exceso = max(0.0, t - cfg.fin_jornada_min)
    horas = (t - cfg.salida_min) / 60
    coste = (
        metros / 1000 * cfg.coste_km
        + horas * cfg.coste_hora
        + retraso * PENALIZACION_BLANDA_EUR_MIN
        + exceso * PENALIZACION_FIN_JORNADA_EUR_MIN
        + (cfg.penalizacion_recarga if recarga else 0.0)
    )
    if not factible:
        coste += 1e6
    return Evaluacion(coste, factible, llegadas, inicios, salidas, t, metros, seg_cond, retraso, espera, recarga, salida_recarga)


def busqueda_local(seq: list[int], paradas, cfg, seg, met, max_rondas: int = 30) -> list[int]:
    """Reubicar, intercambiar y 2-opt con el objetivo exacto (primera mejora)."""
    mejor = list(seq)
    coste = evaluar(mejor, paradas, cfg, seg, met).coste
    for _ in range(max_rondas):
        mejorado = False
        n = len(mejor)
        candidatos = []
        for i in range(n):
            for j in range(n):
                if i != j:
                    c = mejor[:i] + mejor[i + 1 :]
                    c.insert(j, mejor[i])
                    candidatos.append(c)
        for i in range(n - 1):
            for j in range(i + 1, n):
                c = list(mejor)
                c[i], c[j] = c[j], c[i]
                candidatos.append(c)
                candidatos.append(mejor[:i] + mejor[i : j + 1][::-1] + mejor[j + 1 :])
        for c in candidatos:
            if c and (c[0] == RECARGA or c[-1] == RECARGA):
                continue
            v = evaluar(c, paradas, cfg, seg, met).coste
            if v < coste - 1e-6:
                mejor, coste, mejorado = c, v, True
                break
        if not mejorado:
            break
    return mejor


# ---------------------------------------------------------------------------
# PyVRP
# ---------------------------------------------------------------------------


def _u(eur: float) -> int:
    return int(round(eur / COSTE_UNIDAD))


def _pyvrp(paradas: list[ParadaIn], cfg: ConfigRuta, seg: np.ndarray, met: np.ndarray, blandas_abiertas: bool, opcionales: bool, segundos: float) -> list[int] | None:
    n = len(paradas)
    m = Model()
    puntos = n + 1 + (1 if cfg.fin_tipo == "punto" else 0)
    locs = [m.add_location(x=i, y=0) for i in range(puntos)]
    loc_rec = m.add_location(x=-1, y=0)
    loc_fin = m.add_location(x=-2, y=0) if cfg.fin_tipo == "ultima_parada" else None
    dep = m.add_depot(locs[0], name="ALG")
    rec = m.add_depot(loc_rec, service_duration=int(cfg.minutos_recarga * 60), name="ALG-recarga")
    if cfg.fin_tipo == "punto":
        fin = m.add_depot(locs[n + 1], name="FIN")
    elif cfg.fin_tipo == "ultima_parada":
        fin = m.add_depot(loc_fin, name="FIN")
    else:
        fin = dep
    total = sum(p.cajas for p in paradas)
    recargas = total > cfg.capacidad
    m.add_vehicle_type(
        num_available=1,
        capacity=[cfg.capacidad],
        start_depot=dep,
        end_depot=fin,
        tw_early=int(cfg.salida_min * 60),
        start_late=int(cfg.salida_min * 60),
        tw_late=int(max(cfg.fin_jornada_min, cfg.salida_min + 60) * 60) if not blandas_abiertas else int(24 * 3600 - 1),
        unit_distance_cost=_u(cfg.coste_km / 1000),
        unit_duration_cost=_u(cfg.coste_hora / 3600),
        reload_depots=[rec] if recargas else [],
        max_reloads=1 if recargas else 0,
        name=cfg.vehiculo,
    )
    for k, p in enumerate(paradas, start=1):
        tw_late = p.ventana_fin if (p.dura or not blandas_abiertas) else 24 * 60 - 1
        m.add_client(
            locs[k],
            delivery=[p.cajas],
            service_duration=int(round(p.servicio * 60)),
            tw_early=int(p.ventana_ini * 60),
            tw_late=int(tw_late * 60),
            prize=_u(500.0) if opcionales else 0,
            required=not opcionales,
            name=p.cliente,
        )
    # Aristas (la recarga está en Algete: mismas filas y columnas que el punto 0)
    def idx(loc_i: int) -> int:
        return 0 if loc_i == puntos else loc_i

    todas = list(range(puntos)) + [puntos]  # el último es la recarga
    for a in todas:
        for b in todas:
            ia, ib = idx(a), idx(b)
            src = locs[a] if a < puntos else loc_rec
            dst = locs[b] if b < puntos else loc_rec
            m.add_edge(src, dst, distance=int(met[ia, ib]), duration=int(seg[ia, ib]))
    if loc_fin is not None:
        for a in todas:
            src = locs[a] if a < puntos else loc_rec
            m.add_edge(src, loc_fin, distance=0, duration=0)
            m.add_edge(loc_fin, src, distance=10**9, duration=10**7)
        m.add_edge(loc_fin, loc_fin, distance=0, duration=0)
    criterio = MultipleCriteria([MaxRuntime(max(0.05, segundos)), NoImprovement(cfg.sin_mejora)])
    params = SolveParams(penalty=PenaltyParams(max_penalty=1e12, solutions_between_updates=50))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        res = m.solve(criterio, seed=cfg.semilla, display=False, params=params)
    if not res.is_feasible():
        return None
    rutas = res.best.routes()
    if not rutas:
        return []
    seq: list[int] = []
    acts = list(rutas[0])
    for k, a in enumerate(acts):
        if a.is_depot():
            if 0 < k < len(acts) - 1:
                seq.append(RECARGA)
            continue
        seq.append(a.idx + 1)
    return seq


def _secuencia_inicial(paradas: list[ParadaIn], cfg: ConfigRuta, seg: np.ndarray) -> list[int]:
    """Vecino más cercano por tiempo, con recarga si hace falta (respaldo si PyVRP no da solución)."""
    pend = set(range(1, len(paradas) + 1))
    seq, actual, carga = [], 0, 0
    while pend:
        j = min(pend, key=lambda x: (seg[actual, x], x))
        if carga + paradas[j - 1].cajas > cfg.capacidad and seq:
            seq.append(RECARGA)
            carga = 0
            actual = 0
            continue
        seq.append(j)
        carga += paradas[j - 1].cajas
        pend.remove(j)
        actual = j
    return seq


def resolver_secuencia(paradas: list[ParadaIn], cfg: ConfigRuta, seg: np.ndarray, met: np.ndarray, segundos: float) -> tuple[list[int], list[int]]:
    """Mejor secuencia (y paradas aplazadas si no caben las obligatorias)."""
    if not paradas:
        return [], []
    candidatas = []
    for blandas in (False, True):
        s = _pyvrp(paradas, cfg, seg, met, blandas, False, segundos / 2)
        if s is not None:
            candidatas.append(s)
    candidatas.append(_secuencia_inicial(paradas, cfg, seg))
    mejor, mejor_c = None, math.inf
    for s in candidatas:
        s2 = busqueda_local(s, paradas, cfg, seg, met)
        ev = evaluar(s2, paradas, cfg, seg, met)
        if ev.coste < mejor_c:
            mejor, mejor_c = s2, ev.coste
    assert mejor is not None
    ev = evaluar(mejor, paradas, cfg, seg, met)
    aplazadas: list[int] = []
    if not ev.factible:
        # Ventanas duras imposibles: se aplazan las paradas que lo impiden (decide la persona)
        s = _pyvrp(paradas, cfg, seg, met, True, True, segundos / 2)
        if s is not None:
            servidas = {i for i in s if i != RECARGA}
            aplazadas = [i for i in range(1, len(paradas) + 1) if i not in servidas]
            mejor = busqueda_local(s, paradas, cfg, seg, met)
    return mejor, aplazadas


# ---------------------------------------------------------------------------
# Plan completo
# ---------------------------------------------------------------------------


def _estado_ventana(inicio: float, p: ParadaIn) -> str:
    if p.ventana_ini <= inicio <= p.ventana_fin:
        return "verde"
    fuera = inicio - p.ventana_fin if inicio > p.ventana_fin else p.ventana_ini - inicio
    return "ambar" if fuera <= 10 else "rojo"


def optimizar(
    paradas_todas: list[ParadaIn],
    cfg: ConfigRuta,
    router: Router,
    perfil_version: str = "trafico-defecto",
    correccion=None,
    geometria: bool = True,
    secuencia_fija: list[str] | None = None,
) -> PlanV3Out:
    """Optimiza la ruta del día; con `secuencia_fija` solo calcula ese orden (comparación 8.3)."""
    avisos: list[str] = []
    no_servibles: list[dict] = []
    paradas = list(paradas_todas)
    if cfg.etiqueta.upper() in ETIQUETAS_SIN_ZBE:
        dentro = [p for p in paradas if p.zbe]
        for p in dentro:
            no_servibles.append({"cliente": p.cliente, "nombre": p.nombre, "cajas": p.cajas, "motivo": f"no servible con este vehículo ({cfg.vehiculo}, etiqueta {cfg.etiqueta}): está en la ZBE", "pedidos": p.pedidos})
        if dentro:
            avisos.append(f"{len(dentro)} clientes en la ZBE no se pueden servir con {cfg.vehiculo_nombre} (etiqueta {cfg.etiqueta}). Propuesta: pasarlos a una furgoneta ECO o CERO (decisión de una persona).")
        paradas = [p for p in paradas if not p.zbe]
    nodos = [cfg.nodo_algete] + [p.nodo for p in paradas]
    if cfg.fin_tipo == "punto":
        nodos.append(cfg.nodo_fin if cfg.nodo_fin is not None else cfg.nodo_algete)
    n_pasadas_max = td_matrix.MAX_PASADAS
    seg_por_pasada = max(0.1, cfg.segundos / n_pasadas_max)
    estado: dict = {}

    def resolver(m, seg):
        if secuencia_fija is not None:
            seq, aplazadas = _secuencia_dada(secuencia_fija, paradas, cfg), []
        else:
            seq, aplazadas = resolver_secuencia(paradas, cfg, seg, m.metros, seg_por_pasada)
        ev = evaluar(seq, paradas, cfg, seg, m.metros)
        estado["seq"], estado["aplazadas"] = seq, aplazadas
        salidas = {0: cfg.salida_min, **ev.salidas}
        llegadas = dict(ev.llegadas)
        return td_matrix.SolucionTD(llegadas, salidas, seq)

    if paradas:
        res = td_matrix.resolver_td(router, nodos, cfg.salida_min, cfg.fecha, resolver, correccion=correccion)
        seg, met = res.segundos, res.matriz.metros
        pasadas = res.pasadas
    else:
        seg = met = np.zeros((len(nodos), len(nodos)))
        estado["seq"], estado["aplazadas"] = [], []
        pasadas = []
    seq, aplazadas_idx = estado["seq"], estado["aplazadas"]
    ev = evaluar(seq, paradas, cfg, seg, met)
    if aplazadas_idx:
        seq_sin = [i for i in seq if i == RECARGA or i not in aplazadas_idx]
        ev = evaluar(seq_sin, paradas, cfg, seg, met)
        seq = seq_sin
    # Orden de carga: por vuelta, inverso al de entrega (lo primero en entregarse, junto a la puerta)
    vueltas: list[list[int]] = [[]]
    for i in seq:
        if i == RECARGA:
            vueltas.append([])
        else:
            vueltas[-1].append(i)
    vueltas = [v for v in vueltas if v]
    orden_carga = [[paradas[i - 1].cliente for i in reversed(v)] for v in vueltas]
    pos_carga = {i: len(v) - k for v in vueltas for k, i in enumerate(v)}
    vuelta_de = {i: nv for nv, v in enumerate(vueltas, start=1) for i in v}
    out_paradas = []
    for orden, i in enumerate([i for i in seq if i != RECARGA], start=1):
        p = paradas[i - 1]
        ini = ev.inicios[i]
        out_paradas.append(ParadaPlan(
            orden=orden, vuelta=vuelta_de[i], cliente=p.cliente, nombre=p.nombre, pedidos=p.pedidos, numeros=p.numeros, cajas=p.cajas,
            lat=p.lat, lon=p.lon, llegada=utils.min_to_hhmm(ev.llegadas[i]), inicio=utils.min_to_hhmm(ini), salida=utils.min_to_hhmm(ev.salidas[i]),
            llegada_min=round(ev.llegadas[i], 1), ventana=f"{utils.min_to_hhmm(p.ventana_ini)}–{utils.min_to_hhmm(p.ventana_fin)}",
            ventana_dura=p.dura, ventana_ok=p.ventana_ini <= ini <= p.ventana_fin + 1e-6, estado_ventana=_estado_ventana(ini, p),
            retraso_min=round(max(0.0, ini - p.ventana_fin), 1), espera_min=round(ini - ev.llegadas[i], 1),
            minutos_aparcar=round(p.aparcar_min, 1), minutos_servicio=round(p.descarga_min, 1), posicion_carga=pos_carga[i], zbe=p.zbe,
        ))
    # Tramos con geometría real
    tramos = []
    codigo = {0: "ALG", **{k: paradas[k - 1].cliente for k in range(1, len(paradas) + 1)}}
    if cfg.fin_tipo == "punto":
        codigo[len(paradas) + 1] = "FIN"
    camino = [0]
    t_sal = {0: cfg.salida_min}
    for i in seq:
        if i == RECARGA:
            camino.append(0)
        else:
            camino.append(i)
    if cfg.fin_tipo == "almacen":
        camino.append(0)
    elif cfg.fin_tipo == "punto":
        camino.append(len(paradas) + 1)
    t = cfg.salida_min
    for k in range(len(camino) - 1):
        a, b = camino[k], camino[k + 1]
        if k > 0:
            t = ev.salidas.get(a, t) if a != 0 else (ev.salida_recarga or t)
        mins = seg[a, b] / 60
        franja = perfiles.franja_de_minuto(t)
        coords, factores = [], []
        if geometria and len(seq):
            c = router.camino(nodos[a], nodos[b], franja)
            coords, factores = c.coords, c.factores
        tramos.append(TramoPlan(desde=codigo[a], hasta=codigo[b], salida=utils.min_to_hhmm(t), llegada=utils.min_to_hhmm(t + mins),
                                minutos=round(mins, 1), km=round(met[a, b] / 1000, 2), franja=franja, coords=coords, factores=factores))
    if ev.recarga:
        avisos.insert(0, "Hace falta volver a Algete: la carga supera la capacidad")
    total_cajas = sum(p.cajas for p in paradas)
    if total_cajas > cfg.capacidad and not ev.recarga:
        avisos.append("La carga supera la capacidad de una vuelta.")
    riesgo = [pp for pp in out_paradas if pp.estado_ventana != "verde"]
    if riesgo:
        avisos.append(f"Ventanas en riesgo: {', '.join(f'{pp.nombre} ({pp.inicio}, ventana {pp.ventana})' for pp in riesgo)}.")
    if ev.fin > cfg.fin_jornada_min + 1e-6:
        avisos.append(f"El reparto termina a las {utils.min_to_hhmm(ev.fin)}, después del límite de {utils.min_to_hhmm(cfg.fin_jornada_min)}.")
    aplazados = [{"cliente": paradas[i - 1].cliente, "nombre": paradas[i - 1].nombre, "cajas": paradas[i - 1].cajas, "pedidos": paradas[i - 1].pedidos,
                  "motivo": "su ventana dura no cabe en la jornada"} for i in aplazadas_idx]
    if aplazados:
        avisos.append(f"No caben {len(aplazados)} paradas con ventana dura: decide una persona.")
    servidas = [pp for pp in out_paradas]
    km = ev.metros / 1000
    litros = km * cfg.litros_100km / 100
    kpis = KpisPlan(
        km=round(km, 1), horas_conduccion=round(ev.seg_conduccion / 3600, 2), horas_totales=round((ev.fin - cfg.salida_min) / 60, 2) if seq else 0.0,
        cajas=sum(pp.cajas for pp in servidas), paradas=len(servidas), litros=round(litros, 1), co2_kg=round(litros * CO2_KG_POR_LITRO, 1),
        coste_eur=round(ev.coste if ev.factible else ev.coste - 1e6, 2) if seq else 0.0,
        pct_ventanas=round(sum(1 for pp in servidas if pp.ventana_ok) / len(servidas), 3) if servidas else None,
        minutos_espera=round(ev.espera, 1), minutos_retraso=round(ev.retraso, 1), fin=utils.min_to_hhmm(ev.fin) if seq else utils.min_to_hhmm(cfg.salida_min),
        recarga=ev.recarga, pasadas=len(pasadas),
    )
    return PlanV3Out(
        fecha=cfg.fecha.isoformat(), ruta=cfg.ruta, vehiculo=cfg.vehiculo, vehiculo_nombre=cfg.vehiculo_nombre, etiqueta=cfg.etiqueta,
        capacidad=cfg.capacidad, salida=utils.min_to_hhmm(cfg.salida_min), fin_tipo=cfg.fin_tipo, version_motor=cfg.version_motor,
        perfil_trafico=perfil_version, grafo=router.g.version, grafo_sintetico=router.g.sintetico, paradas=out_paradas, tramos=tramos,
        kpis=kpis, orden_carga=orden_carga, avisos=avisos, no_servibles=no_servibles, aplazados=aplazados, pasadas=pasadas,
        algete=[float(router.g.lat[cfg.nodo_algete]), float(router.g.lon[cfg.nodo_algete])],
        fin_punto=list(cfg.fin_punto) if cfg.fin_punto else None,
    )


def _secuencia_dada(clientes: list[str], paradas: list[ParadaIn], cfg: ConfigRuta) -> list[int]:
    """Índices en el orden indicado (los que falten, al final) con recarga automática si se llena."""
    por_cliente = {p.cliente: i for i, p in enumerate(paradas, start=1)}
    orden = [por_cliente[c] for c in clientes if c in por_cliente]
    orden += [i for i in range(1, len(paradas) + 1) if i not in orden]
    carga, out = 0, []
    for i in orden:
        if carga + paradas[i - 1].cajas > cfg.capacidad and out:
            out.append(RECARGA)
            carga = 0
        out.append(i)
        carga += paradas[i - 1].cajas
    return out


def evaluar_orden(paradas: list[ParadaIn], cfg: ConfigRuta, router: Router, secuencia_clientes: list[str], perfil_version: str = "trafico-defecto", correccion=None) -> PlanV3Out:
    """Calcula un orden fijo (p. ej. el «de memoria» del conductor) sobre el mismo mapa y tráfico (8.3)."""
    return optimizar(paradas, cfg, router, perfil_version, correccion, secuencia_fija=secuencia_clientes)
