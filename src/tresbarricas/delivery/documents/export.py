"""Exportación para el programa de facturación (11.4). 3-BARRICAS no emite facturas."""

from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime, time

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import AlbaranValidado, Documento, Entrega, LineaPedido, LineaValidada, Parada, Pedido
from .pipeline import CERRADOS_VALIDOS

TEXTO = "Datos para el programa de facturación. 3-BARRICAS no emite facturas."


def numero_albaran_digital(entrega_id: int) -> str:
    return f"A26-{entrega_id:06d}"


def _validados(session: Session, desde: date, hasta: date):
    q = (
        select(AlbaranValidado, Documento)
        .join(Documento, Documento.id == AlbaranValidado.documento_id)
        .where(Documento.estado.in_(CERRADOS_VALIDOS))
        .where(AlbaranValidado.fecha >= desde, AlbaranValidado.fecha <= hasta)
        .order_by(AlbaranValidado.fecha, AlbaranValidado.numero)
    )
    return session.execute(q).all()


def _digitales(session: Session, desde: date, hasta: date):
    q = (
        select(Entrega, Parada, Pedido)
        .join(Parada, Parada.id == Entrega.parada_id)
        .join(Pedido, Pedido.id == Parada.pedido_id)
        .where(Entrega.registrada_en >= datetime.combine(desde, time.min))
        .where(Entrega.registrada_en <= datetime.combine(hasta, time.max))
        .order_by(Entrega.registrada_en)
    )
    return session.execute(q).all()


def cabeceras_csv(session: Session, desde: date, hasta: date) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["origen", "numero", "fecha", "cliente", "forma_pago", "total_bultos", "total_unidades", "importe_base", "firma", "propuesta_abono", "validado_por"])
    for av, _doc in _validados(session, desde, hasta):
        w.writerow([
            "papel", av.numero, av.fecha.isoformat() if av.fecha else "", av.cliente_codigo, av.forma_pago,
            av.total_bultos, av.total_unidades, f"{av.importe_base:.2f}", "si" if av.firma_presente else "no",
            "si" if av.propuesta_abono else "no", av.validado_por,
        ])
    for ent, _par, ped in _digitales(session, desde, hasta):
        w.writerow([
            "digital", numero_albaran_digital(ent.id), ent.registrada_en.date().isoformat(), ped.cliente_codigo,
            ped.cliente.forma_pago, ent.cajas_entregadas, sum(lp.unidades for lp in ped.lineas),
            f"{ped.importe_base:.2f}", "si", "si" if ent.incidencia in {"falta", "rotura"} else "no", ent.registrada_por,
        ])
    return buf.getvalue()


def lineas_csv(session: Session, desde: date, hasta: date) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["numero", "orden", "articulo", "denominacion", "bultos", "unidades", "precio_unidad", "importe"])
    for av, _doc in _validados(session, desde, hasta):
        for lv in session.scalars(select(LineaValidada).where(LineaValidada.documento_id == av.documento_id).order_by(LineaValidada.orden)):
            w.writerow([av.numero, lv.orden, lv.articulo_codigo or "", lv.denominacion or "", lv.bultos, lv.unidades, f"{lv.precio_unidad:.2f}", f"{lv.importe:.2f}"])
    for ent, _par, ped in _digitales(session, desde, hasta):
        for i, lp in enumerate(ped.lineas, start=1):
            w.writerow([numero_albaran_digital(ent.id), i, lp.articulo_codigo, lp.articulo.denominacion, lp.bultos, lp.unidades, f"{lp.precio_unidad:.2f}", f"{lp.importe:.2f}"])
    return buf.getvalue()


def entregas_json(session: Session, desde: date, hasta: date) -> str:
    out = []
    for ent, par, ped in _digitales(session, desde, hasta):
        out.append({
            "albaran": numero_albaran_digital(ent.id),
            "pedido": ped.numero,
            "cliente": ped.cliente_codigo,
            "fecha_hora": ent.registrada_en.isoformat(timespec="minutes"),
            "vehiculo": par.vehiculo_codigo,
            "receptor": ent.receptor_nombre,
            "cajas_pedidas": ped.total_cajas,
            "cajas_entregadas": ent.cajas_entregadas,
            "incidencia": ent.incidencia,
            "observaciones": ent.observaciones,
            "importe_base": f"{ped.importe_base:.2f}",
            "lineas": [
                {"articulo": lp.articulo_codigo, "bultos": lp.bultos, "unidades": lp.unidades, "importe": f"{lp.importe:.2f}"}
                for lp in ped.lineas
            ],
        })
    for av, doc in _validados(session, desde, hasta):
        out.append({
            "albaran": av.numero,
            "origen": "papel",
            "documento_id": doc.id,
            "cliente": av.cliente_codigo,
            "fecha": av.fecha.isoformat() if av.fecha else None,
            "importe_base": f"{av.importe_base:.2f}",
            "propuesta_abono": av.propuesta_abono,
        })
    return json.dumps({"aviso": TEXTO, "desde": desde.isoformat(), "hasta": hasta.isoformat(), "albaranes": out}, ensure_ascii=False, indent=2)


__all__ = ["TEXTO", "cabeceras_csv", "lineas_csv", "entregas_json", "numero_albaran_digital", "LineaPedido"]
