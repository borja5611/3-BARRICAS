"""Etapas E1–E6 de cada ciclo del entrenador (11.3)."""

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
    e5_opciones: tuple = (10.0, 20.0, 40.0)
    e5_semillas: tuple = (1, 2)
    e5_dias: int = 10
    semanas_reservadas: int = 4
    mejora_minima_pct: float = 1.0

    @classmethod
    def prueba(cls) -> ConfigEntreno:
        """Presupuestos mínimos para el test de un ciclo corto en el mini-mundo."""
        return cls(semanas_sim=1, segundos_dia=0.1, e4_minutos=0.3, e4_max_candidatos=3, e5_opciones=(0.1, 0.2), e5_semillas=(1,), e5_dias=2, semanas_reservadas=1)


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
    nuevos = []
    if c.red:
        from ..traffic import madrid_open_data

        try:
            disponibles = [m for m, _ in madrid_open_data.recursos_mensuales()][-12:]
            nuevos = [m for m in disponibles if m not in madrid_open_data.meses_descargados()]
            if nuevos:
                madrid_open_data.datos_trafico(meses=12)
        except Exception as exc:  # noqa: BLE001 - sin red: se sigue con el perfil que haya
            return {"celdas_con_datos": perfiles.perfil_activo().celdas_con_datos(), "error": str(exc)[:200]}
    p = perfiles.perfil_activo()
    c.componentes["perfil_trafico"] = p.version
    return {"celdas_con_datos": p.celdas_con_datos(), "perfil": p.version, "meses_nuevos": nuevos}


# ---------------------------------------------------------------------------
# E2 · Tramos y servicio
# ---------------------------------------------------------------------------


def e2_tramos(session: Session, c: Ciclo, reservadas: set[date]) -> dict:
    ctx = planes.contexto(session)
    d = leg_learning.datos(session, ctx.g)
    c.datos_tramos = d
    corr = leg_learning.entrenar(d, excluir=reservadas)
    out: dict = {"tramos": int(len(d.y))}
    if corr is not None:
        ruta = leg_learning.guardar(corr, c.dir / "correccion.joblib")
        c.correccion = corr
        c.componentes["correccion_tramos"] = str(ruta)
        out.update({
            "mae_tramo_min": round(corr.mae_tramo_min, 2),
            "mae_llegada_defecto": round(corr.mae_llegada_defecto, 2),
            "mae_llegada": round(corr.mae_llegada_corregido, 2),
            "mejora_llegada_pct": round(100 * (1 - corr.mae_llegada_corregido / corr.mae_llegada_defecto), 1) if corr.mae_llegada_defecto else 0.0,
            "importancias": corr.importancias,
        })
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
# E4 · Calendario (recocido simulado)
# ---------------------------------------------------------------------------


