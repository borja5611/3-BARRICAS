"""v4 · H7: GPS durante el reparto y «Rutas en vivo» (sondeo cada 15 s, sin WebSockets)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth, config, utils
from ..db import get_session
from ..models import PlanV3, RutaPlantilla, Usuario
from ..routing_v3 import enlaces, vivo
from .routes_v3_rutas import fecha_param
from .routes_v4_conductor import CORS
from .templating import json_para_script, render

router = APIRouter()
requiere_vivo = auth.require_roles("almacen", "gerencia", "administracion")


async def _lote(request: Request) -> list[dict]:
    try:
        datos = await request.json()
    except ValueError:
        return []
    lote = datos.get("posiciones") if isinstance(datos, dict) else datos
    return lote if isinstance(lote, list) else []


@router.post("/c/{token}/gps")
async def gps_token(token: str, request: Request, session: Session = Depends(get_session)):
    r = enlaces.validar(session, token)
    if r is None:
        return JSONResponse({"detail": "Not Found"}, status_code=404, headers=CORS)
    try:
        res = vivo.registrar_posiciones(session, r[0], await _lote(request))
    except vivo.GpsNoPermitido as exc:
        session.rollback()
        return JSONResponse({"error": str(exc), "parar": True}, status_code=403, headers=CORS)
    session.commit()
    return JSONResponse(res, headers=CORS)


@router.post("/conductor/gps")
async def gps_conductor(request: Request, user: Usuario = Depends(auth.require_route("/conductor")), session: Session = Depends(get_session)):
    rutas = [rp.codigo for rp in session.scalars(select(RutaPlantilla).where(RutaPlantilla.vehiculo_codigo == user.vehiculo_codigo))]
    plan = session.scalar(select(PlanV3).where(PlanV3.fecha == config.today(), PlanV3.ruta_codigo.in_(rutas), PlanV3.estado.in_(["aprobado", "en_curso"])))
    if plan is None:
        return JSONResponse({"error": "No tienes una ruta abierta hoy.", "parar": True}, status_code=409)
    try:
        res = vivo.registrar_posiciones(session, plan, await _lote(request))
    except vivo.GpsNoPermitido as exc:
        session.rollback()
        return JSONResponse({"error": str(exc), "parar": True}, status_code=403)
    session.commit()
    return JSONResponse(res)


@router.get("/api/rutas/vivo")
def api_vivo(fecha: str = "", user: Usuario = Depends(requiere_vivo), session: Session = Depends(get_session)):
    f = fecha_param(fecha) if fecha else config.today()
    return JSONResponse({"fecha": f.isoformat(), "hora": config.now().strftime("%H:%M:%S"), "rutas": vivo.vivo(session, f)})


@router.get("/rutas/vivo")
def pagina_vivo(request: Request, fecha: str = "", user: Usuario = Depends(auth.require_route("/rutas/vivo")), session: Session = Depends(get_session)):
    f = fecha_param(fecha) if fecha else config.today()
    datos = {"fecha": f.isoformat(), "hora": config.now().strftime("%H:%M:%S"), "rutas": vivo.vivo(session, f)}
    return render(request, "interno/rutas_vivo.html", fecha=f, datos_json=json_para_script(datos),
                  gps=utils.param(session, "gps_habilitado", "1") == "1", puede_avisar=user.rol in ("almacen", "administracion", "gerencia"),
                  mensaje_ok=request.query_params.get("ok"), mensaje_error=request.query_params.get("error"))


@router.post("/rutas/vivo/aviso")
def aviso_retraso(plan: int = Form(...), parada: int = Form(...), user: Usuario = Depends(requiere_vivo), session: Session = Depends(get_session)):
    p = session.get(PlanV3, plan)
    if p is None:
        raise HTTPException(404)
    ok = vivo.crear_aviso_retraso(session, p, parada, user.usuario)
    session.commit()
    msg = "ok=Aviso simulado creado en la bandeja de salida" if ok else "error=No se ha podido crear el aviso (la parada ya está hecha)"
    return RedirectResponse(f"/rutas/vivo?fecha={p.fecha.isoformat()}&{msg}", status_code=303)
