"""Planes v3: pedidos → paradas, cálculo con la versión de motor campeona, guardado y aprobación.

Aprobar un `plan_v3` (jefe de almacén) genera también el `plan_reparto` de la v2 con sus `parada`, de modo
que la hoja del conductor, la firma, el albarán digital y los avisos de franja de la v2 siguen funcionando.
"""

from __future__ import annotations

import json
import threading
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, config, utils
from ..geo import grafo as grafo_mod
from ..geo import snap, td_matrix, zbe
from ..geo.router import Router
from ..logistics import service_time
from ..models import (
    Cliente,
    ClienteDia,
    NodoCliente,
    Parada,
    ParadaV3,
    Pedido,
    PlanReparto,
    PlanV3,
    RutaPlantilla,
    Vehiculo,
    VersionMotor,
)
from ..traffic import perfil as perfiles
from . import optimizer
from .schemas import PlanV3Out, TramoPlan

ESTADOS_PEDIDO_PLAN = ("CONFIRMADO",)
ALGETE = (40.5970, -3.4970)


# ---------------------------------------------------------------------------
# Contexto: grafo, perfil, corrección y router (cacheados)
# ---------------------------------------------------------------------------


@dataclass
class Contexto:
    g: grafo_mod.Grafo
    perfil: perfiles.Perfil
    correccion: object | None
    version_motor: str
    segundos: float
    calendario: int
    sin_mejora: int | None = None  # v4 (11.12): el del campeón manda en el plan diario


_routers: dict[tuple, Router] = {}
_lock = threading.Lock()


def router_para(ctx: Contexto, fecha: date) -> Router:
    clave = (str(ctx.g.dir), ctx.g.version, ctx.perfil.version, perfiles.tipo_dia(fecha))
    with _lock:
        r = _routers.get(clave)
        if r is None:
            r = td_matrix.router_con_trafico(ctx.g, ctx.perfil, fecha)
            _routers[clave] = r
        return r


def motor_campeon(session: Session) -> VersionMotor | None:
    return session.scalar(select(VersionMotor).where(VersionMotor.estado == "campeon").order_by(VersionMotor.id.desc()))


def contexto(session: Session) -> Contexto:
    """Componentes de la versión de motor campeona (perfil de tráfico, corrección por tramos, segundos)."""
    g = grafo_mod.cargar(grafo_mod.directorio())
    v = motor_campeon(session)
    comp = (v.componentes_json or {}) if v else {}
    perfil = _perfil_por_version(comp.get("perfil_trafico"))
    correccion = None
    ruta_corr = comp.get("correccion_tramos")
    if ruta_corr:
        try:
            from ..traffic import leg_learning

            correccion = leg_learning.cargar_correccion(Path(ruta_corr))
        except Exception:  # noqa: BLE001 - sin corrección si el fichero no está
            correccion = None
    # v4 (11.8): la corrección solo se aplica sobre el perfil con el que se aprendió
    if correccion is not None and getattr(correccion, "perfil_ref", None) != referencia_perfil(perfil):
        correccion = None
    segundos = float(comp.get("segundos_optimizacion") or utils.param_float(session, "segundos_optimizacion", 20))
    sin_mejora = comp.get("sin_mejora")
    return Contexto(g, perfil, correccion, v.nombre if v else "motor", segundos, int(comp.get("calendario") or 1) if str(comp.get("calendario") or "1").isdigit() else 1,
                    int(sin_mejora) if sin_mejora else None)


def _perfil_por_version(version: str | None) -> perfiles.Perfil:
    if not version or version == perfiles.VERSION_DEFECTO:
        return perfiles.perfil_defecto() if version else perfiles.perfil_activo()
    f = perfiles.fichero_de_version(version)
    if f is not None:
        return perfiles.cargar(f)
    return perfiles.perfil_activo()


def referencia_perfil(perfil: perfiles.Perfil) -> dict:
    return {"nombre": perfil.version, "hash": perfiles.huella(perfil)}


# ---------------------------------------------------------------------------
# Datos de una ruta y un día
# ---------------------------------------------------------------------------


