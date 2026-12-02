"""v4 · H8 (10.2): Pedidos con vista de tabla y de tablero, CSV, cajón de detalle y «Nuevo pedido» rápido.

El tablero solo mueve tarjetas con las transiciones permitidas por P01–P09 (`orders.pipeline.TRANSICIONES`);
si no se puede, la tarjeta vuelve a su sitio y se explica por qué. La lista de la v2 (`routes_orders.lista`)
queda tapada por esta ruta, que se monta antes; su código se conserva.
"""

from __future__ import annotations

import csv
import io
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, auth, config, utils
from ..db import get_session
from ..models import PEDIDO_CANALES, PEDIDO_ESTADOS, Articulo, Cliente, IncidenciaPedido, MensajeEntrante, Parada, ParadaV3, Pedido, PlanV3, RegistroActividad, Usuario
from ..orders import pipeline
from .templating import render

router = APIRouter()
POR_PAGINA = 50

COLUMNAS = [
    ("pendiente_validacion", "Por validar", ["RECIBIDO", "PENDIENTE_CONFIRMACION"]),
    ("confirmado", "Confirmado", ["CONFIRMADO"]),
    ("preparado", "Preparado", ["PLANIFICADO"]),
    ("en_ruta", "En ruta", ["EN_RUTA"]),
    ("entregado", "Entregado", ["ENTREGADO"]),
    ("incidencia", "Incidencia", ["ENTREGADO_CON_INCIDENCIA", "NO_ENTREGADO"]),
]
COLUMNA_DE = {e: c for c, _, es in COLUMNAS for e in es}
NOMBRE_COL = {c: n for c, n, _ in COLUMNAS}
# (origen, destino) → (estado de destino, roles que pueden moverlo)
MOVIMIENTOS = {
    ("pendiente_validacion", "confirmado"): ("CONFIRMADO", {"administracion"}),
    ("confirmado", "preparado"): ("PLANIFICADO", {"administracion", "almacen"}),
    ("preparado", "en_ruta"): ("EN_RUTA", {"administracion", "almacen"}),
    ("en_ruta", "entregado"): ("ENTREGADO", {"administracion"}),
    ("en_ruta", "incidencia"): ("ENTREGADO_CON_INCIDENCIA", {"administracion"}),
    ("incidencia", "confirmado"): ("CONFIRMADO", {"administracion"}),
}


def _rutas_clientes(session: Session) -> dict[str, str]:
    try:
        from ..routing_v3 import planes

        return planes.ruta_de_clientes(session)
    except Exception:  # noqa: BLE001
        return {}


def consulta(session: Session, estado: str = "", canal: str = "", fecha: str = "", cliente: str = "", ruta: str = ""):
    q = select(Pedido).where(Pedido.estado != "BORRADOR")
    if estado in NOMBRE_COL:
        q = q.where(Pedido.estado.in_([e for c, _, es in COLUMNAS if c == estado for e in es]))
    elif estado:
        q = q.where(Pedido.estado == estado)
    if canal:
        q = q.where(Pedido.canal == canal)
    if fecha:
        try:
            q = q.where(Pedido.fecha_entrega == date.fromisoformat(fecha))
        except ValueError:
            pass
    if cliente:
        q = q.where(Pedido.cliente_codigo == cliente.upper())
    if ruta:
        codigos = [c for c, r in _rutas_clientes(session).items() if r == ruta]
        q = q.where(Pedido.cliente_codigo.in_(codigos))
    return q


ORDENES = {"creado": Pedido.creado_en, "entrega": Pedido.fecha_entrega, "cajas": Pedido.total_cajas, "importe": Pedido.importe_base, "numero": Pedido.numero}


