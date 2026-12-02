"""Etapas E1–E6 de cada ciclo del entrenador (11.3), reparadas en la v4 (sección 11).

- E1 · Tráfico: solo propone el perfil más reciente al aspirante; el campeón no cambia sin promoción (11.14).
- E2 · Tramos: objetivo log(real / previsto con el perfil del campeón); la corrección guarda su perfil de
  referencia y solo se adopta si mejora a «sin corrección» con intervalo > 0; tramos reales pesan 5 (11.8, 11.11).
- E3 · Demanda: sin fuga de las semanas retenidas; si el modelo no mejora a las reglas, se usa la regla (11.10).
- E4 · Calendario: recalentado si se congela, semanas resorteadas en cada ciclo y re-evaluadas con otras
  nuevas, caché persistente de días, coste operativo y penalización por separado y máximo de clientes
  cambiados (11.2–11.6).
- E5 · Optimizador: rejilla (segundos, sin mejora) y cambio solo con mejora ≥ 0,5 % e intervalo > 0 (11.12).
- E6 · Evaluación: mismos datos para campeón y aspirante (4 semanas históricas y dos juegos de 20 semanas
  nunca usados), bootstrap pareado por día y tabla de referencias con el vecino más cercano (11.7, 11.19).
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
from scipy.sparse.csgraph import dijkstra
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config, utils
from ..geo import zbe
from ..geo.grafo import GRUPO_RAPIDA
from ..logistics import service_time
from ..models import Cliente, ClienteDia, Pedido, RutaPlantilla, TramoReal, Vehiculo, VersionMotor
from ..routing_v3 import planes
from ..traffic import leg_learning
from ..traffic import perfil as perfiles
from . import modelos, sim

FRANJA_BASE = 36  # 09:00


@dataclass
class ConfigEntreno:
    semanas_sim: int = 20
    segundos_dia: float = 4.0
    e4_minutos: float = 60.0
    e4_max_candidatos: int = 100000
    e4_temperatura: float = 30.0
    e4_enfriamiento: float = 0.995
    e4_sin_mejorar: int = 5000  # parada temprana de E4 (11.2)
    e4_semanas_reeval: int = 20  # semanas nuevas para confirmar el mejor del ciclo (11.3)
    e5_rejilla: tuple = ((10.0, 2000), (20.0, 5000), (40.0, 10000))
    e5_semillas: tuple = (1, 2, 3)
    e5_dias: int = 10
    e5_mejora_minima_pct: float = 0.5
    semanas_reservadas: int = 4
    mejora_minima_pct: float = 1.0
    e6_semanas_sim: int = 20
    e6_semillas: tuple = (424242, 515151)

    @classmethod
    def prueba(cls) -> ConfigEntreno:
        """Presupuestos mínimos para el test de un ciclo corto en el mini-mundo."""
        return cls(semanas_sim=1, segundos_dia=0.1, e4_minutos=0.3, e4_max_candidatos=3, e4_semanas_reeval=1,
                   e5_rejilla=((0.1, 50), (0.2, 100)), e5_semillas=(1,), e5_dias=2, semanas_reservadas=1, e6_semanas_sim=1)


@dataclass
class Ciclo:
    """Estado compartido de un ciclo."""

    numero: int
    dir: Path
    cfg: ConfigEntreno
    nucleos: int
    red: bool
    limite: float | None = None  # marca de tiempo en la que acaba el entrenamiento
    executor: object | None = None  # ProcessPoolExecutor compartido por E4–E6
    metricas: dict = field(default_factory=dict)
    componentes: dict = field(default_factory=dict)
    datos_tramos: object | None = None
    correccion: object | None = None
    demanda: object | None = None
    base: sim.Base | None = None
    calendario: dict | None = None
    segundos: float | None = None
    sin_mejora: int | None = None
    progreso: float = 0.0  # 0–1 dentro de la etapa en curso (latido, 11.15)
    cache: object | None = None


# ---------------------------------------------------------------------------
# Datos comunes
# ---------------------------------------------------------------------------


def dias_historia(session: Session) -> list[date]:
    hoy = config.today()
    fechas = sorted({f for (f,) in session.execute(select(TramoReal.fecha).distinct()) if f < hoy})
    return fechas


def semanas_reservadas(dias: list[date], n: int) -> set[date]:
    """Semanas que nunca se usan para entrenar: una de cada seis (4 en 26 semanas)."""
    if not dias:
        return set()
    lunes = sorted({d - timedelta(days=d.weekday()) for d in dias})
    elegidas = [s for k, s in enumerate(lunes) if k % 6 == 5][:n] or lunes[-1:]
    return {d for d in dias if (d - timedelta(days=d.weekday())) in elegidas}


def calendario_actual(session: Session) -> dict[str, list[int]]:
    cal: dict[str, list[int]] = {}
    for cd in session.scalars(select(ClienteDia).order_by(ClienteDia.cliente_codigo, ClienteDia.dia_semana)):
        cal.setdefault(cd.cliente_codigo, []).append(cd.dia_semana)
    return cal


def rutas_clientes(session: Session) -> dict[str, str]:
    return planes.ruta_de_clientes(session)


# ---------------------------------------------------------------------------
# E1 · Tráfico
# ---------------------------------------------------------------------------


def e1_trafico(session: Session, c: Ciclo) -> dict:
    nuevos, no_reconocidos = [], 0
    if c.red:
        from ..traffic import madrid_open_data

        try:
            disponibles = [m for m, _ in madrid_open_data.recursos_mensuales()][-12:]
            nuevos = [m for m in disponibles if m not in madrid_open_data.meses_descargados()]
            if nuevos:
                madrid_open_data.datos_trafico(meses=12)  # guarda un perfil nuevo con hash; no toca al campeón
        except Exception as exc:  # noqa: BLE001 - sin red: se sigue con el perfil que haya
            return {"celdas_con_datos": perfiles.perfil_activo().celdas_con_datos(), "error": str(exc)[:200]}
    p = perfiles.perfil_activo()
    ctx = planes.contexto(session)
    c.componentes["perfil_trafico"] = p.version
    c.componentes["perfil_hash"] = perfiles.huella(p)
    nuevo = p.version != ctx.perfil.version
    return {"celdas_con_datos": p.celdas_con_datos(), "perfil": p.version, "perfil_campeon": ctx.perfil.version,
            "perfil_nuevo": nuevo, "meses_nuevos": nuevos, "no_reconocidos": no_reconocidos}


# ---------------------------------------------------------------------------
# E2 · Tramos y servicio
# ---------------------------------------------------------------------------


def e2_tramos(session: Session, c: Ciclo, reservadas: set[date]) -> dict:
    ctx = planes.contexto(session)
    # El previsto se recalcula con el perfil del campeón: el que usa la app (11.8)
    d = leg_learning.datos(session, ctx.g, perfil=ctx.perfil)
    c.datos_tramos = d
    corr = leg_learning.entrenar(d, excluir=reservadas)
    n_reales = int(d.es_real.sum()) if len(d.y) else 0
    out: dict = {"tramos": int(len(d.y)), "tramos_reales": n_reales, "tramos_sinteticos": int(len(d.y)) - n_reales,
                 "perfil_ref": d.perfil_ref}
    if corr is not None:
        out.update({
            "mae_tramo_min": round(corr.mae_tramo_min, 2),
            "mae_llegada_defecto": round(corr.mae_llegada_defecto, 2),
            "mae_llegada": round(corr.mae_llegada_corregido, 2),
            "mejora_llegada_pct": round(100 * (1 - corr.mae_llegada_corregido / corr.mae_llegada_defecto), 1) if corr.mae_llegada_defecto else 0.0,
            "intervalo": corr.intervalo, "adoptada": corr.adoptable, "mae_real": corr.mae_real,
            "importancias": corr.importancias,
        })
        if corr.adoptable:
            ruta = leg_learning.guardar(corr, c.dir / "correccion.joblib")
            c.correccion = corr
            c.componentes["correccion_tramos"] = str(ruta)
        else:
            out["aviso"] = "La corrección no mejora a «sin corrección» con intervalo > 0: no se adopta"
    else:
        out["aviso"] = f"Menos de {leg_learning.MIN_TRAMOS} tramos reales: sin corrección"
    m = service_time.modelo_actual(session, forzar=True)
    out["mae_servicio_min"] = round(m.mae, 2) if m.mae is not None else None
    return out


# ---------------------------------------------------------------------------
# E3 · Demanda
# ---------------------------------------------------------------------------


def e3_demanda(session: Session, c: Ciclo, reservadas: set[date]) -> dict:
    import joblib

    hoy = config.today()
    peds = [(p.cliente_codigo, p.fecha_entrega, p.total_cajas) for p in session.scalars(
        select(Pedido).where(Pedido.fecha_entrega < hoy, Pedido.estado.notin_(["BORRADOR", "RECHAZADO"])))]
    dias = sorted({f for _, f, _ in peds})
    if len(dias) < 15:
        return {"aviso": "historia insuficiente para el modelo de demanda"}
    validacion = dias[max(0, len(dias) - 10)]
    m = modelos.entrenar_demanda(peds, calendario_actual(session), dias, validacion, reservadas)
    if m is None:
        return {"aviso": "no se ha podido entrenar el modelo de demanda"}
    ruta = c.dir / "demanda.joblib"
    joblib.dump(m, ruta)
    c.demanda = m
    c.componentes["demanda"] = str(ruta)
    c.componentes["demanda_tipo"] = m.descripcion
    return dict(m.metricas)


# ---------------------------------------------------------------------------
# Base para simular
# ---------------------------------------------------------------------------


def construir_base(session: Session, correccion) -> sim.Base:
    ctx = planes.contexto(session)
    g = ctx.g
    nodo = leg_learning.nodos_clientes(session, g)
    rdc = rutas_clientes(session)
    clientes = sorted(c for c in rdc if c in nodo)
    nodos = [nodo["ALG"]] + [nodo[c] for c in clientes]
    fecha_ref = utils.siguiente_laborable(config.today())
    router = planes.router_para(ctx, fecha_ref)
    csr = router.csr(FRANJA_BASE)
    seg_ar = router.segundos_aristas(FRANJA_BASE)
    dist, pred = dijkstra(csr, directed=True, indices=nodos, return_predecessors=True)
    n = len(nodos)
    seg = np.zeros((n, n))
    met = np.zeros((n, n))
    rap = np.zeros((n, n))
    es_rap = g.grupo == GRUPO_RAPIDA
    for i in range(n):
        for j in range(n):
            if i == j or nodos[i] == nodos[j]:
                continue
            camino = [nodos[j]]
            actual = nodos[j]
            while actual != nodos[i]:
                actual = int(pred[i][actual])
                if actual < 0:
                    break
                camino.append(actual)
            e = g.aristas_de_camino(camino[::-1])
            seg[i, j] = seg_ar[e].sum()
            met[i, j] = g.metros[e].sum()
            rap[i, j] = g.metros[e][es_rap[e]].sum()
    if correccion is not None:
        filas = [[FRANJA_BASE, 2, int(g.anillo_nodo[nodos[i]]), int(g.anillo_nodo[nodos[j]]), (rap[i, j] / met[i, j]) if met[i, j] else 0.0, met[i, j] / 1000, fecha_ref.month]
                 for i in range(n) for j in range(n)]
        seg = seg * correccion.factor(np.asarray(filas, dtype=float)).reshape(n, n)
    params = utils.all_params(session)
    zonas_zbe = zbe.zonas()
    info = {}
    for c in clientes:
        cl = session.get(Cliente, c)
        k = nodo[c]
        an = int(g.anillo_nodo[k])
        info[c] = {
            "nombre": cl.nombre, "ventana_ini": utils.hhmm_to_min(cl.ventana_inicio), "ventana_fin": utils.hhmm_to_min(cl.ventana_fin),
            "dura": cl.tipo == "hotel", "anillo": an, "aparcar": float(params.get(f"aparcar_A{an}", [7, 5, 3, 2][an])),
            "base_descarga": service_time.formula(0, cl.acceso, cl.tipo), "zbe": zbe.en_zbe(float(g.lat[k]), float(g.lon[k]), zonas_zbe), "ruta": rdc[c],
        }
    rutas = {}
    cap = int(float(params.get("capacidad_furgoneta_cajas", 60)))
    for rp in session.scalars(select(RutaPlantilla).where(RutaPlantilla.activa.is_(True))):
        v = session.get(Vehiculo, rp.vehiculo_codigo)
        rutas[rp.codigo] = {"vehiculo": v.codigo, "etiqueta": v.etiqueta_dgt, "capacidad": cap}
    salida = utils.hhmm_to_min(params.get("llegada_conductor_algete", "07:00")) + float(params.get("minutos_preparacion_carga", 40))
    cfg = {
        "fecha": fecha_ref, "salida_min": salida, "fin_tipo": "almacen" if params.get("fin_ruta", "almacen") == "punto" else params.get("fin_ruta", "almacen"),
        "fin_jornada_min": utils.hhmm_to_min(params.get("fin_jornada_max", "15:30")), "coste_km": float(params.get("coste_km", 0.25)),
        "coste_hora": float(params.get("coste_hora_conductor", 18)), "litros_100km": float(params.get("litros_100km", 9)),
        "penalizacion_recarga": float(params.get("penalizacion_vuelta_extra_eur", 80)), "minutos_recarga": float(params.get("minutos_carga_deposito", 20)),
        "sin_mejora": 500, "nodo_algete": 0,
    }
    lo = int(float(params.get("cajas_objetivo_dia_min", 30)))
    hi = int(float(params.get("cajas_objetivo_dia_max", 35)))
    return sim.Base(clientes, {c: i + 1 for i, c in enumerate(clientes)}, seg, met, info, rutas, cfg, (lo, hi))


def _prob_y_media(c: Ciclo, clientes: list[str]) -> tuple[dict, dict]:
    if c.demanda is not None:
        return dict(c.demanda.tasa), dict(c.demanda.media_cajas)
    return {k: 0.85 for k in clientes}, {k: 3.0 for k in clientes}


# ---------------------------------------------------------------------------
# E4 · Calendario (recocido simulado reparado)
# ---------------------------------------------------------------------------

T0 = 30.0
SEMILLA_BASE = 20261130


def _cache(c: Ciclo):
    if c.cache is None:
        from .cache_dias import CacheDias

        c.cache = CacheDias()
    return c.cache


def _penal(session: Session) -> float:
    return float(utils.param(session, "penal_caja_fuera_rango_eur", "10") or 10)


def _max_cambios(session: Session) -> int:
    return int(float(utils.param(session, "max_clientes_cambiados", "12") or 12))


def e4_calendario(session: Session, c: Ciclo, estado: dict) -> dict:
    base = c.base
    prob, media = _prob_y_media(c, base.clientes)
    semilla = SEMILLA_BASE + c.numero  # semanas resorteadas en cada ciclo (11.3)
    demanda = sim.Demanda.sortear(base.clientes, prob, media, c.cfg.semanas_sim, semilla=semilla)
    penal = _penal(session)
    max_c = _max_cambios(session)
    ev = sim.Evaluador(base, demanda, c.cfg.segundos_dia, nucleos=c.nucleos, executor=c.executor, penal_caja=penal, cache=_cache(c))
    actual = calendario_actual(session)
    actual = {k: v for k, v in actual.items() if k in base.info}
    rdc = {k: base.info[k]["ruta"] for k in base.info}
    rng = np.random.default_rng(semilla)
    conocido = {k: v for k, v in (estado.get("mejor_calendario") or {}).items() if k in base.info} or None
    t = float(estado.get("temperatura") or T0)
    acept_prev = estado.get("e4_aceptacion")
    recalentado = False
    if (acept_prev is not None and acept_prev < 0.01) or t < 0.01:
        # 11.2: congelado → se recalienta y se parte del mejor conocido (70 %) o del campeón (30 %)
        t = T0
        recalentado = True
        partida = conocido if (conocido and rng.random() < 0.7) else actual
    else:
        partida = {k: v for k, v in (estado.get("calendario") or actual).items() if k in base.info}
    if len(sim.cambios_entre(partida, actual)) > max_c:
        partida = actual
    v_actual = ev.evaluar(partida, actual)
    mejor_ciclo, v_mejor_ciclo = partida, v_actual
    inicio = time.time()
    n = evaluados = aceptados = descartados = sin_mejorar = 0
    fin_e4 = inicio + c.cfg.e4_minutos * 60
    if c.limite is not None:
        fin_e4 = min(fin_e4, inicio + 0.6 * max(0.0, c.limite - inicio))  # deja tiempo para E5 y E6
    while n < c.cfg.e4_max_candidatos and time.time() < fin_e4 and sin_mejorar < c.cfg.e4_sin_mejorar:
        cand, mov = sim.vecino(partida, rng, rdc)
        n += 1
        c.progreso = min(0.95, max(n / max(1, c.cfg.e4_max_candidatos), (time.time() - inicio) / max(1.0, fin_e4 - inicio)))
        if mov == "sin cambio":
            continue
        if len(sim.cambios_entre(cand, actual)) > max_c:  # 11.6: inviable comercialmente
            descartados += 1
            continue
        v = ev.evaluar(cand, actual)
        evaluados += 1
        delta = v["objetivo"] - v_actual["objetivo"]
        if delta < 0 or rng.random() < math.exp(-delta / max(t, 1e-6)):
            partida, v_actual = cand, v
            aceptados += 1
        if v["objetivo"] < v_mejor_ciclo["objetivo"] - 1e-9:
            mejor_ciclo, v_mejor_ciclo = cand, v
            sin_mejorar = 0
        else:
            sin_mejorar += 1
        t *= c.cfg.e4_enfriamiento
    # 11.3: el mejor del ciclo se confirma con otras semanas nuevas antes de ser «mejor conocido»
    dem2 = sim.Demanda.sortear(base.clientes, prob, media, c.cfg.e4_semanas_reeval, semilla=semilla + 1_000_000)
    ev2 = sim.Evaluador(base, dem2, c.cfg.segundos_dia, nucleos=c.nucleos, executor=c.executor, penal_caja=penal, cache=_cache(c))
    candidatos = {"campeon": actual, "ciclo": mejor_ciclo}
    if conocido:
        candidatos["conocido"] = conocido
    valores = {k: ev2.evaluar(v, actual) for k, v in candidatos.items()}
    ganador = min(valores, key=lambda k: valores[k]["objetivo"])
    nuevo_conocido = candidatos[ganador]
    mejora_conocido = ganador == "ciclo" and (not conocido or valores["ciclo"]["objetivo"] < valores["conocido"]["objetivo"] - 1e-9)
    estado["calendario"] = partida
    estado["temperatura"] = t
    estado["mejor_calendario"] = nuevo_conocido
    estado["e4_aceptacion"] = aceptados / max(1, evaluados)
    estado["e4_mejora_conocido"] = mejora_conocido
    c.calendario = nuevo_conocido
    llamar = [{"cliente": k, "antes": sorted(actual.get(k, [])), "despues": sorted(nuevo_conocido.get(k, []))} for k in sim.cambios_entre(nuevo_conocido, actual)]
    ruta = c.dir / "calendario.json"
    ruta.write_text(json.dumps(nuevo_conocido, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    c.componentes["calendario"] = str(ruta)
    c.componentes["clientes_a_llamar"] = llamar
    vg, vc = valores[ganador], valores["campeon"]
    c.progreso = 1.0
    return {
        "candidatos": n, "evaluados": evaluados, "aceptados": aceptados, "aceptacion_pct": round(100 * aceptados / max(1, evaluados), 2),
        "descartados_por_cambios": descartados, "recalentado": recalentado, "temperatura": round(t, 4), "semilla": semilla,
        "parada_temprana": sin_mejorar >= c.cfg.e4_sin_mejorar, "dias_resueltos": ev.resueltos + ev2.resueltos,
        "aciertos_cache": getattr(c.cache, "aciertos", 0),
        "coste_operativo_semanal_eur": round(vg["coste_operativo"], 2), "penalizacion_semanal_eur": round(vg["penalizacion"], 2),
        "objetivo_semanal": round(vg["objetivo"], 2), "km_semana": round(vg["km"], 1), "horas_semana": round(vg["horas"], 2),
        "coste_operativo_campeon_eur": round(vc["coste_operativo"], 2), "objetivo_campeon": round(vc["objetivo"], 2),
        "cambios": len(llamar), "max_cambios": max_c, "ganador": ganador, "mejora_conocido": mejora_conocido,
        # compatibilidad con las gráficas de la v3
        "coste_semanal_eur": round(vg["coste_operativo"], 2), "coste_semanal_actual_eur": round(vc["coste_operativo"], 2),
    }


# ---------------------------------------------------------------------------
# E5 · Parámetros del optimizador (rejilla)
# ---------------------------------------------------------------------------


def opcion_campeon(session: Session) -> tuple[float, int]:
    campeon = planes.motor_campeon(session)
    comp = (campeon.componentes_json or {}) if campeon else {}
    seg = float(comp.get("segundos_optimizacion") or utils.param_float(session, "segundos_optimizacion", 20))
    sm = int(comp.get("sin_mejora") or config.settings.solver_no_improvement)
    return seg, sm


def e5_optimizador(session: Session, c: Ciclo) -> dict:
    from .estadistica import bootstrap_pareado

    base = c.base
    prob, media = _prob_y_media(c, base.clientes)
    semanas = max(1, math.ceil(c.cfg.e5_dias / 5))
    demanda = sim.Demanda.sortear(base.clientes, prob, media, semanas, semilla=777)
    cal = c.calendario or calendario_actual(session)
    seg_c, sm_c = opcion_campeon(session)
    opciones = list(c.cfg.e5_rejilla)
    if (seg_c, sm_c) not in opciones:
        opciones.append((seg_c, sm_c))
    por_opcion = {}
    for seg, sm in opciones:
        dias = None
        for semilla in c.cfg.e5_semillas:
            r = sim.Evaluador(base, demanda, seg, semilla=semilla, nucleos=c.nucleos, executor=c.executor, sin_mejora=sm, cache=_cache(c)).evaluar(cal)
            costes = np.array([x["coste"] for x in r["por_dia"]][: c.cfg.e5_dias])
            dias = costes if dias is None else dias + costes
        por_opcion[(seg, sm)] = dias / len(c.cfg.e5_semillas)
    ref = por_opcion[(seg_c, sm_c)]
    mejor = min(por_opcion, key=lambda k: por_opcion[k].mean())
    iv = bootstrap_pareado(ref, por_opcion[mejor])
    mejora_pct = 100 * (ref.mean() - por_opcion[mejor].mean()) / ref.mean() if ref.mean() else 0.0
    cambia = mejor != (seg_c, sm_c) and mejora_pct >= c.cfg.e5_mejora_minima_pct and iv.significativo
    elegido = mejor if cambia else (seg_c, sm_c)
    c.segundos, c.sin_mejora = float(elegido[0]), int(elegido[1])
    c.componentes["segundos_optimizacion"] = c.segundos
    c.componentes["sin_mejora"] = c.sin_mejora
    return {"opciones": {f"{s:g}s/{m}": round(float(v.mean()), 2) for (s, m), v in por_opcion.items()},
            "campeon": f"{seg_c:g}s/{sm_c}", "mejor": f"{mejor[0]:g}s/{mejor[1]}", "mejora_pct": round(mejora_pct, 2),
            "intervalo": iv.dict(), "cambia": cambia, "elegido_s": c.segundos, "elegido_sin_mejora": c.sin_mejora,
            "coste_medio_eur": round(float(por_opcion[elegido].mean()), 2)}


# ---------------------------------------------------------------------------
# E6 · Evaluación honesta frente al campeón
# ---------------------------------------------------------------------------


def demanda_historica(session: Session, base: sim.Base, fechas: set[date]) -> sim.Demanda | None:
    if not fechas:
        return None
    pedidos: dict[date, dict[str, int]] = {}
    for p in session.scalars(select(Pedido).where(Pedido.fecha_entrega.in_(sorted(fechas)), Pedido.estado.notin_(["BORRADOR", "RECHAZADO"]))):
        pedidos.setdefault(p.fecha_entrega, {})
        pedidos[p.fecha_entrega][p.cliente_codigo] = pedidos[p.fecha_entrega].get(p.cliente_codigo, 0) + p.total_cajas
    lunes = sorted({f - timedelta(days=f.weekday()) for f in fechas})
    return sim.Demanda.historica(base.clientes, pedidos, lunes)


def _vecino_mas_cercano(sub_seg: np.ndarray) -> list[int]:
    n = sub_seg.shape[0] - 1
    pendientes, seq, actual = set(range(1, n + 1)), [], 0
    while pendientes:
        sig = min(pendientes, key=lambda j: sub_seg[actual, j])
        seq.append(sig)
        pendientes.discard(sig)
        actual = sig
    return seq


def _orden_fijo(ev: sim.Evaluador, clave, secuencia_clientes: list[str] | None) -> dict:
    from ..routing_v3 import optimizer

    ps, cfg_d, sub_seg, sub_met, _seg, semilla = ev._args(clave)
    cfg = optimizer.ConfigRuta(**{**cfg_d, "semilla": semilla})
    if secuencia_clientes is None:
        seq = _vecino_mas_cercano(sub_seg)
    else:
        pos = {p.cliente: k for k, p in enumerate(ps, start=1)}
        seq = [pos[x] for x in secuencia_clientes if x in pos]
        seq += [k for k in range(1, len(ps) + 1) if k not in seq]
    r = optimizer.evaluar(seq, ps, cfg, sub_seg, sub_met)
    inc = sum(1 for k, p in enumerate(ps, start=1) if k in r.inicios and r.inicios[k] > p.ventana_fin + 1e-6)
    return {"coste": r.coste, "km": r.metros / 1000, "horas": (r.fin - cfg.salida_min) / 60, "incumplidas": inc}


def referencias(session: Session, c: Ciclo, ev_c: sim.Evaluador, ev_a: sim.Evaluador, cal_c: dict, cal_a: dict, lunes: list[date]) -> dict:
    """Tabla 12.3 en las semanas históricas retenidas: campeón, aspirante, vecino más cercano sin intercambios y
    orden habitual (simulado). Diferencias frente al campeón con intervalo del 95 % y nº de rutas-día."""
    from ..models import OrdenHabitual
    from .estadistica import bootstrap_pareado

    r_c = ev_c.evaluar(cal_c)["por_ruta_dia"]
    r_a = ev_a.evaluar(cal_a, cal_c)["por_ruta_dia"]
    trabajos = ev_c._trabajos(cal_c)
    vecino, habitual = {}, {}
    for (w, d, ruta), clave in trabajos.items():
        if not clave[2] or (w, d, ruta) not in r_c:
            continue
        vecino[(w, d, ruta)] = _orden_fijo(ev_c, clave, None)
        fecha = lunes[w] + timedelta(days=d) if w < len(lunes) else None
        oh = session.scalar(select(OrdenHabitual).where(OrdenHabitual.fecha == fecha, OrdenHabitual.ruta_codigo == ruta)) if fecha else None
        if oh is not None:
            habitual[(w, d, ruta)] = _orden_fijo(ev_c, clave, list(oh.secuencia_json))

    def fila(nombre: str, datos: dict, simulado: bool = False) -> dict:
        claves = sorted(k for k in datos if k in r_c)
        if not claves:
            return {"nombre": nombre, "rutas_dia": 0, "simulado": simulado}
        out = {"nombre": nombre, "rutas_dia": len(claves), "simulado": simulado}
        for m, etiqueta in (("km", "km"), ("horas", "minutos"), ("incumplidas", "ventanas"), ("coste", "coste")):
            vals = [datos[k][m] * (60 if m == "horas" else 1) for k in claves]
            camp = [r_c[k][m] * (60 if m == "horas" else 1) for k in claves]
            out[etiqueta] = round(float(np.mean(vals)), 2)
            if nombre != "campeón":
                iv = bootstrap_pareado(vals, camp)  # positivo: peor que el campeón
                out[f"dif_{etiqueta}"] = iv.dict()
        return out

    return {"semanas": [x.isoformat() for x in lunes], "filas": [fila("campeón", r_c), fila("aspirante", r_a),
            fila("vecino más cercano", vecino), fila("orden habitual", habitual, simulado=True)]}


def e6_evaluacion(session: Session, c: Ciclo, reservadas: set[date], creada_en: datetime) -> dict:
    from .estadistica import bootstrap_pareado

    base = c.base
    prob, media = _prob_y_media(c, base.clientes)
    penal = _penal(session)
    campeon = planes.motor_campeon(session)
    comp_c = (campeon.componentes_json or {}) if campeon else {}
    cal_c = {k: v for k, v in calendario_actual(session).items() if k in base.info}
    cal_a = c.calendario or cal_c
    # (a) semanas históricas retenidas con su demanda real y (b) dos juegos de semanas nunca usados en la búsqueda
    conjuntos = []
    hist = demanda_historica(session, base, reservadas)
    lunes = sorted({f - timedelta(days=f.weekday()) for f in reservadas})
    if hist is not None:
        conjuntos.append(("historicas", hist))
    for sem in c.cfg.e6_semillas:
        conjuntos.append((f"simuladas_{sem}", sim.Demanda.sortear(base.clientes, prob, media, c.cfg.e6_semanas_sim, semilla=sem)))
    res = {}
    dias_c, dias_a = [], []
    inc_c = inc_a = 0.0
    evs = {}
    for nombre, dem in conjuntos:
        ev_c = sim.Evaluador(base, dem, c.cfg.segundos_dia, nucleos=c.nucleos, executor=c.executor, penal_caja=penal, cache=_cache(c))
        ev_a = sim.Evaluador(base, dem, c.cfg.segundos_dia, nucleos=c.nucleos, executor=c.executor, penal_caja=penal, cache=_cache(c))
        vc, va = ev_c.evaluar(cal_c), ev_a.evaluar(cal_a, cal_c)
        evs[nombre] = (ev_c, ev_a)
        pc = [x["coste"] for x in vc["por_dia"]]
        pa = [x["coste"] for x in va["por_dia"]]
        dias_c += pc
        dias_a += pa
        inc_c += vc["incumplidas"]
        inc_a += va["incumplidas"]
        res[nombre] = {"campeon": round(vc["coste_operativo"], 2), "aspirante": round(va["coste_operativo"], 2),
                       "mejora_pct": round(100 * (vc["coste_operativo"] - va["coste_operativo"]) / vc["coste_operativo"], 2) if vc["coste_operativo"] else 0.0,
                       "km_c": round(vc["km"], 1), "km_a": round(va["km"], 1), "horas_c": round(vc["horas"], 2), "horas_a": round(va["horas"], 2),
                       "incumplidas_c": vc["incumplidas"], "incumplidas_a": va["incumplidas"], "penalizacion_a": round(va["penalizacion"], 2)}
    iv_coste = bootstrap_pareado(dias_c, dias_a)  # positivo: el aspirante cuesta menos
    sims = [v for k, v in res.items() if k.startswith("simuladas")]
    mejora_hist = res.get("historicas", {}).get("mejora_pct", 0.0)
    mejora_sim = float(np.mean([v["mejora_pct"] for v in sims])) if sims else 0.0
    ventanas_ok = inc_a <= inc_c
    calendario_nuevo = bool(sim.cambios_entre(cal_a, cal_c))
    crea_coste = calendario_nuevo and mejora_hist >= c.cfg.mejora_minima_pct and mejora_sim >= c.cfg.mejora_minima_pct \
        and iv_coste.significativo and ventanas_ok
    # Tiempos: error de llegada con el perfil que usa la app, mismas rutas-día retenidas
    iv_t, mae_c, mae_a = None, 0.0, 0.0
    if c.datos_tramos is not None and len(c.datos_tramos.y):
        d = c.datos_tramos
        sel = np.array([f in reservadas for f in d.fecha], dtype=bool)
        if sel.any():
            grupos = [g for g, s_ in zip(d.grupo, sel, strict=True) if s_]
            corr_c = None
            if comp_c.get("correccion_tramos") and Path(comp_c["correccion_tramos"]).exists():
                corr_c = leg_learning.cargar_correccion(Path(comp_c["correccion_tramos"]))
                if getattr(corr_c, "perfil_ref", None) != d.perfil_ref:
                    corr_c = None
            prev_c = d.previsto[sel] * (corr_c.factor(d.X[sel]) if corr_c is not None else 1.0)
            prev_a = d.previsto[sel] * (c.correccion.factor(d.X[sel]) if c.correccion is not None else 1.0)
            ec = leg_learning.errores_llegada_por_grupo(prev_c, d.real[sel], grupos)
            ea = leg_learning.errores_llegada_por_grupo(prev_a, d.real[sel], grupos)
            ks = sorted(ec)
            iv_t = bootstrap_pareado([ec[k] for k in ks], [ea[k] for k in ks])
            mae_c, mae_a = float(np.mean(list(ec.values()))), float(np.mean(list(ea.values())))
    crea_tiempo = c.correccion is not None and iv_t is not None and iv_t.significativo and ventanas_ok
    crea = crea_coste or crea_tiempo
    coste_c = float(np.mean(dias_c)) if dias_c else 0.0
    metricas = {
        "conjuntos": res, "intervalo_coste": iv_coste.dict(), "intervalo_coste_pct": [round(x, 2) for x in iv_coste.pct(coste_c)],
        "mejora_coste_pct": round(float(np.mean([mejora_hist, mejora_sim])), 2), "mejora_coste_historicas_pct": mejora_hist,
        "mejora_coste_simuladas_pct": round(mejora_sim, 2), "dias_comparados": iv_coste.n,
        "intervalo_llegada": iv_t.dict() if iv_t else None, "mejora_llegada_pct": round(100 * (mae_c - mae_a) / mae_c, 2) if mae_c else 0.0,
        "campeon": {"coste_operativo_semanal_eur": res.get("historicas", next(iter(res.values()), {})).get("campeon"), "mae_llegada_min": round(mae_c, 2),
                    "ventanas_incumplidas": inc_c, "coste_semanal_eur": res.get("historicas", next(iter(res.values()), {})).get("campeon")},
        "aspirante": {"coste_operativo_semanal_eur": res.get("historicas", next(iter(res.values()), {})).get("aspirante"), "mae_llegada_min": round(mae_a, 2),
                      "ventanas_incumplidas": inc_a, "coste_semanal_eur": res.get("historicas", next(iter(res.values()), {})).get("aspirante")},
        "dias_reservados": len(reservadas), "calendario_nuevo": calendario_nuevo,
        "clientes_a_cambiar": len(c.componentes.get("clientes_a_llamar") or []), "max_clientes_cambiados": _max_cambios(session),
        "perfil_nuevo": c.componentes.get("perfil_trafico") != (planes.contexto(session).perfil.version),
    }
    if hist is not None and "historicas" in evs:
        try:
            metricas["referencias"] = referencias(session, c, *evs["historicas"], cal_c, cal_a, lunes)
        except Exception as exc:  # noqa: BLE001 - la tabla de referencias no bloquea la evaluación
            metricas["referencias"] = {"error": str(exc)[:200]}
    version = None
    if crea:
        nombre = f"motor-{creada_en:%Y%m%d-%H%M}"
        existentes = {v.nombre for v in session.scalars(select(VersionMotor))}
        k = 2
        while nombre in existentes:
            nombre = f"motor-{creada_en:%Y%m%d-%H%M}-{k}"
            k += 1
        componentes = {**c.componentes, "servicio": "gbr-v2", "calendario_actual": cal_c}
        if not calendario_nuevo:
            componentes.pop("calendario", None)
            componentes["calendario_snapshot"] = cal_c
        if c.correccion is None:
            componentes.pop("correccion_tramos", None)
        for anterior in session.scalars(select(VersionMotor).where(VersionMotor.estado == "aspirante")):
            anterior.estado = "retirado"  # solo hay un aspirante a la vez (no es una promoción)
        v = VersionMotor(nombre=nombre, creada_en=creada_en, componentes_json=componentes, metricas_json=metricas, estado="aspirante")
        session.add(v)
        session.flush()
        version = v.nombre
    metricas["aspirante_creado"] = version
    if crea_coste:
        metricas["motivo"] = "mejora de coste operativo ≥ 1 % en las semanas históricas y en las nuevas, con intervalo > 0"
    elif crea_tiempo:
        metricas["motivo"] = "mejora del error de llegada con intervalo > 0 (perfil de la app)"
    else:
        metricas["motivo"] = "sin mejora significativa" if ventanas_ok else "aumentan las ventanas incumplidas"
    return metricas
