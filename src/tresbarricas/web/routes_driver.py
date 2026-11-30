"""App del conductor (/conductor, PWA). No pide ni registra ubicación."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from .. import auth
from ..db import get_session
from ..delivery import epod
from ..delivery.documents.providers import media_type_de
from ..logistics import plan_dia
from ..models import Parada, Usuario, Zona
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


@router.get("/conductor")
def hoja(request: Request, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    plan, paradas = plan_dia.hoja_conductor(session, user.vehiculo_codigo or "")
    zonas = {z.codigo: z.nombre for z in session.query(Zona)}
    return render(
        request,
        "conductor/hoja.html",
        plan=plan,
        paradas=paradas,
        zonas=zonas,
        aviso=AVISO_UBICACION,
        mensaje_ok=request.query_params.get("ok"),
    )


@router.post("/conductor/parada/{parada_id}/camino")
def camino(parada_id: int, request: Request, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    par = _parada(session, user, parada_id)
    inicio, fin = epod.voy_de_camino(session, par, user.usuario)
    session.commit()
    if _wants_json(request):
        return {"ok": True, "franja": [inicio, fin]}
    return RedirectResponse(f"/conductor?ok=Aviso enviado: llegada entre las {inicio} y las {fin}", status_code=303)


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
