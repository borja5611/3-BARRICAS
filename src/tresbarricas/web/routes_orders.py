"""Pedidos: lista con filtros y detalle con línea de tiempo (gerencia, administración, almacén)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import auth, utils
from ..db import get_session
from ..models import PEDIDO_CANALES, PEDIDO_ESTADOS, IncidenciaPedido, Notificacion, Parada, Pedido, RegistroActividad, Usuario
from ..orders import pipeline
from .templating import render

router = APIRouter()

PASOS = [
    ("RECIBIDO", "Recibido"),
    ("CONFIRMADO", "Confirmado"),
    ("PLANIFICADO", "En reparto"),
    ("EN_RUTA", "En camino"),
    ("ENTREGADO", "Entregado"),
]
ORDEN = {
    "BORRADOR": 0,
    "RECIBIDO": 1,
    "PENDIENTE_CONFIRMACION": 1,
    "CONFIRMADO": 2,
    "PLANIFICADO": 3,
    "EN_RUTA": 4,
    "ENTREGADO": 5,
    "ENTREGADO_CON_INCIDENCIA": 5,
    "NO_ENTREGADO": 4,
    "RECHAZADO": 1,
}


def linea_tiempo(pedido: Pedido) -> list[dict]:
    n = ORDEN.get(pedido.estado, 0)
    out = []
    for i, (codigo, texto) in enumerate(PASOS, start=1):
        if codigo == "PLANIFICADO" and pedido.fecha_entrega:
            texto = f"En reparto el {utils.fecha_corta(pedido.fecha_entrega)}"
        if codigo == "ENTREGADO" and pedido.estado in {"ENTREGADO_CON_INCIDENCIA", "NO_ENTREGADO"}:
            texto = "Entregado con incidencia" if pedido.estado == "ENTREGADO_CON_INCIDENCIA" else "No entregado"
        out.append({"texto": texto, "clase": "hecho" if i < n or (i == n and i == 5) else ("actual" if i == n else "")})
    if pedido.estado == "RECHAZADO":
        out = out[:1] + [{"texto": "Rechazado", "clase": "actual"}]
    elif pedido.estado == "PENDIENTE_CONFIRMACION":
        out[0]["clase"] = "hecho"
        out.insert(1, {"texto": "Pendiente de confirmar", "clase": "actual"})
    return out


def get_pedido(session: Session, numero: str) -> Pedido:
    p = session.scalar(select(Pedido).where(Pedido.numero == numero))
    if p is None:
        raise HTTPException(404)
    return p


@router.get("/pedidos")
def lista(
    request: Request,
    estado: str = "",
    canal: str = "",
    fecha: str = "",
    pagina: int = 1,
    user: Usuario = Depends(auth.require_route("/pedidos")),
    session: Session = Depends(get_session),
):
    q = select(Pedido)
    if estado:
        q = q.where(Pedido.estado == estado)
    if canal:
        q = q.where(Pedido.canal == canal)
    if fecha:
        try:
            q = q.where(Pedido.fecha_entrega == date.fromisoformat(fecha))
        except ValueError:
            pass
    total = session.scalar(select(func.count()).select_from(q.subquery()))
    pagina = max(1, pagina)
    pedidos = session.scalars(
        q.order_by(Pedido.creado_en.desc(), Pedido.id.desc()).offset((pagina - 1) * utils.PAGE_SIZE).limit(utils.PAGE_SIZE)
    ).all()
    return render(
        request,
        "interno/pedidos.html",
        pedidos=pedidos,
        total=total,
        pagina=pagina,
        paginas=max(1, -(-total // utils.PAGE_SIZE)),
        estados=PEDIDO_ESTADOS,
        canales=PEDIDO_CANALES,
        f_estado=estado,
        f_canal=canal,
        f_fecha=fecha,
    )


@router.get("/pedidos/{numero}")
def detalle(
    numero: str,
    request: Request,
    user: Usuario = Depends(auth.require_route("/pedidos")),
    session: Session = Depends(get_session),
):
    p = get_pedido(session, numero)
    incidencias = session.scalars(select(IncidenciaPedido).where(IncidenciaPedido.pedido_id == p.id).order_by(IncidenciaPedido.id)).all()
    avisos = session.scalars(
        select(Notificacion).where(Notificacion.relacion == f"pedido:{p.id}").order_by(Notificacion.id)
    ).all()
    paradas = session.scalars(select(Parada).where(Parada.pedido_id == p.id)).all()
    actividad = session.scalars(
        select(RegistroActividad).where(RegistroActividad.objeto == f"pedido:{p.numero}").order_by(RegistroActividad.id)
    ).all()
    return render(
        request,
        "interno/pedido.html",
        p=p,
        incidencias=incidencias,
        avisos=avisos,
        paradas=paradas,
        actividad=actividad,
        timeline=linea_tiempo(p),
        puede_gestionar=user.rol == "administracion",
        mensaje_ok=request.query_params.get("ok"),
    )


def _admin(user: Usuario) -> None:
    if user.rol != "administracion":
        raise HTTPException(403, "Solo administración puede gestionar pedidos.")


@router.post("/pedidos/{numero}/confirmar")
def confirmar(numero: str, user: Usuario = Depends(auth.require_route("/pedidos")), session: Session = Depends(get_session)):
    _admin(user)
    p = get_pedido(session, numero)
    pipeline.confirmar(session, p, user.usuario)
    session.commit()
    return RedirectResponse(f"/pedidos/{numero}?ok=Pedido confirmado para el {utils.fecha_corta(p.fecha_entrega)}", status_code=303)


@router.post("/pedidos/{numero}/rechazar")
def rechazar(numero: str, motivo: str = Form(""), user: Usuario = Depends(auth.require_route("/pedidos")), session: Session = Depends(get_session)):
    _admin(user)
    p = get_pedido(session, numero)
    pipeline.rechazar(session, p, user.usuario, motivo)
    session.commit()
    return RedirectResponse(f"/pedidos/{numero}?ok=Pedido rechazado", status_code=303)


@router.post("/pedidos/{numero}/urgente")
def urgente(numero: str, user: Usuario = Depends(auth.require_route("/pedidos")), session: Session = Depends(get_session)):
    _admin(user)
    p = get_pedido(session, numero)
    pipeline.marcar_urgente(session, p, user.usuario)
    session.commit()
    return RedirectResponse(f"/pedidos/{numero}?ok=Marcado urgente: entrega el {utils.fecha_corta(p.fecha_entrega)}", status_code=303)
