"""Avisos al cliente (/avisos): bandeja de salida simulada. Ningún mensaje sale de la máquina."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import auth, utils
from ..db import get_session
from ..models import Cliente, Notificacion, Usuario
from ..notify import outbox, templates
from .templating import render

router = APIRouter()
requiere = auth.require_route("/avisos")
ESTADOS = ["en_bandeja", "enviada_simulada", "omitida_sin_consentimiento"]


@router.get("/avisos")
def avisos(
    request: Request,
    plantilla: str = "",
    estado: str = "",
    cliente: str = "",
    pagina: int = 1,
    user: Usuario = Depends(requiere),
    session: Session = Depends(get_session),
):
    q = select(Notificacion)
    if plantilla:
        q = q.where(Notificacion.plantilla == plantilla)
    if estado:
        q = q.where(Notificacion.estado == estado)
    if cliente:
        q = q.where(Notificacion.cliente_codigo == cliente)
    total = session.scalar(select(func.count()).select_from(q.subquery()))
    pagina = max(1, pagina)
    filas = session.scalars(q.order_by(Notificacion.id.desc()).offset((pagina - 1) * utils.PAGE_SIZE).limit(utils.PAGE_SIZE)).all()
    enviables = session.scalar(
        select(func.count()).select_from(Notificacion).where(Notificacion.estado.in_(["en_bandeja", "enviada_simulada"]))
    ) or 0
    omitidas = session.scalar(
        select(func.count()).select_from(Notificacion).where(Notificacion.estado == "omitida_sin_consentimiento")
    ) or 0
    chat = []
    cli_obj = session.get(Cliente, cliente) if cliente else None
    if cli_obj is not None:
        chat = session.scalars(select(Notificacion).where(Notificacion.cliente_codigo == cliente).order_by(Notificacion.id)).all()
    clientes = session.scalars(
        select(Cliente).where(Cliente.codigo.in_(select(Notificacion.cliente_codigo).distinct())).order_by(Cliente.codigo)
    ).all()
    return render(
        request,
        "interno/avisos.html",
        filas=filas,
        total=total,
        pagina=pagina,
        paginas=max(1, -(-total // utils.PAGE_SIZE)),
        plantillas=templates.PLANTILLAS,
        estados=ESTADOS,
        clientes=clientes,
        f_plantilla=plantilla,
        f_estado=estado,
        f_cliente=cliente,
        chat=chat,
        cli=cli_obj,
        n_mensajes=enviables,
        omitidas=omitidas,
        coste=outbox.coste_estimado(enviables),
        tarifa=templates.COSTE_UTILITY_EUR,
        mensaje_ok=request.query_params.get("ok"),
    )


@router.post("/avisos/{nid}/enviado")
def marcar_enviado(nid: int, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    n = session.get(Notificacion, nid)
    if n is None:
        raise HTTPException(404)
    if n.estado != "en_bandeja":
        raise HTTPException(409, "Solo se pueden marcar avisos que están en la bandeja.")
    outbox.marcar_enviada(session, n, user.usuario)
    session.commit()
    return RedirectResponse("/avisos?ok=Marcado como enviado (simulado). No ha salido ningún mensaje.", status_code=303)
