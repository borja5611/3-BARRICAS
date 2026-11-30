"""Lógica del portal B2B: carrito (pedido en BORRADOR), repetir pedido, próximo reparto."""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config, utils
from ..logistics import zones
from ..models import Articulo, Bodega, Cliente, Entrega, Parada, Pedido
from ..orders import pipeline
from ..orders.common import precio_para


def carrito(session: Session, cliente: Cliente, crear: bool = True) -> Pedido | None:
    p = session.scalar(
        select(Pedido)
        .where(Pedido.cliente_codigo == cliente.codigo, Pedido.estado == "BORRADOR", Pedido.canal == "portal")
        .order_by(Pedido.id.desc())
    )
    if p is None and crear:
        p = pipeline.nuevo_borrador(session, cliente, "portal")
    return p


def lineas_carrito(p: Pedido | None) -> list[tuple[str, int]]:
    return [(lp.articulo_codigo, lp.bultos) for lp in (p.lineas if p else [])]


def anadir(session: Session, cliente: Cliente, codigo: str, bultos: int) -> Pedido:
    p = carrito(session, cliente)
    lineas = lineas_carrito(p) + [(codigo, bultos)]
    pipeline.fijar_lineas(session, p, lineas)
    return p


def ultimo_pedido(session: Session, cliente: Cliente) -> Pedido | None:
    return session.scalar(
        select(Pedido)
        .where(Pedido.cliente_codigo == cliente.codigo, Pedido.estado.notin_(["BORRADOR", "RECHAZADO"]))
        .order_by(Pedido.creado_en.desc(), Pedido.id.desc())
    )


def repetir_ultimo(session: Session, cliente: Cliente) -> Pedido | None:
    ultimo = ultimo_pedido(session, cliente)
    if ultimo is None:
        return None
    p = carrito(session, cliente)
    pipeline.fijar_lineas(
        session, p, [(lp.articulo_codigo, lp.bultos) for lp in ultimo.lineas if lp.articulo.activo]
    )
    return p


def proximo_reparto(session: Session, cliente: Cliente) -> date:
    return zones.fecha_entrega(session, cliente.zona_codigo, config.now(), cliente=cliente.codigo)


def ultimos_pedidos(session: Session, cliente: Cliente, n: int = 5) -> list[Pedido]:
    return list(
        session.scalars(
            select(Pedido)
            .where(Pedido.cliente_codigo == cliente.codigo, Pedido.estado != "BORRADOR")
            .order_by(Pedido.creado_en.desc(), Pedido.id.desc())
            .limit(n)
        )
    )


def franjas_comunicadas(session: Session, cliente: Cliente) -> list[tuple[Pedido, Parada]]:
    rows = session.execute(
        select(Pedido, Parada)
        .join(Parada, Parada.pedido_id == Pedido.id)
        .where(Pedido.cliente_codigo == cliente.codigo, Pedido.estado.in_(["PLANIFICADO", "EN_RUTA"]))
        .where(Parada.franja_aviso_inicio.is_not(None))
    ).all()
    return [(p, par) for p, par in rows]


def parada_y_entrega(session: Session, pedido: Pedido) -> tuple[Parada | None, Entrega | None]:
    par = session.scalar(select(Parada).where(Parada.pedido_id == pedido.id).order_by(Parada.id.desc()))
    ent = session.scalar(select(Entrega).where(Entrega.parada_id == par.id)) if par else None
    return par, ent


def catalogo_con_precios(session: Session, cliente: Cliente) -> list[dict]:
    out = []
    for b in session.scalars(select(Bodega).where(Bodega.activo.is_(True)).order_by(Bodega.orden)):
        arts = session.scalars(
            select(Articulo).where(Articulo.bodega_codigo == b.codigo, Articulo.activo.is_(True)).order_by(Articulo.denominacion)
        ).all()
        if not arts:
            continue
        out.append(
            {
                "bodega": b,
                "articulos": [
                    {"a": a, "precio": precio_para(session, cliente, a), "precio_caja": utils.money(precio_para(session, cliente, a) * a.uds_por_bulto)}
                    for a in arts
                ],
            }
        )
    return out