def rutas(session: Session) -> list[RutaPlantilla]:
    return list(session.scalars(select(RutaPlantilla).where(RutaPlantilla.activa.is_(True)).order_by(RutaPlantilla.codigo.desc())))


def ruta_de_clientes(session: Session) -> dict[str, str]:
    out: dict[str, str] = {}
    for cd in session.scalars(select(ClienteDia).order_by(ClienteDia.dia_semana)):
        out.setdefault(cd.cliente_codigo, cd.ruta_codigo)
    return out


def nodo_de(session: Session, g: grafo_mod.Grafo, cliente: Cliente) -> tuple[int, float, float]:
    """Índice del nodo del grafo del cliente (de `nodo_cliente` si es del mismo grafo; si no, se ajusta)."""
    nc = session.get(NodoCliente, cliente.codigo)
    if nc is not None:
        idx = _indice_osm(g, nc.nodo_osm)
        if idx is not None:
            return idx, nc.lat_snap, nc.lon_snap
    aj = snap.ajustar(g, cliente.lat, cliente.lon)
    return aj.nodo, aj.lat, aj.lon


_indices: dict[str, dict[int, int]] = {}


def _indice_osm(g: grafo_mod.Grafo, osm: int) -> int | None:
    clave = g.version + str(g.dir)
    if clave not in _indices:
        _indices[clave] = {int(x): i for i, x in enumerate(g.osm_id.tolist())}
    return _indices[clave].get(int(osm))


def pedidos_ruta(session: Session, fecha: date, ruta: str) -> list[Pedido]:
    rdc = ruta_de_clientes(session)
    peds = session.scalars(select(Pedido).where(Pedido.estado.in_(ESTADOS_PEDIDO_PLAN), Pedido.fecha_entrega == fecha).order_by(Pedido.id)).all()
    return [p for p in peds if rdc.get(p.cliente_codigo) == ruta]


def paradas_ruta(session: Session, fecha: date, ruta: str, ctx: Contexto, pedidos: list[Pedido] | None = None) -> list[optimizer.ParadaIn]:
    pedidos = pedidos if pedidos is not None else pedidos_ruta(session, fecha, ruta)
    params = utils.all_params(session)
    modelo = service_time.modelo_actual(session)
    zonas_zbe = zbe.zonas()
    por_cliente: dict[str, list[Pedido]] = defaultdict(list)
    for p in pedidos:
        por_cliente[p.cliente_codigo].append(p)
    out = []
    for codigo, ps in sorted(por_cliente.items()):
        c = ps[0].cliente
        nodo, la, lo = nodo_de(session, ctx.g, c)
        anillo = int(ctx.g.anillo_nodo[nodo])
        cajas = sum(p.total_cajas for p in ps)
        urgente = any(p.urgente for p in ps)
        out.append(optimizer.ParadaIn(
            cliente=codigo, nombre=c.nombre, nodo=nodo, lat=la, lon=lo, anillo=anillo, cajas=cajas,
            ventana_ini=utils.hhmm_to_min(c.ventana_inicio), ventana_fin=utils.hhmm_to_min(c.ventana_fin),
            dura=c.tipo == "hotel" or urgente,
            aparcar_min=float(params.get(f"aparcar_A{anillo}", [7, 5, 3, 2][anillo])),
            descarga_min=modelo.predecir(cajas, c.acceso, c.tipo, fecha.weekday()),
            zbe=zbe.en_zbe(la, lo, zonas_zbe) or zbe.en_zbe(c.lat, c.lon, zonas_zbe),
            pedidos=[p.id for p in ps], numeros=[p.numero for p in ps], urgente=urgente,
        ))
    return out


