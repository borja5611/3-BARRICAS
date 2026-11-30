"""Cliente 360 (/clientes, roles gerencia y comercial)."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from markupsafe import Markup
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth, config, utils
from ..customers import c360
from ..db import get_session
from ..logistics import zones
from ..models import Cliente, Entrega, IncidenciaPedido, Notificacion, Parada, Pedido, Tarifa, TareaComercial, Usuario, Zona
from .templating import render

router = APIRouter()
requiere = auth.require_route("/clientes")
PRIORIDAD = {"alta": 0, "media": 1, "baja": 2}


@router.get("/clientes")
def lista(request: Request, solo: str = "", user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    senales = c360.senales_todos(session)
    probs = c360.probabilidades(session)
    clientes = session.scalars(select(Cliente).where(Cliente.activo.is_(True)).order_by(Cliente.codigo)).all()
    filas = []
    for c in clientes:
        ss = sorted(senales.get(c.codigo, []), key=lambda s: PRIORIDAD[s.prioridad])
        if solo == "senales" and not ss:
            continue
        filas.append({"c": c, "senales": ss, "prob": probs.get(c.codigo)})
    filas.sort(key=lambda f: (min((PRIORIDAD[s.prioridad] for s in f["senales"]), default=9), f["c"].codigo))
    m = c360.modelo_abandono(session)
    return render(request, "interno/clientes.html", filas=filas, solo=solo, modelo=m, texto_modelo=c360.TEXTO_MODELO)


@router.get("/clientes/tareas")
def tareas(request: Request, estado: str = "abierta", user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    nuevas = c360.generar_tareas(session, user.usuario)
    session.commit()
    q = select(TareaComercial).order_by(TareaComercial.id)
    if estado:
        q = q.where(TareaComercial.estado == estado)
    lista = session.scalars(q).all()
    nombres = {c.codigo: c.nombre for c in session.scalars(select(Cliente))}
    return render(
        request,
        "interno/tareas.html",
        tareas=lista,
        nombres=nombres,
        f_estado=estado,
        nuevas=len(nuevas),
        mensaje_ok=request.query_params.get("ok"),
    )


@router.post("/clientes/tareas/{tid}")
def cerrar_tarea(tid: int, estado: str = Form("hecha"), nota: str = Form(""), user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    t = session.get(TareaComercial, tid)
    if t is None:
        raise HTTPException(404)
    if t.estado != "abierta":
        raise HTTPException(409, "La tarea ya está cerrada.")
    if estado not in {"hecha", "descartada"}:
        raise HTTPException(422, "Estado no válido.")
    c360.cerrar_tarea(session, t, estado, nota, user.usuario)
    session.commit()
    return RedirectResponse(f"/clientes/tareas?ok=Tarea {estado}", status_code=303)


@router.get("/clientes/{codigo}")
def ficha(codigo: str, request: Request, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    c = session.get(Cliente, codigo.upper())
    if c is None:
        raise HTTPException(404)
    hoy = config.today()
    peds = c360.pedidos_cliente(session, c.codigo, hoy + timedelta(days=1))
    nb = c360.nombres_bodegas(session)
    ss = c360.senales(c, [p for p in peds if p.fecha < hoy], hoy, nb)
    serie = c360.cajas_por_semana(peds, hoy)
    reparto = [(nb.get(b, b), v) for b, v in c360.reparto_bodegas(peds, hoy)]
    ultimos = session.scalars(
        select(Pedido).where(Pedido.cliente_codigo == c.codigo, Pedido.estado != "BORRADOR").order_by(Pedido.creado_en.desc()).limit(10)
    ).all()
    incidencias = session.execute(
        select(IncidenciaPedido, Pedido)
        .join(Pedido, Pedido.id == IncidenciaPedido.pedido_id)
        .where(Pedido.cliente_codigo == c.codigo, IncidenciaPedido.regla.in_(["CLI", "P05", "P06", "P07", "P08"]))
        .order_by(IncidenciaPedido.id.desc())
        .limit(10)
    ).all()
    entregas_inc = session.scalars(
        select(Entrega).join(Parada, Parada.id == Entrega.parada_id).where(Parada.cliente_codigo == c.codigo, Entrega.incidencia != "ninguna")
    ).all()
    avisos = session.scalars(select(Notificacion).where(Notificacion.cliente_codigo == c.codigo).order_by(Notificacion.id.desc()).limit(10)).all()
    tareas = session.scalars(select(TareaComercial).where(TareaComercial.cliente_codigo == c.codigo).order_by(TareaComercial.id.desc())).all()
    dias = sorted(zones.dias_por_zona(session).get(c.zona_codigo, set()))
    prob = c360.probabilidades(session).get(c.codigo)
    return render(
        request,
        "interno/cliente.html",
        c=c,
        zona=session.get(Zona, c.zona_codigo),
        dias=" y ".join(utils.DIAS[d] for d in dias),
        tarifa=session.get(Tarifa, c.tarifa),
        senales=sorted(ss, key=lambda s: PRIORIDAD[s.prioridad]),
        grafico=Markup(c360.svg_semanas(serie)),
        barras=Markup(c360.svg_barras(reparto)) if reparto else None,
        ultimos=ultimos,
        incidencias=incidencias,
        entregas_inc=entregas_inc,
        avisos=avisos,
        tareas=tareas,
        prob=prob,
        texto_modelo=c360.TEXTO_MODELO,
        total_26=sum(v for _, v in serie),
    )
