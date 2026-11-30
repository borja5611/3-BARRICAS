"""App del conductor (/conductor, PWA). No pide ni registra ubicación."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from .. import auth, config
from ..db import get_session
from ..delivery import epod
from ..delivery.documents.providers import media_type_de
from ..logistics import plan_dia
from ..models import NodoCliente, Parada, PlanV3, RutaPlantilla, Usuario, Zona
from ..routing_v3 import navegacion, registro
from .templating import render

router = APIRouter()
requiere = auth.require_route("/conductor")
AVISO_UBICACION = "Esta app no registra tu ubicación."


def _parada(session: Session, user: Usuario, parada_id: int) -> Parada:
    par = session.get(Parada, parada_id)
    if par is None:
        raise HTTPException(404)
    if par.vehiculo_codigo != user.vehiculo_codigo:
        raise HTTPException(403, "Esta parada no es de tu furgoneta.")
    return par


def _wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


def _coordenadas(session: Session, par: Parada) -> tuple[float, float]:
    """Punto de la calle ajustado al mapa si existe (mejor para navegar); si no, el del cliente."""
    nc = session.get(NodoCliente, par.cliente_codigo)
    return (nc.lat_snap, nc.lon_snap) if nc is not None else (par.cliente.lat, par.cliente.lon)


def _plan_v3(session: Session, plan, vehiculo: str) -> PlanV3 | None:
    if plan is None:
        return None
    rutas = [r.codigo for r in session.query(RutaPlantilla).filter(RutaPlantilla.vehiculo_codigo == vehiculo)]
    if not rutas:
        return None
    return (
        session.query(PlanV3)
        .filter(PlanV3.fecha == plan.fecha, PlanV3.ruta_codigo.in_(rutas), PlanV3.estado.in_(["aprobado", "en_curso", "cerrado"]))
        .order_by(PlanV3.id.desc())
        .first()
    )


@router.get("/conductor")
def hoja(request: Request, conduciendo: int = 0, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    plan, paradas = plan_dia.hoja_conductor(session, user.vehiculo_codigo or "")
    zonas = {z.codigo: z.nombre for z in session.query(Zona)}
    nav = {par.id: navegacion.enlaces(*_coordenadas(session, par)) for par in paradas}
    pendientes = [p for p in paradas if p.estado in {"pendiente", "en_camino"}]
    siguiente = pendientes[0] if pendientes else None
    plan_v3 = _plan_v3(session, plan, user.vehiculo_codigo or "")
    algete = session.get(Zona, "ALG")
    puntos = ([(algete.lat, algete.lon)] if algete else []) + [_coordenadas(session, p) for p in paradas]
    if algete and (plan_v3 is None or plan_v3.fin_tipo == "almacen"):
        puntos.append((algete.lat, algete.lon))
    en_marcha = next((p for p in paradas if p.id == conduciendo and p.estado == "en_camino"), None)
    return render(
        request,
        "conductor/hoja.html",
        plan=plan,
        paradas=paradas,
        zonas=zonas,
        aviso=AVISO_UBICACION,
        mensaje_ok=request.query_params.get("ok"),
        nav=nav,
        siguiente=siguiente,
        tramos_google=navegacion.tramos_google(puntos) if paradas else [],
        plan_v3=plan_v3,
        conduciendo=en_marcha,
    )


@router.post("/conductor/parada/{parada_id}/camino")
def camino(parada_id: int, request: Request, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    par = _parada(session, user, parada_id)
    inicio, fin = epod.voy_de_camino(session, par, user.usuario)
    registro.voy_de_camino(session, par, config.now())
    session.commit()
    if _wants_json(request):
        return {"ok": True, "franja": [inicio, fin]}
    return RedirectResponse(f"/conductor?conduciendo={par.id}&ok=Aviso enviado: llegada entre las {inicio} y las {fin}", status_code=303)


@router.get("/conductor/parada/{parada_id}")
def formulario(parada_id: int, request: Request, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    par = _parada(session, user, parada_id)
    return render(request, "conductor/entregar.html", par=par, incidencias=epod.INCIDENCIAS, aviso=AVISO_UBICACION)


@router.post("/conductor/parada/{parada_id}/entregar")
async def entregar(
    parada_id: int,
    request: Request,
    user: Usuario = Depends(requiere),
    session: Session = Depends(get_session),
):
    par = _parada(session, user, parada_id)
    form = await request.form()
    entregado = {}
    for k, v in form.items():
        if k.startswith("cajas:"):
            try:
                entregado[k[6:]] = int(str(v))
            except ValueError:
                raise HTTPException(422, "Cantidad no válida.") from None
    foto = form.get("foto")
    foto_bytes = None
    if foto is not None and hasattr(foto, "read") and getattr(foto, "filename", ""):
        foto_bytes = await foto.read()
        if len(foto_bytes) > 10 * 1024 * 1024 or media_type_de(foto_bytes) is None:
            raise HTTPException(422, "La foto debe ser PNG, JPG o WebP de menos de 10 MB.")
    entrega = epod.registrar_entrega(
        session,
        par,
        user.usuario,
        receptor=str(form.get("receptor") or ""),
        firma=str(form.get("firma") or ""),
        entregado=entregado,
        incidencia=str(form.get("incidencia") or "ninguna"),
        observaciones=str(form.get("observaciones") or ""),
        foto=foto_bytes,
    )
    registro.entrega(session, par, entrega.registrada_en)
    session.commit()
    if _wants_json(request):
        return JSONResponse({"ok": True, "albaran": epod.numero_albaran(entrega), "estado": par.estado})
    return RedirectResponse(f"/conductor?ok=Entrega registrada · albarán {epod.numero_albaran(entrega)}", status_code=303)


@router.get("/conductor/manifest.webmanifest")
def manifest():
    data = {
        "name": "3Barricas · Conductor",
        "short_name": "Conductor",
        "start_url": "/conductor",
        "scope": "/conductor",
        "display": "standalone",
        "background_color": "#fafaf7",
        "theme_color": "#6b1e2e",
        "lang": "es-ES",
        "icons": [{"src": "/static/icono.svg", "sizes": "any", "type": "image/svg+xml"}],
    }
    return Response(json.dumps(data, ensure_ascii=False), media_type="application/manifest+json")


__all__ = ["router", "File", "Form", "UploadFile"]
