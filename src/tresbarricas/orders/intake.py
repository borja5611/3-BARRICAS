"""Bandeja multicanal: recepción, interpretación (IA) y acciones de la persona (9.4)."""

from __future__ import annotations

import csv
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, config, utils
from ..models import Cliente, IncidenciaPedido, MensajeEntrante, Pedido
from ..notify import outbox
from ..web_public.content import crear_alta
from . import parser, pipeline, rules

ESTADOS_PENDIENTES = ["nuevo", "interpretado"]


def recibir(session: Session, canal: str, remitente: str, texto: str, recibido_en: datetime, adjunto: str | None = None) -> MensajeEntrante:
    m = MensajeEntrante(canal=canal, remitente=remitente, recibido_en=recibido_en, texto=texto, adjunto=adjunto, estado="nuevo")
    session.add(m)
    session.flush()
    audit.log(session, "sistema", "recibir_mensaje", f"mensaje:{m.id}", canal=canal)
    return m


def evaluar_mensaje(session: Session, m: MensajeEntrante, persistir: bool = True) -> rules.Resultado:
    """Aplica P01–P09 a la interpretación guardada; guarda el resumen en `_reglas`."""
    interp = dict(m.interpretacion_json or {})
    cliente = rules.cliente_por_remitente(session, m.remitente)
    res = rules.evaluar(
        session,
        interp,
        cliente,
        m.remitente,
        m.recibido_en,
        config.settings.confidence_threshold,
        mensaje_id=m.id,
        texto_mensaje=m.texto,
    )
    if persistir:
        interp["_reglas"] = {**res.dict(), "cliente": cliente.codigo if cliente else None}
        m.interpretacion_json = interp
    return res


def _guardar_incidencias(session: Session, m: MensajeEntrante, res: rules.Resultado) -> None:
    for inc in session.scalars(
        select(IncidenciaPedido).where(IncidenciaPedido.mensaje_id == m.id, IncidenciaPedido.pedido_id.is_(None), IncidenciaPedido.estado == "abierta")
    ):
        inc.estado = "reevaluada"
    for h in res.hallazgos:
        session.add(IncidenciaPedido(mensaje_id=m.id, regla=h.regla, severidad=h.severidad, mensaje=h.mensaje, estado="abierta"))


def interpretar(session: Session, m: MensajeEntrante, proveedor: str | None = None) -> rules.Resultado:
    interp = parser.interpretar(session, m.texto, m.remitente, m.recibido_en.date(), proveedor)
    m.interpretacion_json = interp.model_dump()
    m.estado = "interpretado"
    session.flush()
    res = evaluar_mensaje(session, m)
    _guardar_incidencias(session, m, res)
    session.flush()
    audit.log(session, "sistema", "interpretar_mensaje", f"mensaje:{m.id}", reglas=res.reglas, proveedor=proveedor or config.settings.ai_provider)
    return res


def cargar_demo(session: Session, usuario: str) -> list[MensajeEntrante]:
    path = config.settings.seed_dir / "mensajes.csv"
    out = []
    with path.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            h, mi = r["hora"].split(":")
            cuando = datetime.combine(config.today(), datetime.min.time()).replace(hour=int(h), minute=int(mi))
            existe = session.scalar(
                select(MensajeEntrante).where(
                    MensajeEntrante.remitente == r["remitente"], MensajeEntrante.recibido_en == cuando, MensajeEntrante.texto == r["texto"]
                )
            )
            if existe is not None:
                out.append(existe)
                continue
            m = recibir(session, r["canal"], r["remitente"], r["texto"], cuando)
            interpretar(session, m)
            out.append(m)
    audit.log(session, usuario, "cargar_mensajes_demo", "bandeja", n=len(out))
    return out


def _abrir(m: MensajeEntrante) -> None:
    if m.estado not in ESTADOS_PENDIENTES:
        raise HTTPException(409, f"El mensaje ya está {m.estado}.")