@router.get("/pedidos")
def pedidos(request: Request, vista: str = "tabla", estado: str = "", canal: str = "", fecha: str = "", cliente: str = "", ruta: str = "",
            orden: str = "-creado", pagina: int = 1, nuevo: int = 0, user: Usuario = Depends(auth.require_route("/pedidos")),
            session: Session = Depends(get_session)):
    if nuevo:
        return RedirectResponse("/pedidos/nuevo", status_code=303)
    q = consulta(session, estado, canal, fecha, cliente, ruta)
    rdc = _rutas_clientes(session)
    contexto = dict(vista=vista, f_estado=estado, f_canal=canal, f_fecha=fecha, f_cliente=cliente, f_ruta=ruta, orden=orden,
                    estados=PEDIDO_ESTADOS, canales=PEDIDO_CANALES, columnas=COLUMNAS, rutas_cliente=rdc,
                    rutas=sorted(set(rdc.values())), puede_mover=user.rol in ("administracion", "almacen"),
                    clientes=session.scalars(select(Cliente).order_by(Cliente.codigo)).all(), mensaje_ok=request.query_params.get("ok"))
    if vista == "tablero":
        if not fecha and not estado:
            q = q.where((Pedido.fecha_entrega >= config.today() - timedelta(days=1)) | Pedido.estado.in_(["RECIBIDO", "PENDIENTE_CONFIRMACION"]))
        por_col: dict[str, list[Pedido]] = {c: [] for c, _, _ in COLUMNAS}
        for p in session.scalars(q.order_by(Pedido.fecha_entrega, Pedido.id).limit(600)):
            col = COLUMNA_DE.get(p.estado)
            if col and len(por_col[col]) < 80:
                por_col[col].append(p)
        return render(request, "interno/pedidos_v4.html", tablero=por_col, total=sum(len(v) for v in por_col.values()), **contexto)
    desc = orden.startswith("-")
    campo = ORDENES.get(orden.lstrip("-"), Pedido.creado_en)
    total = session.scalar(select(func.count()).select_from(q.subquery()))
    pagina = max(1, pagina)
    lista = session.scalars(q.order_by(campo.desc() if desc else campo, Pedido.id.desc()).offset((pagina - 1) * POR_PAGINA).limit(POR_PAGINA)).all()
    return render(request, "interno/pedidos_v4.html", pedidos=lista, total=total, pagina=pagina, paginas=max(1, -(-total // POR_PAGINA)), **contexto)


@router.get("/pedidos.csv")
def pedidos_csv(estado: str = "", canal: str = "", fecha: str = "", cliente: str = "", ruta: str = "",
                user: Usuario = Depends(auth.require_route("/pedidos")), session: Session = Depends(get_session)):
    rdc = _rutas_clientes(session)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["numero", "cliente", "nombre", "ruta", "canal", "creado", "entrega", "estado", "cajas", "importe_base"])
    for p in session.scalars(consulta(session, estado, canal, fecha, cliente, ruta).order_by(Pedido.creado_en.desc())):
        w.writerow([p.numero, p.cliente_codigo, p.cliente.nombre, rdc.get(p.cliente_codigo, ""), p.canal, p.creado_en.strftime("%Y-%m-%d %H:%M"),
                    p.fecha_entrega.isoformat() if p.fecha_entrega else "", p.estado, p.total_cajas, str(p.importe_base).replace(".", ",")])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="pedidos.csv"'})


@router.get("/pedidos/nuevo")
def nuevo_form(request: Request, cliente: str = "", user: Usuario = Depends(auth.require_route("/pedidos")), session: Session = Depends(get_session)):
    if user.rol not in ("administracion", "gerencia"):
        raise HTTPException(403, "Solo administración y gerencia crean pedidos.")
    c = session.get(Cliente, cliente.upper()) if cliente else None
    ultimo = None
    sugerida = None
    if c is not None:
        ultimo = session.scalar(select(Pedido).where(Pedido.cliente_codigo == c.codigo, Pedido.estado.notin_(["BORRADOR", "RECHAZADO"])).order_by(Pedido.creado_en.desc()))
        try:
            from ..logistics import zones

            sugerida = zones.fecha_entrega(session, c.zona_codigo, config.now(), cliente=c.codigo)
        except Exception:  # noqa: BLE001
            sugerida = None
    return render(request, "interno/pedido_nuevo.html", c=c, ultimo=ultimo, sugerida=sugerida,
                  clientes=session.scalars(select(Cliente).where(Cliente.activo.is_(True)).order_by(Cliente.codigo)).all(),
                  articulos=session.scalars(select(Articulo).where(Articulo.activo.is_(True)).order_by(Articulo.codigo)).all(),
                  capacidad=int(float(utils.param(session, "capacidad_furgoneta_cajas", "60") or 60)))


@router.post("/pedidos/nuevo")
async def nuevo_crear(request: Request, user: Usuario = Depends(auth.require_route("/pedidos")), session: Session = Depends(get_session)):
    if user.rol not in ("administracion", "gerencia"):
        raise HTTPException(403, "Solo administración y gerencia crean pedidos.")
    form = await request.form()
    c = session.get(Cliente, str(form.get("cliente", "")).upper().split(" ")[0])
    if c is None:
        raise HTTPException(422, "Elige un cliente de la lista.")
    lineas = []
    for art, n in zip(form.getlist("articulo"), form.getlist("bultos"), strict=False):
        try:
            n = int(n)
        except ValueError:
            continue
        if art and n > 0 and session.get(Articulo, art) is not None:
            lineas.append((art, n))
    if not lineas:
        raise HTTPException(422, "Añade al menos un artículo con cantidad.")
    fecha = None
    if form.get("fecha"):
        try:
            fecha = date.fromisoformat(str(form.get("fecha")))
        except ValueError:
            fecha = None
    p = pipeline.crear_pedido(session, c, lineas, "telefono", user.usuario, fecha_solicitada=fecha, observaciones=str(form.get("observaciones", ""))[:500])
    audit.log(session, user.usuario, "nuevo_pedido_oficina", f"pedido:{p.numero}", cajas=p.total_cajas)
    session.commit()
    return RedirectResponse(f"/pedidos/{p.numero}?ok=Pedido {p.numero} creado ({p.total_cajas} cajas)", status_code=303)


@router.get("/pedidos/{numero}/cajon")
def cajon(numero: str, request: Request, user: Usuario = Depends(auth.require_route("/pedidos")), session: Session = Depends(get_session)):
    p = session.scalar(select(Pedido).where(Pedido.numero == numero))
    if p is None:
        raise HTTPException(404)
    rdc = _rutas_clientes(session)
    pv = session.scalar(select(ParadaV3).join(PlanV3, PlanV3.id == ParadaV3.plan_id).where(ParadaV3.pedido_id == p.id).order_by(PlanV3.id.desc()))
    historial = session.scalars(select(RegistroActividad).where(RegistroActividad.objeto.in_([f"pedido:{p.numero}", f"pedido:{p.id}"]))
                                .order_by(RegistroActividad.id)).all()
    msg = session.get(MensajeEntrante, p.mensaje_id) if p.mensaje_id else None
    origen = "oficina"
    if msg is not None:
        origen = "llamada" if msg.canal == "audio" else "mensaje"
    elif p.canal == "portal":
        origen = "portal"
    llamada_id = (msg.interpretacion_json or {}).get("llamada_id") if msg is not None else None
    incid = session.scalars(select(IncidenciaPedido).where(IncidenciaPedido.pedido_id == p.id)).all()
    return render(request, "interno/_pedido_cajon.html", p=p, ruta=rdc.get(p.cliente_codigo, ""), pv=pv, historial=historial, origen=origen,
                  llamada_id=llamada_id, incidencias=incid, parada_v2=session.scalar(select(Parada).where(Parada.pedido_id == p.id)))


@router.post("/api/pedidos/{numero}/mover")
async def mover(numero: str, request: Request, user: Usuario = Depends(auth.require_route("/pedidos")), session: Session = Depends(get_session)):
    datos = await request.json()
    destino = str(datos.get("columna", ""))
    p = session.scalar(select(Pedido).where(Pedido.numero == numero))
    if p is None:
        raise HTTPException(404)
    origen = COLUMNA_DE.get(p.estado, "")
    if origen == destino:
        return JSONResponse({"ok": True, "columna": origen})
    mov = MOVIMIENTOS.get((origen, destino))
    if mov is None:
        return JSONResponse({"ok": False, "columna": origen, "motivo": f"De «{NOMBRE_COL.get(origen, origen)}» a «{NOMBRE_COL.get(destino, destino)}» no está permitido: "
                                                                      "los pedidos avanzan paso a paso (validar → confirmar → preparar → en ruta → entregado)."}, status_code=409)
    nuevo, roles = mov
    if user.rol not in roles:
        return JSONResponse({"ok": False, "columna": origen, "motivo": "Tu rol no puede hacer este cambio."}, status_code=403)
    try:
        if nuevo == "CONFIRMADO" and origen == "pendiente_validacion":
            pipeline.confirmar(session, p, user.usuario)
        elif nuevo == "CONFIRMADO":
            pipeline.no_entregado_a_confirmado(session, p, p.fecha_entrega or config.today(), user.usuario)
        else:
            pipeline.transicion(p, nuevo)
    except HTTPException as exc:
        session.rollback()
        return JSONResponse({"ok": False, "columna": origen, "motivo": str(exc.detail)}, status_code=409)
    audit.log(session, user.usuario, "mover_pedido", f"pedido:{p.numero}", de=origen, a=destino, estado=p.estado)
    session.commit()
    return JSONResponse({"ok": True, "columna": COLUMNA_DE.get(p.estado, destino), "estado": p.estado})
