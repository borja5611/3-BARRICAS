"""v4 · H8: Preparación y carga (10.4, pensada para tablet en la nave) y Flota y conductores (10.6).

- Orden de carga inverso al de reparto: lo último que se entrega entra primero (fondo de la furgoneta).
- Lista de preparación por artículo y bodega con la suma del día.
- Casillas «cargado» por parada, etiquetas A4 (8 por hoja) y «Salida de ruta» (plan en ruta + hora real).
- Flota: matrícula, capacidad (supuesto), etiqueta DGT, ITV y seguro con aviso a 30 días. Conductores: nombre,
  usuario y ruta habitual. **Sin** métricas de rendimiento por conductor (9.1).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, auth, config, utils
from ..db import get_session
from ..models import Articulo, Bodega, CargaParada, ParadaV3, Pedido, PlanV3, RutaPlantilla, Usuario, Vehiculo
from ..routing_v3 import planes
from .templating import render

router = APIRouter()
requiere_carga = auth.require_route("/almacen/carga")
requiere_flota = auth.require_route("/ajustes/flota")


def _fecha(valor: str) -> date:
    try:
        return date.fromisoformat(valor) if valor else config.today()
    except ValueError:
        raise HTTPException(422, "Fecha no válida.") from None


def carga_de_plan(session: Session, plan: PlanV3) -> dict:
    out = planes.leer_out(plan)
    pedidos_por_cliente = {p.cliente: p.pedidos for p in out.paradas}
    cargadas = {c.parada_id: c for c in session.scalars(select(CargaParada).where(CargaParada.plan_id == plan.id, CargaParada.anulado_ts.is_(None)))}
    paradas = sorted(plan.paradas, key=lambda p: p.orden, reverse=True)  # inverso al reparto
    filas = []
    for k, pv in enumerate(paradas, start=1):
        lineas = []
        for pid in pedidos_por_cliente.get(pv.cliente_codigo, [pv.pedido_id] if pv.pedido_id else []):
            ped = session.get(Pedido, pid)
            if ped is None:
                continue
            lineas += [(lp.bultos, lp.articulo.denominacion) for lp in ped.lineas]
        nombre = next((p.nombre for p in out.paradas if p.cliente == pv.cliente_codigo), pv.cliente_codigo)
        filas.append({"posicion": k, "pv": pv, "nombre": nombre, "lineas": lineas, "cargada": pv.id in cargadas})
    return {"plan": plan, "out": out, "filas": filas, "cargadas": len(cargadas), "total": len(filas),
            "todo": len(cargadas) >= len(filas) and bool(filas), "salida": plan.salida_real_ts}


def lista_preparacion(session: Session, planes_dia: list[PlanV3]) -> list[dict]:
    suma: dict[tuple[str, str], int] = defaultdict(int)
    for plan in planes_dia:
        for pp in planes.leer_out(plan).paradas:
            for pid in pp.pedidos:
                ped = session.get(Pedido, pid)
                if ped is None:
                    continue
                for lp in ped.lineas:
                    suma[(lp.articulo.bodega_codigo, lp.articulo_codigo)] += lp.bultos
    bodegas = {b.codigo: b.nombre for b in session.scalars(select(Bodega))}
    arts = {a.codigo: a for a in session.scalars(select(Articulo))}
    return [{"bodega": bodegas.get(b, b), "articulo": a, "denominacion": arts[a].denominacion if a in arts else a, "cajas": n}
            for (b, a), n in sorted(suma.items(), key=lambda x: (bodegas.get(x[0][0], ""), x[0][1]))]


def _planes_aprobados(session: Session, f: date) -> list[PlanV3]:
    return list(session.scalars(select(PlanV3).where(PlanV3.fecha == f, PlanV3.estado.in_(["aprobado", "en_curso", "cerrado"])).order_by(PlanV3.ruta_codigo)))


@router.get("/almacen/carga")
def carga(request: Request, fecha: str = "", user: Usuario = Depends(requiere_carga), session: Session = Depends(get_session)):
    f = _fecha(fecha)
    ps = _planes_aprobados(session, f)
    return render(request, "interno/almacen_carga.html", fecha=f, rutas=[carga_de_plan(session, p) for p in ps], preparacion=lista_preparacion(session, ps),
                  puede=user.rol == "almacen", mensaje_ok=request.query_params.get("ok"), mensaje_error=request.query_params.get("error"))


@router.post("/almacen/carga/{plan_id}/parada/{parada_id}")
def marcar_cargada(plan_id: int, parada_id: int, cargada: str = Form("1"), user: Usuario = Depends(requiere_carga), session: Session = Depends(get_session)):
    if user.rol != "almacen":
        raise HTTPException(403, "Solo almacén marca la carga.")
    pv = session.get(ParadaV3, parada_id)
    if pv is None or pv.plan_id != plan_id:
        raise HTTPException(404)
    actual = session.scalar(select(CargaParada).where(CargaParada.parada_id == parada_id))
    if cargada == "1":
        if actual is None:
            session.add(CargaParada(plan_id=plan_id, parada_id=parada_id, cargado_ts=config.now(), usuario=user.usuario))
        else:
            actual.cargado_ts, actual.usuario, actual.anulado_ts = config.now(), user.usuario, None
    elif actual is not None and actual.anulado_ts is None:
        actual.anulado_ts = config.now()  # desmarcada: queda anotada, no se borra
    session.commit()
    plan = session.get(PlanV3, plan_id)
    return RedirectResponse(f"/almacen/carga?fecha={plan.fecha.isoformat()}#ruta-{plan.ruta_codigo}", status_code=303)


@router.post("/almacen/carga/{plan_id}/salida")
def salida(plan_id: int, forzar: str = Form(""), user: Usuario = Depends(requiere_carga), session: Session = Depends(get_session)):
    if user.rol != "almacen":
        raise HTTPException(403, "Solo almacén marca la salida.")
    plan = session.get(PlanV3, plan_id)
    if plan is None:
        raise HTTPException(404)
    c = carga_de_plan(session, plan)
    if not c["todo"] and forzar != "1":
        return RedirectResponse(f"/almacen/carga?fecha={plan.fecha.isoformat()}&error=Faltan {c['total'] - c['cargadas']} paradas por cargar en {plan.ruta_codigo}. "
                                "Márcalas o confirma la salida igualmente", status_code=303)
    ahora = datetime.combine(plan.fecha, config.now().time())
    plan.salida_real_ts = ahora
    plan.estado = "en_curso"
    datos = dict(plan.kpis_json or {})
    datos["salida_real_algete"] = ahora.isoformat(timespec="seconds")
    plan.kpis_json = datos
    for pp in c["out"].paradas:
        for pid in pp.pedidos:
            ped = session.get(Pedido, pid)
            if ped is not None and ped.estado == "PLANIFICADO":
                ped.estado = "EN_RUTA"
    audit.log(session, user.usuario, "salida_ruta", f"plan_v3:{plan.id}", hora=ahora.strftime("%H:%M"), carga_completa=c["todo"])
    session.commit()
    return RedirectResponse(f"/almacen/carga?fecha={plan.fecha.isoformat()}&ok=Ruta {plan.ruta_codigo} en ruta desde las {ahora:%H:%M}", status_code=303)


@router.get("/almacen/carga/{plan_id}/etiquetas")
def etiquetas(plan_id: int, request: Request, user: Usuario = Depends(requiere_carga), session: Session = Depends(get_session)):
    plan = session.get(PlanV3, plan_id)
    if plan is None:
        raise HTTPException(404)
    c = carga_de_plan(session, plan)
    return render(request, "interno/almacen_etiquetas.html", c=c, filas=sorted(c["filas"], key=lambda x: x["pv"].orden))


# ---------------------------------------------------------------------------
# Flota y conductores
# ---------------------------------------------------------------------------


@router.get("/ajustes/flota")
def flota(request: Request, user: Usuario = Depends(requiere_flota), session: Session = Depends(get_session)):
    hoy = config.today()
    vehiculos = session.scalars(select(Vehiculo).order_by(Vehiculo.codigo)).all()
    rutas = session.scalars(select(RutaPlantilla)).all()
    conductores = []
    for u in session.scalars(select(Usuario).where(Usuario.rol == "conductor").order_by(Usuario.usuario)):
        habitual = [r.codigo for r in rutas if r.conductor_usuario == u.usuario or (u.vehiculo_codigo and r.vehiculo_codigo == u.vehiculo_codigo)]
        conductores.append({"nombre": u.nombre, "usuario": u.usuario, "vehiculo": u.vehiculo_codigo or "—", "ruta": ", ".join(habitual) or "—"})

    def aviso(f: date | None) -> str:
        if f is None:
            return "sin fecha"
        if f < hoy:
            return "caducado"
        return "vence pronto" if f <= hoy + timedelta(days=30) else "en vigor"

    return render(request, "interno/ajustes_flota.html", vehiculos=vehiculos, conductores=conductores, aviso=aviso,
                  capacidad_param=utils.param(session, "capacidad_furgoneta_cajas", "60"), puede=user.rol in ("gerencia", "almacen"),
                  mensaje_ok=request.query_params.get("ok"), mensaje_error=request.query_params.get("error"))


@router.post("/ajustes/flota/{codigo}")
def guardar_vehiculo(codigo: str, matricula: str = Form(""), capacidad_cajas: int = Form(...), etiqueta_dgt: str = Form(""),
                     itv_hasta: str = Form(""), seguro_hasta: str = Form(""), user: Usuario = Depends(requiere_flota), session: Session = Depends(get_session)):
    v = session.get(Vehiculo, codigo)
    if v is None:
        raise HTTPException(404)
    if etiqueta_dgt not in {"0", "B", "C", "ECO", "SIN"} or not 1 <= capacidad_cajas <= 400:
        return RedirectResponse("/ajustes/flota?error=Etiqueta DGT o capacidad no válidas", status_code=303)
    try:
        v.itv_hasta = date.fromisoformat(itv_hasta) if itv_hasta else None
        v.seguro_hasta = date.fromisoformat(seguro_hasta) if seguro_hasta else None
    except ValueError:
        return RedirectResponse("/ajustes/flota?error=Fecha no válida", status_code=303)
    antes = {"matricula": v.matricula, "capacidad": v.capacidad_cajas, "etiqueta": v.etiqueta_dgt}
    v.matricula, v.capacidad_cajas, v.etiqueta_dgt = matricula.strip().upper()[:16], capacidad_cajas, etiqueta_dgt
    audit.log(session, user.usuario, "editar_vehiculo", f"vehiculo:{codigo}", antes=antes, itv=itv_hasta, seguro=seguro_hasta)
    session.commit()
    return RedirectResponse(f"/ajustes/flota?ok=Vehículo {codigo} guardado", status_code=303)
