"""v3 · Organizador del día (/rutas/manana) y comparación con el orden del conductor (/rutas/comparar)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from .. import auth, utils
from ..db import get_session
from ..models import PlanV3, RutaPlantilla, Usuario
from ..routing_v3 import comparar as comparar_mod
from ..routing_v3 import organizer, planes
from .routes_v3_rutas import fecha_param, plan_geojson
from .templating import render

router = APIRouter()


@router.get("/rutas/manana")
def manana(request: Request, fecha: str = "", user: Usuario = Depends(auth.require_route("/rutas/manana")), session: Session = Depends(get_session)):
    f = fecha_param(fecha)
    tarjetas = []
    for rp in planes.rutas(session):
        plan = planes.plan_de(session, f, rp.codigo)
        out = planes.leer_out(plan) if plan else None
        tarjetas.append({
            "ruta": rp, "plan": plan, "out": out, "pedidos": len(planes.pedidos_ruta(session, f, rp.codigo)),
            "nombres": {p.cliente: p.nombre for p in (out.paradas if out else [])},
        })
    return render(
        request,
        "interno/rutas_manana.html",
        fecha=f,
        tarjetas=tarjetas,
        llamar=organizer.avisos_llamar(session, f),
        corte=utils.param(session, "hora_corte_pedidos", "18:00"),
        puede=auth.can_write(user, "/rutas/manana"),
        mensaje_ok=request.query_params.get("ok"),
        mensaje_error=request.query_params.get("error"),
    )


@router.post("/rutas/manana/organizar")
def organizar(fecha: str = Form(""), user: Usuario = Depends(auth.require_route("/rutas/manana")), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/rutas/manana")
    f = fecha_param(fecha)
    r = organizer.organizar(session, f, user.usuario)
    session.commit()
    msg = f"Día organizado: {len(r.planes)} planes calculados y {len(r.llamar)} clientes a los que llamar"
    if r.errores:
        return RedirectResponse(f"/rutas/manana?fecha={f.isoformat()}&error={'; '.join(r.errores)}", status_code=303)
    return RedirectResponse(f"/rutas/manana?fecha={f.isoformat()}&ok={msg}", status_code=303)


@router.post("/rutas/plan_v3/{plan_id}/aprobar")
def aprobar(plan_id: int, user: Usuario = Depends(auth.require_route("/rutas/manana")), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/rutas/manana")
    p = session.get(PlanV3, plan_id)
    if p is None:
        raise HTTPException(404)
    try:
        n = planes.aprobar(session, p, user.usuario)
    except HTTPException as exc:
        if exc.status_code == 409:
            session.rollback()
            return RedirectResponse(f"/rutas/manana?fecha={p.fecha.isoformat()}&error={exc.detail}", status_code=303)
        raise
    session.commit()
    return RedirectResponse(f"/rutas/manana?fecha={p.fecha.isoformat()}&ok=Plan {p.ruta_codigo} aprobado: hoja del conductor lista y {n} avisos de franja en la bandeja de salida", status_code=303)


# ---------------------------------------------------------------------------
# Comparación (8.3)
# ---------------------------------------------------------------------------


def _rutas_permitidas(session: Session, user: Usuario) -> list[RutaPlantilla]:
    rutas = planes.rutas(session)
    if user.rol == "conductor":
        rutas = [r for r in rutas if r.vehiculo_codigo == user.vehiculo_codigo]
    return rutas


@router.get("/rutas/comparar")
def comparar(request: Request, fecha: str = "", ruta: str = "", user: Usuario = Depends(auth.require_route("/rutas/comparar")), session: Session = Depends(get_session)):
    f = fecha_param(fecha)
    rutas = _rutas_permitidas(session, user)
    if ruta and user.rol == "conductor" and ruta not in {r.codigo for r in rutas}:
        raise HTTPException(403, "Solo puedes ordenar la ruta de tu furgoneta.")
    if not ruta:
        ruta = rutas[0].codigo if rutas else ""
    pedidos = comparar_mod.pedidos_fecha(session, f, ruta)
    clientes = sorted({p.cliente_codigo: p.cliente for p in pedidos}.values(), key=lambda c: c.nombre)
    oh = comparar_mod.orden_habitual(session, f, ruta)
    if oh is not None:
        orden = [c for c in oh.secuencia_json if any(x.codigo == c for x in clientes)]
        orden += [c.codigo for c in clientes if c.codigo not in orden]
    else:
        orden = [c.codigo for c in clientes]
    por_codigo = {c.codigo: c for c in clientes}
    comp = comparar_mod.comparar(session, f, ruta, orden, geometria=False) if (oh is not None and clientes) else None
    return render(
        request,
        "interno/rutas_comparar.html",
        fecha=f,
        ruta=ruta,
        rutas=rutas,
        lista=[por_codigo[c] for c in orden if c in por_codigo],
        oh=oh,
        comp=comp,
        mensaje_ok=request.query_params.get("ok"),
    )


@router.post("/rutas/comparar")
def guardar_orden(
    fecha: str = Form(...),
    ruta: str = Form(...),
    secuencia: str = Form(...),
    user: Usuario = Depends(auth.require_route("/rutas/comparar")),
    session: Session = Depends(get_session),
):
    f = fecha_param(fecha)
    if user.rol == "conductor" and ruta not in {r.codigo for r in _rutas_permitidas(session, user)}:
        raise HTTPException(403, "Solo puedes ordenar la ruta de tu furgoneta.")
    validos = {p.cliente_codigo for p in comparar_mod.pedidos_fecha(session, f, ruta)}
    orden = [c.strip() for c in secuencia.split(",") if c.strip() in validos]
    if not orden:
        raise HTTPException(422, "El orden no contiene paradas de ese día.")
    comparar_mod.guardar_orden(session, f, ruta, orden, user.usuario)
    session.commit()
    return RedirectResponse(f"/rutas/comparar?fecha={f.isoformat()}&ruta={ruta}&ok=Orden guardado: comparación calculada", status_code=303)


@router.get("/api/rutas/plan/{plan_id}/habitual.geojson")
def habitual_geojson(plan_id: int, user: Usuario = Depends(auth.require_roles("gerencia", "almacen")), session: Session = Depends(get_session)):
    p = session.get(PlanV3, plan_id)
    if p is None:
        raise HTTPException(404)
    oh = comparar_mod.orden_habitual(session, p.fecha, p.ruta_codigo)
    if oh is None:
        raise HTTPException(404, "No hay orden del conductor para ese día.")
    comp = comparar_mod.comparar(session, p.fecha, p.ruta_codigo, oh.secuencia_json)
    if comp is None:
        raise HTTPException(404)
    return JSONResponse(plan_geojson(comp.conductor), media_type="application/geo+json")


__all__ = ["router", "date"]
