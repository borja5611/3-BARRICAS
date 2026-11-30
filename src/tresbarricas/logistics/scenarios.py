"""Escenarios comparables (10.6). Los cinco usan los mismos pedidos de partida y la misma matriz.

Horizonte: semana del 30/11 al 04/12/2026. Los pedidos se generan, con semilla por día, en el día
laborable anterior a cada día de reparto (27/11, 30/11, 01/12, 02/12, 03/12):

1. Reparto a demanda (actual): cada pedido se sirve al día siguiente de pedirse.
2. Días fijos por zona: cada pedido se acumula hasta el siguiente día de su zona; se suman las cajas de
   un mismo cliente. Supuesto de régimen estable: si ese día cae fuera de la semana, se sirve en el
   primer día de su zona dentro de la semana (así los cinco escenarios atienden los mismos pedidos).
3. Días fijos + mayor demanda (× factor_demanda_escenario).
4. Días fijos + furgoneta C (hipotética).
5. Plan manual simulado: como 1, con el reparto «a ojo» (FA urbano, FB resto, orden por cercanía).
"""

from __future__ import annotations

import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, config, utils
from ..models import Cliente, Escenario, Zona
from . import datos, manual_plan, service_time, solver, zones

SEMANA = [date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 4)]
TEXTO_NO_DECISION = (
    "El sistema no decide la compra de vehículos ni los días de reparto. Aporta escenarios comparables con "
    "datos ficticios; la decisión corresponde a la dirección."
)


@dataclass
class PedidoSim:
    dia_pedido: date
    cliente: str
    cajas: int


def generar_pedidos(session: Session, fecha: date, factor: float, semilla: int | None = None) -> list[PedidoSim]:
    """Cada cliente activo pide con prob_pedido; cajas = max(1, round(cajas_media × factor × U(0.8, 1.2))).

    Se sortean ambos números para todos los clientes, de modo que con otro factor piden los mismos clientes.
    """
    rng = random.Random(semilla if semilla is not None else int(fecha.strftime("%Y%m%d")))
    out = []
    for c in session.scalars(select(Cliente).where(Cliente.activo.is_(True)).order_by(Cliente.codigo)):
        u, f = rng.random(), rng.uniform(0.8, 1.2)
        if c.alta > fecha or u >= c.prob_pedido:
            continue
        out.append(PedidoSim(fecha, c.codigo, max(1, round(c.cajas_media * factor * f))))
    return out


def dias_de_pedido() -> list[date]:
    anterior = date(2026, 11, 27)
    return [anterior] + SEMANA[:-1]


def _acumular(out, dia: date, p: PedidoSim) -> None:
    caj, n = out[dia].get(p.cliente, (0, 0))
    out[dia][p.cliente] = (caj + p.cajas, n + 1)


def asignar_a_demanda(pedidos: list[PedidoSim]) -> dict[date, dict[str, tuple[int, int]]]:
    out: dict[date, dict[str, tuple[int, int]]] = defaultdict(dict)
    for p in pedidos:
        _acumular(out, utils.siguiente_laborable(p.dia_pedido), p)
    return out


def asignar_dias_por_zona(session: Session, pedidos: list[PedidoSim]) -> dict[date, dict[str, tuple[int, int]]]:
    dias_zona = zones.dias_por_zona(session)
    clientes = {c.codigo: c for c in session.scalars(select(Cliente))}
    out: dict[date, dict[str, tuple[int, int]]] = defaultdict(dict)
    for p in pedidos:
        dias = dias_zona[clientes[p.cliente].zona_codigo]
        d = zones.siguiente_dia_zona(dias, p.dia_pedido)
        if d > SEMANA[-1]:  # régimen estable: mismo día de zona dentro de la semana
            d = min(x for x in SEMANA if x.weekday() in dias)
        _acumular(out, d, p)
    return out


ESCENARIOS = [
    {"n": 1, "nombre": "Reparto a demanda (actual)", "tipo": "a_demanda", "vehiculos": ["FA", "FB"], "factor": "1", "regla": "demanda"},
    {"n": 2, "nombre": "Días fijos por zona", "tipo": "dias_por_zona", "vehiculos": ["FA", "FB"], "factor": "1", "regla": "zona"},
    {"n": 3, "nombre": "Días fijos + mayor demanda", "tipo": "mas_demanda", "vehiculos": ["FA", "FB"], "factor": "param", "regla": "zona"},
    {"n": 4, "nombre": "Días fijos + furgoneta C", "tipo": "vehiculo_adicional", "vehiculos": ["FA", "FB", "FC"], "factor": "param", "regla": "zona"},
    {"n": 5, "nombre": "Plan manual simulado", "tipo": "semana_completa", "vehiculos": ["FA", "FB"], "factor": "1", "regla": "manual"},
]

KPIS_SUMA = [
    "km", "litros", "coste_combustible_eur", "co2_kg", "horas_conduccion", "horas_reparto", "paradas",
    "pedidos_atendidos", "pedidos_totales", "aplazados", "cajas_servidas", "paradas_urbanas_tras_14",
    "coste_total_eur", "penalizacion_aplazados_eur",
]