def crear_pedido(
    session: Session,
    m: MensajeEntrante,
    lineas: list[tuple[str, int]],
    usuario: str,
    fecha: date | None = None,
    urgente: bool = False,
    observaciones: str = "",
    confirmar_ahora: bool = True,
) -> Pedido:
    """La persona crea (y por defecto confirma) el pedido propuesto, tras revisarlo."""
    _abrir(m)
    cliente = rules.cliente_por_remitente(session, m.remitente)
    if cliente is None or not cliente.activo:
        raise HTTPException(409, "No se puede crear un pedido de un remitente no reconocido (P01).")
    lineas = [(c, int(b)) for c, b in lineas if c and int(b) > 0]
    if not lineas:
        raise HTTPException(422, "Añade al menos una línea con artículo y cajas.")
    canal = m.canal if m.canal in {"whatsapp", "audio", "email"} else "whatsapp"
    p = pipeline.crear_pedido(
        session,
        cliente,
        lineas,
        canal,
        usuario,
        mensaje=m,
        fecha_solicitada=fecha,
        urgente=urgente,
        observaciones=observaciones,
        confirmar_ahora=confirmar_ahora,
    )
    _cerrar_mensaje(session, m, p, usuario, "convertir_mensaje")
    return p


def unir_con_pedido(session: Session, m: MensajeEntrante, destino: Pedido, lineas: list[tuple[str, int]], usuario: str) -> Pedido:
    _abrir(m)
    cliente = rules.cliente_por_remitente(session, m.remitente)
    if cliente is None or destino.cliente_codigo != cliente.codigo:
        raise HTTPException(409, "Solo se puede unir con un pedido del mismo cliente.")
    lineas = [(c, int(b)) for c, b in lineas if c and int(b) > 0]
    pipeline.unir(session, destino, lineas, usuario, origen=f"mensaje:{m.id}")
    _cerrar_mensaje(session, m, destino, usuario, "unir_mensaje")
    return destino


def _cerrar_mensaje(session: Session, m: MensajeEntrante, p: Pedido, usuario: str, accion: str) -> None:
    m.estado = "convertido"
    m.pedido_id = p.id
    for inc in session.scalars(select(IncidenciaPedido).where(IncidenciaPedido.mensaje_id == m.id, IncidenciaPedido.estado == "abierta", IncidenciaPedido.pedido_id.is_(None))):
        inc.estado = "resuelta"
        inc.resuelta_por = usuario
        inc.resuelta_en = config.now()
    audit.log(session, usuario, accion, f"mensaje:{m.id}", pedido=p.numero)


def pedir_aclaracion(session: Session, m: MensajeEntrante, usuario: str, dudas: str | None = None):
    _abrir(m)
    interp = m.interpretacion_json or {}
    texto_dudas = dudas or "; ".join(interp.get("necesita_aclaracion") or []) or "los artículos y las cantidades"
    cliente = rules.cliente_por_remitente(session, m.remitente)
    n = outbox.notificar(
        session,
        cliente.codigo if cliente else None,
        "aclaracion",
        relacion=f"mensaje:{m.id}",
        usuario=usuario,
        dudas=texto_dudas,
    )
    audit.log(session, usuario, "pedir_aclaracion", f"mensaje:{m.id}", notificacion=n.id)
    return n


def descartar(session: Session, m: MensajeEntrante, usuario: str, crear_alta_cliente: bool = False):
    _abrir(m)
    m.estado = "descartado"
    alta = None
    if crear_alta_cliente:
        alta = crear_alta(
            session,
            {
                "nombre_local": f"Contacto por {m.canal} {m.remitente}",
                "tipo": "otro",
                "contacto": "(por confirmar)",
                "telefono": m.remitente if m.remitente.startswith("+") else "",
                "email": m.remitente if "@" in m.remitente else "",
                "direccion": "(por confirmar)",
                "municipio": "(por confirmar)",
                "mensaje": m.texto,
                "origen": f"mensaje:{m.id}",
            },
        )
    for inc in session.scalars(select(IncidenciaPedido).where(IncidenciaPedido.mensaje_id == m.id, IncidenciaPedido.estado == "abierta")):
        inc.estado = "descartada"
        inc.resuelta_por = usuario
        inc.resuelta_en = config.now()
    audit.log(session, usuario, "descartar_mensaje", f"mensaje:{m.id}", alta=alta.id if alta else None)
    return alta


def lineas_propuestas(m: MensajeEntrante) -> list[dict]:
    return list((m.interpretacion_json or {}).get("lineas") or [])


__all__ = ["recibir", "interpretar", "cargar_demo", "crear_pedido", "unir_con_pedido", "pedir_aclaracion", "descartar", "Cliente", "utils"]
