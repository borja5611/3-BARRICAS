"""v3 · Captación por densidad de ruta (/captacion, gerencia y comercial)."""

from __future__ import annotations

import csv
import io
import json

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, auth, utils
from ..db import get_session
from ..models import Prospecto, Usuario
from ..prospects.extract import TEXTO_FIJO
from ..web_public.content import crear_alta
from .templating import json_para_script, render

router = APIRouter()
ESTADOS = ["nuevo", "contactado", "descartado", "cliente"]
TIPO_ALTA = {"restaurante": "restaurante", "hotel": "hotel", "cafetería": "cafeteria", "bar": "bar", "bar de vinos": "bar", "tienda de vinos": "vinoteca"}


def _enlace_maps(p: Prospecto) -> str:
    return f"https://www.google.com/maps/search/?api=1&query={p.lat:.6f},{p.lon:.6f}"


@router.get("/captacion")
def captacion(request: Request, estado: str = "", ruta: str = "", user: Usuario = Depends(auth.require_route("/captacion")), session: Session = Depends(get_session)):
    q = select(Prospecto)
    if estado in ESTADOS:
        q = q.where(Prospecto.estado == estado)
    if ruta:
        q = q.where(Prospecto.ruta_sugerida == ruta)
    lista = session.scalars(q.order_by(Prospecto.puntuacion.desc()).limit(500)).all()
    puntos = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"nombre": p.nombre, "tipo": p.tipo, "desvio_min": p.desvio_min, "puntuacion": p.puntuacion},
         "geometry": {"type": "Point", "coordinates": [p.lon, p.lat]}} for p in lista[:300]]}
    return render(
        request,
        "interno/captacion.html",
        lista=lista,
        dias=utils.DIAS,
        estados=ESTADOS,
        estado=estado,
        ruta=ruta,
        texto=TEXTO_FIJO,
        enlace_maps=_enlace_maps,
        puntos_json=json_para_script(puntos),
        mensaje_ok=request.query_params.get("ok"),
    )


@router.get("/captacion.csv")
def captacion_csv(user: Usuario = Depends(auth.require_route("/captacion")), session: Session = Depends(get_session)):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["osm_id", "nombre", "tipo", "cocina", "municipio", "direccion", "dia_sugerido", "ruta_sugerida", "desvio_min", "puntuacion", "web", "telefono_publico", "horario", "estado", "nota", "google_maps", "fuente"])
    for p in session.scalars(select(Prospecto).order_by(Prospecto.puntuacion.desc())):
        dia = utils.DIAS[p.dia_sugerido] if p.dia_sugerido is not None else ""
        w.writerow([p.osm_id, p.nombre, p.tipo, p.cocina, p.municipio, p.direccion, dia, p.ruta_sugerida or "", utils.num_es(p.desvio_min, 1), utils.num_es(p.puntuacion, 1),
                    p.web, p.telefono_publico, p.horario, p.estado, p.nota, _enlace_maps(p), "OpenStreetMap (ODbL)"])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="captacion.csv"'})


@router.post("/captacion/{osm_id}")
def actualizar(osm_id: str, estado: str = Form(...), nota: str = Form(""), user: Usuario = Depends(auth.require_route("/captacion")), session: Session = Depends(get_session)):
    p = session.get(Prospecto, osm_id)
    if p is None:
        raise HTTPException(404)
    if estado not in ESTADOS:
        raise HTTPException(422, "Estado no válido.")
    if estado == "cliente":
        return RedirectResponse(f"/captacion/{osm_id}/cliente", status_code=307)
    antes = p.estado
    p.estado = estado
    p.nota = nota.strip()[:1000]
    audit.log(session, user.usuario, "actualizar_prospecto", f"prospecto:{osm_id}", de=antes, a=estado)
    session.commit()
    return RedirectResponse("/captacion?ok=Prospecto actualizado", status_code=303)


@router.post("/captacion/{osm_id}/cliente")
def pasar_a_cliente(osm_id: str, user: Usuario = Depends(auth.require_route("/captacion")), session: Session = Depends(get_session)):
    """Abre el alta de cliente de la v2 con los datos del prospecto precargados."""
    p = session.get(Prospecto, osm_id)
    if p is None:
        raise HTTPException(404)
    alta = crear_alta(session, {
        "nombre_local": p.nombre, "tipo": TIPO_ALTA.get(p.tipo, "otro"), "contacto": "(por confirmar)", "telefono": p.telefono_publico,
        "email": "", "direccion": p.direccion or "(por confirmar)", "municipio": p.municipio or "(por confirmar)",
        "mensaje": f"Prospecto de captación {p.osm_id} (OpenStreetMap, ODbL). Ruta sugerida {p.ruta_sugerida} el {utils.DIAS[p.dia_sugerido] if p.dia_sugerido is not None else '—'}; desvío {utils.num_es(p.desvio_min, 0)} min. Web: {p.web or '—'}.",
        "origen": f"captacion:{p.osm_id}",
    })
    p.estado = "cliente"
    audit.log(session, user.usuario, "prospecto_a_cliente", f"prospecto:{osm_id}", alta=alta.id)
    session.commit()
    destino = "/altas" if user.rol in auth.ROUTE_ROLES["/altas"] else "/captacion"
    return RedirectResponse(f"{destino}?ok=Alta de cliente creada con los datos de {p.nombre}", status_code=303)


__all__ = ["router", "json"]