def _agregar(por_dia: dict[str, dict]) -> dict:
    tot = {k: 0.0 for k in KPIS_SUMA}
    cap = 0
    en_ventana = 0
    for res in por_dia.values():
        k = res["kpis"]
        for c in KPIS_SUMA:
            tot[c] += k.get(c) or 0
        cap += sum(v["capacidad"] * len(v["vueltas"]) for v in res["vehiculos"])
        en_ventana += sum(1 for v in res["vehiculos"] for vu in v["vueltas"] for pp in vu["paradas"] if pp["en_ventana"])
    tot = {k: round(v, 2) for k, v in tot.items()}
    tot["ocupacion"] = round(tot["cajas_servidas"] / cap, 3) if cap else 0.0
    tot["cumplimiento_ventanas"] = round(en_ventana / tot["paradas"], 3) if tot["paradas"] else None
    tot["coste_por_entrega_eur"] = round(tot["coste_total_eur"] / tot["paradas"], 2) if tot["paradas"] else None
    tot["km_por_caja"] = round(tot["km"] / tot["cajas_servidas"], 3) if tot["cajas_servidas"] else None
    return tot


def calcular_escenario(session: Session, cfg: dict, factor_param: float, modelo=None) -> dict:
    factor = factor_param if cfg["factor"] == "param" else 1.0
    pedidos = [p for d in dias_de_pedido() for p in generar_pedidos(session, d, factor)]
    asign = asignar_dias_por_zona(session, pedidos) if cfg["regla"] == "zona" else asignar_a_demanda(pedidos)
    params = datos.parametros(session)
    vehs = datos.vehiculos(session, cfg["vehiculos"])
    dep = datos.deposito(session)
    clientes = {c.codigo: c for c in session.scalars(select(Cliente))}
    zonas = {z.codigo: z for z in session.scalars(select(Zona))}
    modelo = modelo or service_time.modelo_actual(session)
    por_dia = {}
    for dia in SEMANA:
        paradas = []
        for i, (cod, (cajas, n)) in enumerate(sorted(asign.get(dia, {}).items())):
            par = datos.parada(session, clientes[cod], cajas, dia, i, modelo=modelo, zonas=zonas)
            par.n_pedidos = n
            paradas.append(par)
        if cfg["regla"] == "manual":
            res = manual_plan.plan_manual(paradas, vehs, params, dep)
        else:
            res = solver.resolver(paradas, vehs, params, dep)
        por_dia[dia.isoformat()] = res
    return {
        "n": cfg["n"],
        "nombre": cfg["nombre"],
        "factor": factor,
        "vehiculos": cfg["vehiculos"],
        "pedidos_generados": len(pedidos),
        "cajas_generadas": sum(p.cajas for p in pedidos),
        "por_dia": por_dia,
        "semana": _agregar(por_dia),
    }


def calcular_todos(session: Session, usuario: str) -> list[Escenario]:
    factor = utils.param_float(session, "factor_demanda_escenario", 1.2)
    modelo = service_time.modelo_actual(session)
    out = []
    ahora = config.now()
    for cfg in ESCENARIOS:
        res = calcular_escenario(session, cfg, factor, modelo)
        e = Escenario(
            nombre=f"{cfg['n']}. {cfg['nombre']}",
            tipo=cfg["tipo"],
            fecha_inicio=SEMANA[0],
            dias=len(SEMANA),
            factor_demanda=res["factor"],
            vehiculos=cfg["vehiculos"],
            creado_por=usuario,
            creado_en=ahora,
            resultado_json=res,
            estado="calculado",
        )
        session.add(e)
        out.append(e)
    session.flush()
    audit.log(session, usuario, "calcular_escenarios", "escenarios", ids=[e.id for e in out])
    return out


def ultimos(session: Session) -> list[Escenario]:
    """Último lote de 5 escenarios semanales calculados."""
    ult = session.scalar(select(Escenario).where(Escenario.dias == len(SEMANA)).order_by(Escenario.id.desc()))
    if ult is None:
        return []
    lote = session.scalars(
        select(Escenario).where(Escenario.dias == len(SEMANA), Escenario.creado_en == ult.creado_en).order_by(Escenario.id)
    ).all()
    return list(lote)[-5:]


FILAS = [
    ("km", "Km recorridos", 1),
    ("litros", "Litros de gasóleo", 1),
    ("coste_combustible_eur", "Coste de combustible (€)", 2),
    ("co2_kg", "CO₂ estimado (kg)", 1),
    ("horas_conduccion", "Horas de conducción", 1),
    ("horas_reparto", "Horas de reparto", 1),
    ("paradas", "Paradas", 0),
    ("pedidos_atendidos", "Pedidos atendidos", 0),
    ("aplazados", "Pedidos aplazados", 0),
    ("ocupacion", "Ocupación", None),
    ("cumplimiento_ventanas", "Cumplimiento de ventanas", None),
    ("paradas_urbanas_tras_14", "Paradas urbanas después de las 14:00", 0),
    ("coste_total_eur", "Coste total (€)", 2),
    ("coste_por_entrega_eur", "Coste por entrega (€)", 2),
]


def tabla_comparativa(escenarios: list[Escenario]) -> list[dict]:
    if not escenarios:
        return []
    base = escenarios[0].resultado_json["semana"]
    filas = []
    for clave, etiqueta, dec in FILAS:
        celdas = []
        for e in escenarios:
            v = e.resultado_json["semana"].get(clave)
            b = base.get(clave)
            diff = None if v is None or b is None else v - b
            pct = None if diff is None or not b else diff / b
            celdas.append({"valor": v, "diff": diff, "pct": pct})
        filas.append({"clave": clave, "etiqueta": etiqueta, "dec": dec, "celdas": celdas})
    return filas


def aprobar_propuesta(session: Session, e: Escenario, usuario: str) -> None:
    e.estado = "propuesta_aprobada"
    e.aprobado_por = usuario
    e.aprobado_en = config.now()
    audit.log(session, usuario, "marcar_escenario_propuesta", f"escenario:{e.id}")


__all__ = ["generar_pedidos", "calcular_todos", "ultimos", "tabla_comparativa", "TEXTO_NO_DECISION", "datetime"]
