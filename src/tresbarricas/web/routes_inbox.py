"""Bandeja multicanal (/pedidos/bandeja, rol administración)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth
from ..db import get_session
from ..models import Articulo, MensajeEntrante, Notificacion, Pedido, Usuario
from ..orders import intake, parser
from .templating import render

router = APIRouter()
requiere = auth.require_route("/pedidos/bandeja")


def _mensaje(session: Session, mid: int) -> MensajeEntrante:
    m = session.get(MensajeEntrante, mid)
    if m is None:
        raise HTTPException(404)
    return m


@router.get("/pedidos/bandeja")
def bandeja(request: Request, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    mensajes = session.scalars(select(MensajeEntrante).order_by(MensajeEntrante.recibido_en, MensajeEntrante.id)).all()
    resultados = {}
    for m in mensajes:
        if m.estado in intake.ESTADOS_PENDIENTES and m.interpretacion_json is not None:
            resultados[m.id] = intake.evaluar_mensaje(session, m)
    session.commit()
    return render(
        request,
        "interno/bandeja.html",
        mensajes=mensajes,
        resultados=resultados,
        mensaje_ok=request.query_params.get("ok"),
    )


@router.post("/pedidos/bandeja/demo")
def cargar_demo(user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    ms = intake.cargar_demo(session, user.usuario)
    session.commit()
    return RedirectResponse(f"/pedidos/bandeja?ok=Cargados {len(ms)} mensajes de demostración", status_code=303)


@router.get("/pedidos/bandeja/{mid}")
def mensaje(mid: int, request: Request, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    m = _mensaje(session, mid)
    res = intake.evaluar_mensaje(session, m) if m.estado in intake.ESTADOS_PENDIENTES else None
    session.commit()
    interp = m.interpretacion_json or {}
    destino = None
    if res is not None and res.union_con and res.union_con["tipo"] == "pedido":
        destino = session.get(Pedido, res.union_con["id"])
    sugerencia = None
    sin_concretar = any(lin.get("texto_original") == "lo de siempre" for lin in interp.get("lineas") or [])
    if res is not None and interp.get("es_pedido") and (not interp.get("lineas") or sin_concretar):
        sugerencia = parser.sugerencia_ultimo_pedido(session, interp.get("cliente_detectado"))
    articulos = session.scalars(select(Articulo).where(Articulo.activo.is_(True)).order_by(Articulo.denominacion)).all()
    avisos = session.scalars(select(Notificacion).where(Notificacion.relacion == f"mensaje:{m.id}")).all()
    lineas = list(interp.get("lineas") or [])
    if request.query_params.get("usar") == "sugerencia" and sugerencia is not None:
        lineas = [
            {"texto_original": "(sugerencia)", "articulo_codigo": lp.articulo_codigo, "bultos": lp.bultos, "confianza": 1.0}
            for lp in sugerencia.lineas
        ]
    llamada = segmentos = None
    if interp.get("origen") == "llamada" and interp.get("llamada_id"):
        from ..calls import pipeline as llamadas
        from ..models import Llamada

        llamada = session.get(Llamada, int(interp["llamada_id"]))
        segmentos = llamadas.resaltar(llamada, interp) if llamada else None
    return render(
        request,
        "interno/mensaje.html",
        llamada=llamada,
        segmentos=segmentos,
        m=m,
        interp=interp,
        res=res,
        lineas=lineas,
        articulos=articulos,
        destino=destino,
        sugerencia=sugerencia,
        avisos=avisos,
        pedido=session.get(Pedido, m.pedido_id) if m.pedido_id else None,
        mensaje_ok=request.query_params.get("ok"),
    )


async def _lineas_form(request: Request) -> tuple[list[tuple[str, int]], dict]:
    form = await request.form()
    lineas = []
    i = 0
    while f"art_{i}" in form:
        cod = str(form.get(f"art_{i}") or "").strip()
        try:
            b = int(str(form.get(f"bultos_{i}") or "0"))
        except ValueError:
            raise HTTPException(422, "Cantidad no válida.") from None
        if cod and b > 0:
            lineas.append((cod, b))
        i += 1
    return lineas, form


@router.post("/pedidos/bandeja/{mid}/crear")
async def crear(mid: int, request: Request, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    m = _mensaje(session, mid)
    lineas, form = await _lineas_form(request)
    fecha = None
    if form.get("fecha"):
        try:
            fecha = date.fromisoformat(str(form.get("fecha")))
        except ValueError:
            raise HTTPException(422, "Fecha no válida.") from None
    p = intake.crear_pedido(
        session,
        m,
        lineas,
        user.usuario,
        fecha=fecha,
        urgente=bool(form.get("urgente")),
        observaciones=str(form.get("observaciones") or ""),
        confirmar_ahora=bool(form.get("confirmar")),
    )
    session.commit()
    return RedirectResponse(f"/pedidos/bandeja?ok=Mensaje convertido en el pedido {p.numero} ({p.estado.lower().replace('_', ' ')})", status_code=303)


@router.post("/pedidos/bandeja/{mid}/unir")
async def unir(mid: int, request: Request, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    m = _mensaje(session, mid)
    lineas, form = await _lineas_form(request)
    destino = session.get(Pedido, int(str(form.get("pedido_id") or 0)))
    if destino is None:
        raise HTTPException(404)
    intake.unir_con_pedido(session, m, destino, lineas, user.usuario)
    session.commit()
    return RedirectResponse(f"/pedidos/bandeja?ok=Mensaje unido al pedido {destino.numero}", status_code=303)


@router.post("/pedidos/bandeja/{mid}/aclaracion")
def aclaracion(mid: int, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    m = _mensaje(session, mid)
    n = intake.pedir_aclaracion(session, m, user.usuario)
    session.commit()
    estado = "en la bandeja de salida" if n.estado == "en_bandeja" else "registrada (sin consentimiento de avisos)"
    return RedirectResponse(f"/pedidos/bandeja/{m.id}?ok=Petición de aclaración {estado}", status_code=303)


@router.post("/pedidos/bandeja/{mid}/descartar")
async def descartar(mid: int, request: Request, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    m = _mensaje(session, mid)
    form = await request.form()
    alta = intake.descartar(session, m, user.usuario, crear_alta_cliente=bool(form.get("crear_alta")))
    session.commit()
    msg = f"Mensaje descartado{' y solicitud de alta #' + str(alta.id) + ' creada' if alta else ''}"
    return RedirectResponse(f"/pedidos/bandeja?ok={msg}", status_code=303)