def config_ruta(session: Session, fecha: date, ruta: str, ctx: Contexto, salida: str | None = None, segundos: float | None = None) -> optimizer.ConfigRuta:
    rp = session.get(RutaPlantilla, ruta)
    if rp is None:
        raise HTTPException(404, "Ruta no encontrada.")
    v = session.get(Vehiculo, rp.vehiculo_codigo)
    params = utils.all_params(session)
    salida_min = utils.hhmm_to_min(salida) if salida else utils.hhmm_to_min(params.get("llegada_conductor_algete", "07:00")) + float(params.get("minutos_preparacion_carga", 40))
    fin_tipo = params.get("fin_ruta", "almacen")
    alg = snap.ajustar(ctx.g, *ALGETE).nodo
    nodo_fin, fin_punto = None, None
    if fin_tipo == "punto":
        try:
            fin_punto = (float(params["fin_ruta_lat"]), float(params["fin_ruta_lon"]))
            nodo_fin = snap.ajustar(ctx.g, *fin_punto).nodo
        except (KeyError, ValueError):
            fin_tipo = "almacen"
    return optimizer.ConfigRuta(
        ruta=ruta, fecha=fecha, vehiculo=v.codigo, vehiculo_nombre=v.nombre, etiqueta=v.etiqueta_dgt,
        capacidad=int(float(params.get("capacidad_furgoneta_cajas", v.capacidad_cajas))),
        salida_min=salida_min, fin_tipo=fin_tipo, fin_jornada_min=utils.hhmm_to_min(params.get("fin_jornada_max", "15:30")),
        coste_km=float(params.get("coste_km", 0.25)), coste_hora=float(params.get("coste_hora_conductor", 18)),
        litros_100km=float(params.get("litros_100km", 9)), penalizacion_recarga=float(params.get("penalizacion_vuelta_extra_eur", 80)),
        minutos_recarga=float(params.get("minutos_carga_deposito", 20)),
        segundos=segundos if segundos is not None else min(ctx.segundos, config.settings.solver_seconds * 2),
        sin_mejora=ctx.sin_mejora or config.settings.solver_no_improvement,
        nodo_algete=alg, algete=ALGETE, nodo_fin=nodo_fin, fin_punto=fin_punto, version_motor=ctx.version_motor,
    )


# ---------------------------------------------------------------------------
# Cálculo, guardado y lectura
# ---------------------------------------------------------------------------


def calcular_out(session: Session, fecha: date, ruta: str, salida: str | None = None, segundos: float | None = None, ctx: Contexto | None = None) -> PlanV3Out:
    ctx = ctx or contexto(session)
    cfg = config_ruta(session, fecha, ruta, ctx, salida, segundos)
    paradas = paradas_ruta(session, fecha, ruta, ctx)
    return optimizer.optimizar(paradas, cfg, router_para(ctx, fecha), ctx.perfil.version, ctx.correccion)


def plan_de(session: Session, fecha: date, ruta: str) -> PlanV3 | None:
    return session.scalar(
        select(PlanV3).where(PlanV3.fecha == fecha, PlanV3.ruta_codigo == ruta, PlanV3.estado != "cerrado").order_by(PlanV3.id.desc())
    )


def guardar(session: Session, out: PlanV3Out, usuario: str) -> PlanV3:
    fecha = date.fromisoformat(out.fecha)
    plan = plan_de(session, fecha, out.ruta)
    if plan is not None and plan.estado != "borrador":
        raise HTTPException(409, "El plan de esa ruta y ese día ya está aprobado.")
    if plan is None:
        plan = PlanV3(fecha=fecha, ruta_codigo=out.ruta, estado="borrador")
        session.add(plan)
    else:
        plan.paradas.clear()
        session.flush()
    plan.version_motor = out.version_motor
    plan.salida = out.salida
    plan.fin_tipo = out.fin_tipo
    plan.kpis_json = {"kpis": out.kpis.model_dump(), "plan": out.model_dump(exclude={"tramos"})}
    plan.geometria_json = geojson_tramos(out)
    plan.orden_carga_json = out.orden_carga
    session.flush()
    for pp in out.paradas:
        plan.paradas.append(ParadaV3(
            orden=pp.orden, pedido_id=pp.pedidos[0] if pp.pedidos else None, cliente_codigo=pp.cliente, cajas=pp.cajas,
            llegada_prevista=pp.inicio, salida_prevista=pp.salida, ventana_ok=pp.ventana_ok,
            minutos_aparcar=pp.minutos_aparcar, minutos_servicio=pp.minutos_servicio, estado="pendiente",
        ))
    session.flush()
    audit.log(session, usuario, "calcular_plan_v3", f"plan_v3:{plan.id}", fecha=out.fecha, ruta=out.ruta, km=out.kpis.km, paradas=out.kpis.paradas)
    return plan


