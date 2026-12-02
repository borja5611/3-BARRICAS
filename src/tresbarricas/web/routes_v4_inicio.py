"""v4 · H8 (10.1): Centro de mando por rol. Se monta antes que el inicio de la v3, que se conserva."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from markupsafe import Markup
from sqlalchemy.orm import Session

from .. import audit, auth, config, utils
from ..db import get_session
from ..models import Cliente, TareaComercial, Usuario
from . import centro, permisos
from .routes_internal import tarjetas_inicio
from .templating import render

router = APIRouter()

ACCIONES = [
    ("Nuevo pedido", "/pedidos/nuevo", ("administracion", "gerencia")),
    ("Subir llamada", "/llamadas/subir", ("administracion",)),
    ("Generar plan de mañana", "/rutas/planificar?fecha={manana}", ("almacen", "gerencia")),
    ("Abrir en vivo", "/rutas/vivo", ("almacen", "gerencia", "administracion")),
    ("Imprimir hoja de ruta", "/rutas/planificar?fecha={hoy}", ("almacen", "gerencia")),
]


@router.get("/inicio")
def centro_de_mando(request: Request, user: Usuario = Depends(auth.require_route("/inicio")), session: Session = Depends(get_session)):
    rol = user.rol
    hoy = config.today()
    manana = utils.siguiente_laborable(hoy)
    tarjetas, _ = tarjetas_inicio(session, user)
    ver = lambda *roles: rol in roles  # noqa: E731
    ctx = {
        "tarjetas": tarjetas, "hoy_f": hoy, "manana_f": manana,
        "acciones": [(t, u.format(hoy=hoy.isoformat(), manana=manana.isoformat())) for t, u, roles in ACCIONES
                     if rol in roles and permisos.puede(rol, u.split("?")[0])],
        "reparto": centro.reparto_de(session, hoy) if ver("gerencia", "almacen", "administracion") else None,
        "manana": centro.manana(session, manana) if ver("gerencia", "almacen", "administracion") else None,
        "pedidos_b": centro.pedidos(session, hoy) if ver("gerencia", "administracion", "almacen") else None,
        "llamadas_b": centro.llamadas(session) if ver("administracion", "gerencia") else None,
        "clientes_b": centro.clientes(session, hoy) if ver("gerencia", "comercial") else None,
        "motor_b": centro.motor(session) if ver("gerencia") else None,
        "semana": None,
        "puede_plan": rol == "almacen",
    }
    if ver("gerencia"):
        dias = centro.semana(session, hoy)
        ctx["semana"] = {
            "dias": dias,
            "graficos": [
                ("Cajas entregadas por día", Markup(centro.sparkline([d["cajas"] for d in dias])), dias[-1]["cajas"] if dias else None, ""),
                ("Km por día", Markup(centro.sparkline([d["km"] for d in dias])), dias[-1]["km"] if dias else None, " km"),
                ("% paradas a tiempo", Markup(centro.sparkline([d["a_tiempo"] for d in dias])), utils.pct(dias[-1]["a_tiempo"]) if dias and dias[-1]["a_tiempo"] is not None else None, ""),
                ("Incidencias", Markup(centro.sparkline([d["incidencias"] for d in dias])), dias[-1]["incidencias"] if dias else None, ""),
            ],
        }
    return render(request, "interno/centro_mando.html", **ctx)


@router.post("/clientes/tareas/nueva")
def nueva_tarea(cliente: str = Form(...), motivo: str = Form("Llamar: lleva más tiempo del habitual sin pedir"),
                user: Usuario = Depends(auth.require_route("/clientes/tareas")), session: Session = Depends(get_session)):
    c = session.get(Cliente, cliente.upper())
    if c is None:
        raise HTTPException(404)
    t = TareaComercial(cliente_codigo=c.codigo, tipo="llamada", motivo=motivo[:500], creada_en=config.now(), estado="abierta", responsable="comercial")
    session.add(t)
    audit.log(session, user.usuario, "crear_tarea", f"cliente:{c.codigo}", motivo=motivo[:120])
    session.commit()
    return RedirectResponse(f"/clientes/tareas?ok=Tarea de llamada creada para {c.nombre}", status_code=303)
