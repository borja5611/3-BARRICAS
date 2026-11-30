"""Indicadores (/indicadores, gerencia) y asistente de datos (/asistente, internos salvo conductor)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth, kpis
from ..assistant import agent, prompts
from ..db import get_session
from ..models import ConsultaAsistente, Usuario
from .templating import render

router = APIRouter()


@router.get("/indicadores")
def indicadores(request: Request, user: Usuario = Depends(auth.require_route("/indicadores")), session: Session = Depends(get_session)):
    todos = kpis.calcular(session)
    bloques = {b: [i for i in todos if i.bloque == b] for b in kpis.BLOQUES}
    return render(request, "interno/indicadores.html", bloques=bloques, total=len(todos), texto=kpis.TEXTO_UMBRALES)


def _historial(session: Session, usuario: str) -> list[ConsultaAsistente]:
    return list(
        session.scalars(select(ConsultaAsistente).where(ConsultaAsistente.usuario == usuario).order_by(ConsultaAsistente.id.desc()).limit(6))
    )[::-1]


@router.get("/asistente")
def asistente(request: Request, user: Usuario = Depends(auth.require_route("/asistente")), session: Session = Depends(get_session)):
    return render(request, "interno/asistente.html", sugeridas=prompts.SUGERIDAS, historial=_historial(session, user.usuario))


@router.post("/asistente")
def preguntar(
    request: Request,
    pregunta: str = Form(...),
    user: Usuario = Depends(auth.require_route("/asistente")),
    session: Session = Depends(get_session),
):
    agent.responder(session, user.usuario, pregunta)
    session.commit()
    return render(request, "interno/asistente.html", sugeridas=prompts.SUGERIDAS, historial=_historial(session, user.usuario))
