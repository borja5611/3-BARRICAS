"""Motor de rutas CVRPTW (10.3–10.5) con PyVRP.

- Matriz dependiente de la franja en dos pasadas (10.1).
- Capacidad por vuelta, ventanas de llegada, jornada del vehículo, tiempo de servicio predicho.
- ZBE: vehículos con etiqueta B o C usan un perfil con distancia 10⁹ hacia clientes de zona `zbe_centro`.
- Horario DUM: aviso (no restricción) si una parada urbana queda después de las 14:00.
- Varias vueltas: recargas nativas de PyVRP (`reload_depots`, `max_reloads=1`) con `minutos_carga_deposito`.
- Opcionales con premio = `penalizacion_aplazado`; obligatorios: hoteles, ≥ 8 cajas y urgentes.
- Objetivo: km × coste_km + horas × coste_hora_conductor + premios perdidos + coste fijo por vehículo usado.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field

from pyvrp import Model, PenaltyParams, SolveParams
from pyvrp.stop import MaxRuntime, MultipleCriteria, NoImprovement

from .. import config, utils
from . import geo, traffic

MOTOR = "PyVRP con recargas nativas (reload_depots, max_reloads=1)"
COSTE_UNIDAD = 1e-5  # 1 unidad de coste del modelo = 0,00001 €
PROHIBIDO = 10**9
ETIQUETAS_SIN_ZBE = {"B", "C"}
CO2_KG_POR_LITRO = 2.64  # gasóleo, aproximado
HORA_DUM_MIN = 14 * 60


@dataclass
class ParadaIn:
    ref: int  # id de pedido (o índice sintético en escenarios)
    cliente: str
    nombre: str
    lat: float
    lon: float
    zona: str
    urbana: bool
    zbe: bool
    ventana_inicio: str
    ventana_fin: str
    cajas: int
    servicio_min: float
    obligatorio: bool
    numero: str | None = None
    n_pedidos: int = 1  # pedidos agrupados en esta parada (días fijos por zona)


@dataclass
class VehiculoIn:
    codigo: str
    nombre: str
    capacidad: int
    etiqueta: str
    inicio: str
    fin: str


@dataclass
class Parametros:
    coste_km: float
    coste_hora: float
    coste_fijo: float
    penalizacion: float
    minutos_carga: float
    factor_carretera: float
    litros_100km: float
    precio_litro: float
    segundos: float = 10.0
    sin_mejora: int = 2000

    @classmethod
    def desde(cls, params: dict[str, str]) -> Parametros:
        return cls(
            coste_km=float(params["coste_km"]),
            coste_hora=float(params["coste_hora_conductor"]),
            coste_fijo=float(params["coste_fijo_vehiculo_dia"]),
            penalizacion=float(params["penalizacion_aplazado"]),
            minutos_carga=float(params["minutos_carga_deposito"]),
            factor_carretera=float(params["factor_carretera"]),
            litros_100km=float(params["litros_100km"]),
            precio_litro=float(params["precio_litro"]),
            segundos=config.settings.solver_seconds,
            sin_mejora=config.settings.solver_no_improvement,
        )


@dataclass
class _Ctx:
    paradas: list[ParadaIn]
    vehiculos: list[VehiculoIn]
    p: Parametros
    puntos: list[geo.Punto]
    dist: list[list[int]]
    excluidas: list[ParadaIn] = field(default_factory=list)


def _unidades(eur: float) -> int:
    return int(round(eur / COSTE_UNIDAD))


def _construir(ctx: _Ctx, dur: list[list[int]], relajar_obligatorios: bool) -> Model:
    m = Model()
    locs = [m.add_location(x=int(pt.lon * 1e5), y=int(pt.lat * 1e5), name=pt.codigo) for pt in ctx.puntos]
    dep = m.add_depot(locs[0], name="ALG")
    rec = m.add_depot(locs[1], service_duration=int(ctx.p.minutos_carga * 60), name="ALG-recarga")
    libre = m.add_profile(name="libre")
    sin_zbe = m.add_profile(name="sin_zbe")
    for v in ctx.vehiculos:
        m.add_vehicle_type(
            num_available=1,
            capacity=[v.capacidad],
            start_depot=dep,
            end_depot=dep,
            fixed_cost=_unidades(ctx.p.coste_fijo),
            tw_early=utils.hhmm_to_min(v.inicio) * 60,
            tw_late=utils.hhmm_to_min(v.fin) * 60,
            unit_distance_cost=_unidades(ctx.p.coste_km / 1000),
            unit_duration_cost=_unidades(ctx.p.coste_hora / 3600),
            profile=sin_zbe if v.etiqueta.upper() in ETIQUETAS_SIN_ZBE else libre,
            reload_depots=[rec],
            max_reloads=1,
            name=v.codigo,
        )
    premio = _unidades(ctx.p.penalizacion)
    for par, loc in zip(ctx.paradas, locs[2:], strict=True):
        obligatorio = par.obligatorio and not relajar_obligatorios
        m.add_client(
            loc,
            delivery=[par.cajas],
            service_duration=int(round(par.servicio_min * 60)),
            tw_early=utils.hhmm_to_min(par.ventana_inicio) * 60,
            tw_late=utils.hhmm_to_min(par.ventana_fin) * 60,
            prize=premio * (100 if par.obligatorio else 1),
            required=obligatorio,
            name=par.cliente,
        )
    n = len(ctx.puntos)
    for perfil in (libre, sin_zbe):
        for i in range(n):
            for j in range(n):
                d = ctx.dist[i][j]
                if perfil is sin_zbe and i != j and (ctx.puntos[i].zbe or ctx.puntos[j].zbe):
                    d = PROHIBIDO
                m.add_edge(locs[i], locs[j], distance=d, duration=dur[i][j], profile=perfil)
    return m


def _resolver(ctx: _Ctx, dur: list[list[int]]) -> tuple[object, bool, float]:
    criterio = MultipleCriteria([MaxRuntime(ctx.p.segundos), NoImprovement(ctx.p.sin_mejora)])
    # La escala de costes (1 unidad = 0,00001 €) exige penalizaciones altas para que la capacidad
    # y las ventanas se respeten siempre.
    params = SolveParams(penalty=PenaltyParams(max_penalty=1e12, solutions_between_updates=50))
    with warnings.catch_warnings():
        # Si los obligatorios no caben, PyVRP avisa; el motor lo gestiona relajándolos y avisando en pantalla.
        warnings.simplefilter("ignore")
        res = _construir(ctx, dur, False).solve(criterio, seed=1, display=False, params=params)
        if res.is_feasible():
            return res.best, False, res.cost()
        res = _construir(ctx, dur, True).solve(criterio, seed=1, display=False, params=params)
    return res.best, True, res.cost()


def _salidas_por_punto(sol, n_puntos: int, ctx: _Ctx) -> list[int]:
    """Franja de salida de cada punto según la solución de la primera pasada."""
    salida: dict[int, float] = {}
    for r in sol.routes():
        for a in r:
            loc = (a.idx if a.is_depot() else 2 + a.idx)
            minuto = a.end_time / 60
            salida[loc] = min(salida.get(loc, minuto), minuto)
    franjas = []
    for i in range(n_puntos):
        if i in salida:
            franjas.append(traffic.indice_franja(salida[i]))
        elif i >= 2:
            franjas.append(traffic.indice_franja(utils.hhmm_to_min(ctx.paradas[i - 2].ventana_inicio)))
        else:
            franjas.append(0)
    return franjas


def resolver(
    paradas: list[ParadaIn],
    vehiculos: list[VehiculoIn],
    params: Parametros,
    deposito: tuple[float, float],
    provider: geo.TravelMatrixProvider | None = None,
) -> dict:
    provider = provider or geo.HaversineTrafficProvider(params.factor_carretera)
    cap_max = max((v.capacidad for v in vehiculos), default=0)
    validas = [p for p in paradas if p.cajas <= cap_max]
    excluidas = [p for p in paradas if p.cajas > cap_max]
    puntos = [geo.Punto("ALG", *deposito), geo.Punto("ALG-recarga", *deposito)] + [
        geo.Punto(p.cliente, p.lat, p.lon, p.urbana, p.zbe) for p in validas
    ]
    if not validas or not vehiculos:
        return _vacio(paradas, vehiculos, params, excluidas)
    dist, dur1 = provider.matrix(puntos, 0)
    ctx = _Ctx(validas, vehiculos, params, puntos, dist, excluidas)
    # Pasada 1: matriz de la franja 07:00–08:59
    sol1, relajado1, coste1 = _resolver(ctx, dur1)
    # Pasada 2: cada tramo con la franja de su hora de salida prevista en la pasada 1
    franjas = _salidas_por_punto(sol1, len(puntos), ctx)
    _, dur2 = provider.matrix(puntos, franjas)
    sol2, relajado2, coste2 = _resolver(ctx, dur2)
    resultado = _extraer(ctx, sol2, dur2, relajado2)
    resultado["pasadas"] = [
        {"pasada": 1, "franjas": "07:00–08:59 en todos los tramos", "coste_modelo_eur": round(coste1 * COSTE_UNIDAD, 2)},
        {"pasada": 2, "franjas": "franja de la hora de salida prevista en la pasada 1", "coste_modelo_eur": round(coste2 * COSTE_UNIDAD, 2)},
    ]
    return resultado


def _vacio(paradas, vehiculos, p: Parametros, excluidas) -> dict:
    aplazados = [_aplazado(x, "supera la capacidad de una vuelta" if x in excluidas else "sin vehículos") for x in paradas]
    return {
        "motor": MOTOR,
        "vehiculos": [],
        "aplazados": aplazados,
        "kpis": _kpis([], aplazados, sum(x.n_pedidos for x in paradas), p, vehiculos),
        "orden_carga": {},
        "avisos": [],
        "pasadas": [],
    }


def _aplazado(p: ParadaIn, motivo: str) -> dict:
    return {"ref": p.ref, "numero": p.numero, "cliente": p.cliente, "nombre": p.nombre, "cajas": p.cajas, "motivo": motivo,
            "obligatorio": p.obligatorio, "lat": p.lat, "lon": p.lon, "n_pedidos": p.n_pedidos}


def _extraer(ctx: _Ctx, sol, dur: list[list[int]], relajado: bool) -> dict:
    vehs_out = []
    orden_carga: dict[str, list[list[str]]] = {}
    avisos: list[str] = []
    servidas: set[int] = set()
    for r in sol.routes():
        v = ctx.vehiculos[r.vehicle_type()]
        acts = list(r)
        vueltas = []
        actual = None
        n_vuelta = 0
        prev_loc = 0
        for k, a in enumerate(acts):
            if a.is_depot():
                if actual is not None:
                    actual["km"] = round((actual["_m"] + ctx.dist[prev_loc][a.idx]) / 1000, 2)
                    actual["fin"] = utils.min_to_hhmm(a.start_time / 60)
                    actual["minutos"] = round(a.start_time / 60 - actual["_inicio"], 1)
                    del actual["_m"], actual["_inicio"]
                    vueltas.append(actual)
                    actual = None
                if k < len(acts) - 1:
                    n_vuelta += 1
                    actual = {"vuelta": n_vuelta, "paradas": [], "cajas": 0, "_m": 0, "_inicio": a.end_time / 60,
                              "inicio": utils.min_to_hhmm(a.end_time / 60)}
                    prev_loc = a.idx
                continue
            par = ctx.paradas[a.idx]
            loc = 2 + a.idx
            servidas.add(a.idx)
            actual["_m"] += ctx.dist[prev_loc][loc]
            llegada = a.start_time / 60
            actual["paradas"].append({
                "ref": par.ref,
                "numero": par.numero,
                "cliente": par.cliente,
                "nombre": par.nombre,
                "zona": par.zona,
                "urbana": par.urbana,
                "lat": par.lat,
                "lon": par.lon,
                "cajas": par.cajas,
                "ventana": f"{par.ventana_inicio}–{par.ventana_fin}",
                "llegada": utils.min_to_hhmm(llegada),
                "llegada_min": round(llegada, 1),
                "salida": utils.min_to_hhmm(a.end_time / 60),
                "servicio_min": round(par.servicio_min, 1),
                "en_ventana": utils.hhmm_to_min(par.ventana_inicio) <= llegada <= utils.hhmm_to_min(par.ventana_fin),
                "obligatorio": par.obligatorio,
                "n_pedidos": par.n_pedidos,
            })
            actual["cajas"] += par.cajas
            prev_loc = loc
        if not any(vu["paradas"] for vu in vueltas):
            continue
        vueltas = [vu for vu in vueltas if vu["paradas"]]
        for i, vu in enumerate(vueltas, start=1):
            vu["vuelta"] = i
        orden_carga[v.codigo] = [[pp["cliente"] for pp in reversed(vu["paradas"])] for vu in vueltas]
        vehs_out.append({
            "codigo": v.codigo,
            "nombre": v.nombre,
            "etiqueta": v.etiqueta,
            "capacidad": v.capacidad,
            "vueltas": vueltas,
            "km_total": round(sum(vu["km"] for vu in vueltas), 2),
            "minutos_conduccion": round(r.travel_duration() / 60, 1),
            "minutos_servicio": round(sum(pp["servicio_min"] for vu in vueltas for pp in vu["paradas"]), 1),
            "minutos_reparto": round((r.end_time() - r.start_time()) / 60, 1),
            "inicio": utils.min_to_hhmm(r.start_time() / 60),
            "fin": utils.min_to_hhmm(r.end_time() / 60),
            "ocupacion_media": round(sum(vu["cajas"] for vu in vueltas) / (v.capacidad * len(vueltas)), 3),
        })
    aplazados = [_aplazado(p, "capacidad, ventana o jornada") for i, p in enumerate(ctx.paradas) if i not in servidas]
    aplazados += [_aplazado(p, "supera la capacidad de una vuelta") for p in ctx.excluidas]
    for v in ctx.vehiculos:
        if v.etiqueta.upper() in ETIQUETAS_SIN_ZBE:
            avisos.append(f"{v.nombre} (etiqueta {v.etiqueta}) no entra en Madrid Centro (ZBE).")
    for vo in vehs_out:
        for vu in vo["vueltas"]:
            for pp in vu["paradas"]:
                if pp["urbana"] and pp["llegada_min"] >= HORA_DUM_MIN:
                    avisos.append(f"Horario DUM: {pp['nombre']} ({vo['codigo']}) queda a las {pp['llegada']}, después de las 14:00.")
    if relajado:
        no = [a for a in aplazados if a["obligatorio"]]
        avisos.append(
            "No caben todos los pedidos obligatorios con la flota y las ventanas actuales"
            + (f": quedan sin atender {', '.join(a['cliente'] for a in no)}." if no else ".")
        )
    total = len(ctx.paradas) + len(ctx.excluidas)
    return {
        "motor": MOTOR,
        "vehiculos": vehs_out,
        "aplazados": aplazados,
        "kpis": _kpis(vehs_out, aplazados, sum(p.n_pedidos for p in ctx.paradas + ctx.excluidas), ctx.p, ctx.vehiculos),
        "orden_carga": orden_carga,
        "avisos": avisos,
        "obligatorios_relajados": relajado,
    }


def _kpis(vehs: list[dict], aplazados: list[dict], total: int, p: Parametros, vehiculos) -> dict:
    km = sum(v["km_total"] for v in vehs)
    litros = km * p.litros_100km / 100
    paradas = [pp for v in vehs for vu in v["vueltas"] for pp in vu["paradas"]]
    min_cond = sum(v["minutos_conduccion"] for v in vehs)
    min_rep = sum(v["minutos_reparto"] for v in vehs)
    cajas = sum(pp["cajas"] for pp in paradas)
    cap_usada = sum(v["capacidad"] * len(v["vueltas"]) for v in vehs)
    usados = len(vehs)
    coste = km * p.coste_km + min_rep / 60 * p.coste_hora + usados * p.coste_fijo
    atendidos = len(paradas)
    pedidos_atendidos = sum(pp.get("n_pedidos", 1) for pp in paradas)
    cap_disponible = sum(v.capacidad * 2 for v in vehiculos) - cajas
    return {
        "pedidos_totales": total,
        "pedidos_atendidos": pedidos_atendidos,
        "aplazados": sum(a.get("n_pedidos", 1) for a in aplazados),
        "paradas": atendidos,
        "cajas_servidas": cajas,
        "km": round(km, 1),
        "litros": round(litros, 1),
        "coste_combustible_eur": round(litros * p.precio_litro, 2),
        "co2_kg": round(litros * CO2_KG_POR_LITRO, 1),
        "horas_conduccion": round(min_cond / 60, 2),
        "horas_reparto": round(min_rep / 60, 2),
        "ocupacion": round(cajas / cap_usada, 3) if cap_usada else 0.0,
        "cumplimiento_ventanas": round(sum(1 for pp in paradas if pp["en_ventana"]) / atendidos, 3) if atendidos else None,
        "paradas_urbanas_tras_14": sum(1 for pp in paradas if pp["urbana"] and pp["llegada_min"] >= HORA_DUM_MIN),
        "vehiculos_usados": usados,
        "coste_total_eur": round(coste, 2),
        "coste_por_entrega_eur": round(coste / atendidos, 2) if atendidos else None,
        "penalizacion_aplazados_eur": round(len(aplazados) * p.penalizacion, 2),
        "paradas_aplazadas": len(aplazados),
        "capacidad_disponible_cajas": cap_disponible,
        "entregas_por_vehiculo": round(atendidos / usados, 1) if usados else 0,
    }