def e4_calendario(session: Session, c: Ciclo, estado: dict) -> dict:
    base = c.base
    prob, media = _prob_y_media(c, base.clientes)
    demanda = sim.Demanda.sortear(base.clientes, prob, media, c.cfg.semanas_sim, semilla=20261130)
    ev = sim.Evaluador(base, demanda, c.cfg.segundos_dia, nucleos=c.nucleos, executor=c.executor)
    actual = calendario_actual(session)
    partida = estado.get("calendario") or actual
    partida = {k: v for k, v in partida.items() if k in base.info}
    rdc = {k: base.info[k]["ruta"] for k in base.info}
    rng = np.random.default_rng(1000 + c.numero)
    t = float(estado.get("temperatura") or c.cfg.e4_temperatura)
    v_actual = ev.evaluar(partida, actual)
    v_campeon = ev.evaluar(actual, actual)
    # El mejor calendario se conserva entre ciclos (y nunca es peor que el del campeón)
    mejor, v_mejor = actual, v_campeon
    previo = {k: v for k, v in (estado.get("mejor_calendario") or {}).items() if k in base.info}
    if previo:
        v_previo = ev.evaluar(previo, actual)
        if v_previo["objetivo"] < v_mejor["objetivo"]:
            mejor, v_mejor = previo, v_previo
    if v_actual["objetivo"] < v_mejor["objetivo"]:
        mejor, v_mejor = partida, v_actual
    inicio = time.time()
    n = aceptados = 0
    fin_e4 = inicio + c.cfg.e4_minutos * 60
    if c.limite is not None:
        fin_e4 = min(fin_e4, inicio + 0.6 * max(0.0, c.limite - inicio))  # deja tiempo para E5 y E6
    while n < c.cfg.e4_max_candidatos and time.time() < fin_e4:
        cand, mov = sim.vecino(partida, rng, rdc)
        n += 1
        if mov == "sin cambio":
            continue
        v = ev.evaluar(cand, actual)
        delta = v["objetivo"] - v_actual["objetivo"]
        if delta < 0 or rng.random() < math.exp(-delta / max(t, 1e-6)):
            partida, v_actual = cand, v
            aceptados += 1
            if v["objetivo"] < v_mejor["objetivo"]:
                mejor, v_mejor = cand, v
        t *= c.cfg.e4_enfriamiento
    estado["calendario"] = partida
    estado["temperatura"] = t
    estado["mejor_calendario"] = mejor
    c.calendario = mejor
    ruta = c.dir / "calendario.json"
    ruta.write_text(json.dumps(mejor, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    c.componentes["calendario"] = str(ruta)
    return {
        "candidatos": n, "aceptados": aceptados, "dias_resueltos": ev.resueltos, "temperatura": round(t, 3),
        "coste_semanal_eur": round(v_mejor["objetivo"], 2), "km_semana": round(v_mejor["km"], 1), "horas_semana": round(v_mejor["horas"], 2),
        "coste_semanal_actual_eur": round(v_campeon["objetivo"], 2), "cambios": v_mejor["cambios"],
    }


# ---------------------------------------------------------------------------
# E5 · Parámetros del optimizador
# ---------------------------------------------------------------------------


def e5_optimizador(session: Session, c: Ciclo) -> dict:
    base = c.base
    prob, media = _prob_y_media(c, base.clientes)
    semanas = max(1, math.ceil(c.cfg.e5_dias / 5))
    demanda = sim.Demanda.sortear(base.clientes, prob, media, semanas, semilla=777)
    resultados = []
    for s in c.cfg.e5_opciones:
        costes = []
        for semilla in c.cfg.e5_semillas:
            ev = sim.Evaluador(base, demanda, s, semilla=semilla, nucleos=c.nucleos, executor=c.executor)
            costes.append(ev.evaluar(c.calendario or calendario_actual(session))["coste"])
        resultados.append((float(np.mean(costes)), s))
    resultados.sort()
    c.segundos = resultados[0][1]
    c.componentes["segundos_optimizacion"] = c.segundos
    return {"opciones": {str(s): round(v, 2) for v, s in resultados}, "elegido_s": c.segundos, "coste_medio_eur": round(resultados[0][0], 2)}


# ---------------------------------------------------------------------------
# E6 · Evaluación frente al campeón (semanas reservadas)
# ---------------------------------------------------------------------------


def e6_evaluacion(session: Session, c: Ciclo, reservadas: set[date], creada_en: datetime) -> dict:
    base = c.base
    prob, media = _prob_y_media(c, base.clientes)
    semanas = max(1, c.cfg.semanas_reservadas)
    demanda = sim.Demanda.sortear(base.clientes, prob, media, semanas, semilla=424242)  # semillas reservadas
    campeon = planes.motor_campeon(session)
    comp_c = (campeon.componentes_json or {}) if campeon else {}
    cal_c = calendario_actual(session)
    # Los dos calendarios se resuelven con el mismo presupuesto por día que E4 (el de segundos se eligió en E5)
    v_c = sim.Evaluador(base, demanda, c.cfg.segundos_dia, nucleos=c.nucleos, executor=c.executor).evaluar(cal_c)
    v_a = sim.Evaluador(base, demanda, c.cfg.segundos_dia, nucleos=c.nucleos, executor=c.executor).evaluar(c.calendario or cal_c, cal_c)
    calendario_nuevo = True
    if v_a["objetivo"] >= v_c["objetivo"]:
        # El calendario no mejora en las semanas reservadas: el aspirante conserva el del campeón
        v_a, calendario_nuevo = v_c, False
        c.componentes.pop("calendario", None)
    corr_c = None
    if comp_c.get("correccion_tramos") and Path(comp_c["correccion_tramos"]).exists():
        corr_c = leg_learning.cargar_correccion(Path(comp_c["correccion_tramos"]))
    mae_c = leg_learning.evaluar(corr_c, c.datos_tramos, reservadas) if c.datos_tramos is not None else 0.0
    mae_a = leg_learning.evaluar(c.correccion, c.datos_tramos, reservadas) if c.datos_tramos is not None else 0.0
    mejora_coste = 100 * (v_c["objetivo"] - v_a["objetivo"]) / v_c["objetivo"] if v_c["objetivo"] else 0.0
    mejora_llegada = 100 * (mae_c - mae_a) / mae_c if mae_c else 0.0
    ventanas_ok = v_a["incumplidas"] <= v_c["incumplidas"]
    crea = (mejora_coste >= c.cfg.mejora_minima_pct or mejora_llegada >= c.cfg.mejora_minima_pct) and ventanas_ok
    metricas = {
        "campeon": {"coste_semanal_eur": round(v_c["objetivo"], 2), "km_semana": round(v_c["km"], 1), "horas_semana": round(v_c["horas"], 2),
                    "ventanas_incumplidas": v_c["incumplidas"], "mae_llegada_min": round(mae_c, 2)},
        "aspirante": {"coste_semanal_eur": round(v_a["objetivo"], 2), "km_semana": round(v_a["km"], 1), "horas_semana": round(v_a["horas"], 2),
                      "ventanas_incumplidas": v_a["incumplidas"], "mae_llegada_min": round(mae_a, 2)},
        "mejora_coste_pct": round(mejora_coste, 2), "mejora_llegada_pct": round(mejora_llegada, 2), "dias_reservados": len(reservadas),
    }
    lit = base.cfg["litros_100km"] / 100
    for quien in ("campeon", "aspirante"):
        metricas[quien]["litros_semana"] = round(metricas[quien]["km_semana"] * lit, 1)
        metricas[quien]["co2_kg_semana"] = round(metricas[quien]["litros_semana"] * 2.64, 1)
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
            componentes["calendario_snapshot"] = cal_c
        for anterior in session.scalars(select(VersionMotor).where(VersionMotor.estado == "aspirante")):
            anterior.estado = "retirado"  # solo hay un aspirante a la vez (no es una promoción)
        v = VersionMotor(nombre=nombre, creada_en=creada_en, componentes_json=componentes, metricas_json=metricas, estado="aspirante")
        session.add(v)
        session.flush()
        version = v.nombre
    metricas["aspirante_creado"] = version
    metricas["calendario_nuevo"] = calendario_nuevo
    metricas["motivo"] = "mejora ≥ 1 % sin más ventanas incumplidas" if crea else ("no mejora un 1 %" if ventanas_ok else "aumentan las ventanas incumplidas")
    return metricas
