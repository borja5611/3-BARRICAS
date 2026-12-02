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


PERIODOS = {"7": 7, "30": 30, "90": 90, "ano": 365}


@router.get("/indicadores")
def indicadores(request: Request, periodo: str = "30", pestana: str = "Reparto", user: Usuario = Depends(auth.require_route("/indicadores")),
                session: Session = Depends(get_session)):
    from datetime import timedelta

    from .. import config

    dias = PERIODOS.get(periodo, 30)
    hoy = config.today()
    todos = kpis.calcular(session, hoy, dias)
    previos = {i.nombre: i for i in kpis.calcular(session, hoy - timedelta(days=dias), dias)}
    filas = []
    for i in todos:
        p = previos.get(i.nombre)
        var = None
        if p is not None and i.valor_num is not None and p.valor_num not in (None, 0):
            var = (i.valor_num - p.valor_num) / abs(p.valor_num)
        filas.append({"i": i, "pestana": kpis.pestana(i), "fuente": kpis.FUENTE.get(i.bloque, ""), "previo": p.valor if p else "—", "variacion": var})
    pestanas = {t: [f for f in filas if f["pestana"] == t] for t in kpis.PESTANAS}
    bloques = {b: [i for i in todos if i.bloque == b] for b in kpis.BLOQUES}
    return render(request, "interno/indicadores.html", bloques=bloques, pestanas=pestanas, total=len(todos), texto=kpis.TEXTO_UMBRALES,
                  periodo=periodo if periodo in PERIODOS else "30", pestana_activa=pestana if pestana in kpis.PESTANAS else "Reparto",
                  simulado=config.settings.modo == "demo")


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
