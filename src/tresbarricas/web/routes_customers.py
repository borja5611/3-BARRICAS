"""Cliente 360 (/clientes-360, roles gerencia y comercial).

v4 (3.6): `/clientes` pasa a ser la entrada del área de clientes; el listado del equipo vive en
`/clientes-360` y `/clientes-360/{codigo}`. Las direcciones antiguas con sesión de equipo redirigen (301).
"""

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
requiere = auth.require_route("/clientes-360")
requiere_tareas = auth.require_route("/clientes/tareas")
PRIORIDAD = {"alta": 0, "media": 1, "baja": 2}


@router.get("/clientes-360")
def lista(request: Request, solo: str = "", ruta: str = "", municipio: str = "", dia: str = "", estado: str = "activo", riesgo: str = "",
          sin_pedir: str = "", user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    from .centro import ciclos

    senales = c360.senales_todos(session)
    probs = c360.probabilidades(session)
    q = select(Cliente).order_by(Cliente.codigo)
    if estado == "activo":
        q = q.where(Cliente.activo.is_(True))
    elif estado == "baja":
        q = q.where(Cliente.activo.is_(False))
    clientes = session.scalars(q).all()
    zonas = {z.codigo: z.nombre for z in session.scalars(select(Zona))}
    try:
        from ..routing_v3 import planes

        rdc = planes.ruta_de_clientes(session)
    except Exception:  # noqa: BLE001
        rdc = {}
    cic = ciclos(session, config.today())
    filas = []
    for c in clientes:
        ss = sorted(senales.get(c.codigo, []), key=lambda s: PRIORIDAD[s.prioridad])
        dias_c = sorted(zones.dias_cliente(session, c))
        ci = cic.get(c.codigo, {})
        if solo == "senales" and not ss:
            continue
        if ruta and rdc.get(c.codigo) != ruta:
            continue
        if municipio and zonas.get(c.zona_codigo) != municipio:
            continue
        if dia and dia.isdigit() and int(dia) not in dias_c:
            continue
        if riesgo == "1" and not any(x.tipo == "riesgo" for x in ss):
            continue
        if sin_pedir == "1" and not ci.get("atrasado"):
            continue
        filas.append({"c": c, "senales": ss, "prob": probs.get(c.codigo), "ruta": rdc.get(c.codigo, ""), "municipio": zonas.get(c.zona_codigo, ""),
                      "dias": " ".join(utils.DIAS[d][:2] for d in dias_c), "ciclo": ci})
    filas.sort(key=lambda f: (min((PRIORIDAD[s.prioridad] for s in f["senales"]), default=9), f["c"].codigo))
    m = c360.modelo_abandono(session)
    puntos = [{"c": f["c"].codigo, "n": f["c"].nombre, "lat": f["c"].lat, "lon": f["c"].lon, "r": bool(f["senales"])} for f in filas]
    from .templating import json_para_script

    return render(request, "interno/clientes.html", filas=filas, solo=solo, modelo=m, texto_modelo=c360.TEXTO_MODELO,
                  f={"ruta": ruta, "municipio": municipio, "dia": dia, "estado": estado, "riesgo": riesgo, "sin_pedir": sin_pedir},
                  rutas=sorted(set(rdc.values())), municipios=sorted(set(zonas[c.zona_codigo] for c in clientes if c.zona_codigo in zonas)),
                  dias_semana=list(enumerate(utils.DIAS[:5])), puntos_json=json_para_script(puntos))


@router.get("/clientes/tareas")
def tareas(request: Request, estado: str = "abierta", user: Usuario = Depends(requiere_tareas), session: Session = Depends(get_session)):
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
def cerrar_tarea(tid: int, estado: str = Form("hecha"), nota: str = Form(""), user: Usuario = Depends(requiere_tareas), session: Session = Depends(get_session)):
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


@router.get("/clientes-360/{codigo}")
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
    dias = sorted(zones.dias_cliente(session, c))
    prob = c360.probabilidades(session).get(c.codigo)
    from ..models import Llamada, MensajeEntrante
    from .centro import ciclos

    ciclo = ciclos(session, hoy).get(c.codigo, {})
    llamadas = session.scalars(select(Llamada).where(Llamada.telefono == c.telefono_whatsapp).order_by(Llamada.recibida_en.desc()).limit(10)).all()
    mensajes = session.scalars(select(MensajeEntrante).where(MensajeEntrante.remitente.in_([c.telefono_whatsapp, c.email])).order_by(MensajeEntrante.recibido_en.desc()).limit(5)).all()
    por_mes: dict[str, int] = {}
    for p in peds:
        if p.fecha and p.fecha <= hoy:
            k = p.fecha.strftime("%Y-%m")
            por_mes[k] = por_mes.get(k, 0) + p.cajas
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
        ciclo=ciclo, llamadas=llamadas, mensajes=mensajes, por_mes=sorted(por_mes.items())[-12:],
        puede_pedido=user.rol in ("administracion", "gerencia"),
    )


# ---------------------------------------------------------------------------
# Direcciones antiguas (v4, 3.6)
# ---------------------------------------------------------------------------


def _sesion_equipo(request: Request, session: Session) -> Usuario | None:
    u = auth.current_user(request, session)
    return u if u is not None and u.rol in auth.ROLES_INTERNOS else None


@router.get("/clientes")
def clientes_entrada(request: Request, session: Session = Depends(get_session)):
    if _sesion_equipo(request, session) is not None:
        q = ("?" + request.url.query) if request.url.query else ""
        return RedirectResponse("/clientes-360" + q, status_code=301)
    from .routes_area_clientes import entrada

    return entrada(request, session)


@router.get("/clientes/{codigo}")
def ficha_antigua(codigo: str, request: Request, session: Session = Depends(get_session)):
    if _sesion_equipo(request, session) is not None:
        return RedirectResponse(f"/clientes-360/{codigo}", status_code=301)
    raise HTTPException(404)