def calcular(session: Session, fecha: date, ruta: str, usuario: str, salida: str | None = None, segundos: float | None = None) -> PlanV3:
    return guardar(session, calcular_out(session, fecha, ruta, salida, segundos), usuario)


def geojson_tramos(out: PlanV3Out) -> dict:
    feats = []
    for k, t in enumerate(out.tramos):
        feats.append({
            "type": "Feature",
            "properties": {"tramo": k, "desde": t.desde, "hasta": t.hasta, "salida": t.salida, "llegada": t.llegada, "minutos": t.minutos, "km": t.km, "franja": t.franja, "factores": t.factores},
            "geometry": {"type": "LineString", "coordinates": t.coords or []},
        })
    return {"type": "FeatureCollection", "features": feats}


def leer_out(plan: PlanV3) -> PlanV3Out:
    data = dict((plan.kpis_json or {}).get("plan") or {})
    tramos = []
    for f in (plan.geometria_json or {}).get("features", []):
        pr = f["properties"]
        tramos.append(TramoPlan(desde=pr["desde"], hasta=pr["hasta"], salida=pr["salida"], llegada=pr["llegada"], minutos=pr["minutos"],
                                km=pr["km"], franja=pr["franja"], coords=f["geometry"]["coordinates"], factores=pr.get("factores") or []))
    data["tramos"] = tramos
    return PlanV3Out.model_validate(data)


# ---------------------------------------------------------------------------
# Aprobación (almacén): plan v2 para el conductor + avisos de franja
# ---------------------------------------------------------------------------


def aprobar(session: Session, plan: PlanV3, usuario: str) -> int:
    from ..logistics import plan_dia

    if plan.estado != "borrador":
        raise HTTPException(409, "El plan ya está aprobado.")
    out = leer_out(plan)
    if not out.paradas:
        raise HTTPException(409, "El plan no tiene paradas.")
    v2 = PlanReparto(fecha=plan.fecha, estado="borrador")
    session.add(v2)
    session.flush()
    for pp in out.paradas:
        for pid in pp.pedidos:
            ped = session.get(Pedido, pid)
            if ped is None or ped.estado != "CONFIRMADO":
                continue
            v2.paradas.append(Parada(
                vehiculo_codigo=out.vehiculo, vuelta=pp.vuelta, orden=pp.orden, pedido_id=pid, cliente_codigo=pp.cliente,
                llegada_prevista=pp.inicio, estado="pendiente",
            ))
    session.flush()
    avisos = plan_dia.aprobar(session, v2, usuario)
    plan.estado = "aprobado"
    plan.aprobado_por = usuario
    plan.aprobado_en = config.now()
    data = dict(plan.kpis_json or {})
    data["plan_reparto_id"] = v2.id
    plan.kpis_json = data
    audit.log(session, usuario, "aprobar_plan_v3", f"plan_v3:{plan.id}", fecha=plan.fecha.isoformat(), ruta=plan.ruta_codigo, avisos=avisos)
    # v4 (7.5): al aprobar se crea el enlace firmado del conductor (capa B) y, con él, el QR
    from . import enlaces

    enlaces.crear(session, plan, usuario)
    return avisos


def parada_v3_de(session: Session, parada: Parada) -> ParadaV3 | None:
    """ParadaV3 que corresponde a una parada v2 (misma fecha y pedido)."""
    return session.scalar(
        select(ParadaV3).join(PlanV3, ParadaV3.plan_id == PlanV3.id).where(
            PlanV3.fecha == parada.plan.fecha, PlanV3.estado.in_(["aprobado", "en_curso", "cerrado"]), ParadaV3.cliente_codigo == parada.cliente_codigo
        ).order_by(PlanV3.id.desc())
    )


def resumen_json(out: PlanV3Out) -> str:
    return json.dumps(out.model_dump(), ensure_ascii=False)
