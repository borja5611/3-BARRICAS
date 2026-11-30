"""Precios por tarifa, numeración y cálculo de líneas de pedido."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Articulo, Cliente, LineaPedido, Pedido, Tarifa
from ..utils import money


def descuento_cliente(session: Session, cliente: Cliente | None) -> Decimal:
    if cliente is None:
        return Decimal("0")
    tarifa = session.get(Tarifa, cliente.tarifa)
    return tarifa.descuento_pct if tarifa else Decimal("0")


def precio_unidad(articulo: Articulo, descuento_pct: Decimal) -> Decimal:
    """precio_base × (1 − descuento de la tarifa)."""
    return money(Decimal(articulo.precio_base) * (Decimal("1") - Decimal(descuento_pct) / Decimal("100")))


def precio_para(session: Session, cliente: Cliente | None, articulo: Articulo) -> Decimal:
    return precio_unidad(articulo, descuento_cliente(session, cliente))


def construir_linea(session: Session, cliente: Cliente, articulo: Articulo, bultos: int) -> LineaPedido:
    pu = precio_para(session, cliente, articulo)
    unidades = int(bultos) * articulo.uds_por_bulto
    return LineaPedido(
        articulo_codigo=articulo.codigo,
        bultos=int(bultos),
        unidades=unidades,
        precio_unidad=pu,
        importe=money(pu * unidades),
    )


def recalcular_totales(pedido: Pedido) -> None:
    pedido.total_cajas = sum(int(linea.bultos) for linea in pedido.lineas)
    pedido.importe_base = money(sum((Decimal(linea.importe) for linea in pedido.lineas), Decimal("0")))


def formato_numero(anio: int, n: int) -> str:
    return f"P{anio % 100:02d}-{n:06d}"


def siguiente_numero(session: Session, cuando: datetime) -> str:
    prefijo = f"P{cuando.year % 100:02d}-"
    ultimo = session.scalar(select(func.max(Pedido.numero)).where(Pedido.numero.like(prefijo + "%")))
    n = int(ultimo.split("-")[1]) + 1 if ultimo else 1
    return formato_numero(cuando.year, n)
