"""Ciclo de vida del pedido (9.1) y fecha de entrega (9.2). Transiciones no listadas → 409."""

from __future__ import annotations

from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, config, utils
from ..logistics import zones
from ..models import Articulo, Cliente, IncidenciaPedido, LineaPedido, MensajeEntrante, Pedido
from ..notify import outbox
from . import rules
from .common import construir_linea, recalcular_totales, siguiente_numero

TRANSICIONES: dict[str, set[str]] = {
    "BORRADOR": {"RECIBIDO"},
    "RECIBIDO": {"PENDIENTE_CONFIRMACION", "CONFIRMADO"},
    "PENDIENTE_CONFIRMACION": {"CONFIRMADO", "RECHAZADO"},
    "CONFIRMADO": {"PLANIFICADO"},
    "PLANIFICADO": {"EN_RUTA"},
    "EN_RUTA": {"ENTREGADO", "ENTREGADO_CON_INCIDENCIA", "NO_ENTREGADO"},
    "NO_ENTREGADO": {"CONFIRMADO"},
    "ENTREGADO": set(),
    "ENTREGADO_CON_INCIDENCIA": set(),
    "RECHAZADO": set(),
}


def transicion(pedido: Pedido, nuevo: str) -> None:
    if nuevo not in TRANSICIONES.get(pedido.estado, set()):
        raise HTTPException(409, f"Transición no permitida: {pedido.estado} → {nuevo}")
    pedido.estado = nuevo


def momento_referencia(session: Session, pedido: Pedido) -> datetime:
    """Momento de confirmación: hora de recepción del mensaje si viene de uno; si no, ahora."""
    if pedido.mensaje_id:
        m = session.get(MensajeEntrante, pedido.mensaje_id)
        if m is not None:
            return m.recibido_en
    return config.now()


def _registrar_hallazgos(session: Session, pedido: Pedido, res: rules.Resultado) -> None:
    for h in res.hallazgos:
        session.add(
            IncidenciaPedido(
                pedido_id=pedido.id,
                mensaje_id=pedido.mensaje_id,
                regla=h.regla,
                severidad=h.severidad,
                mensaje=h.mensaje,
                estado="abierta",
            )
        )


def evaluar_pedido(session: Session, pedido: Pedido, fecha_solicitada: date | None = None) -> rules.Resultado:
    interp = {
        "es_pedido": True,
        "lineas": [
            {"texto_original": f"{lp.bultos} × {lp.articulo_codigo}", "articulo_codigo": lp.articulo_codigo, "bultos": lp.bultos, "confianza": 1.0}
            for lp in pedido.lineas
        ],
        "fecha_solicitada": (fecha_solicitada or pedido.fecha_entrega).isoformat() if (fecha_solicitada or pedido.fecha_entrega) else None,
    }
    return rules.evaluar(
        session,
        interp,
        pedido.cliente,
        pedido.cliente.telefono_whatsapp,
        momento_referencia(session, pedido),
        config.settings.confidence_threshold,
        pedido_id=pedido.id,
        urgente=pedido.urgente,
    )


def crear_pedido(
    session: Session,
    cliente: Cliente,
    lineas: list[tuple[str, int]],
    canal: str,
    usuario: str,
    mensaje: MensajeEntrante | None = None,
    fecha_solicitada: date | None = None,
    urgente: bool = False,
    observaciones: str = "",
    confirmar_ahora: bool = False,
) -> Pedido:
    """Crea un pedido en RECIBIDO y lo lleva a CONFIRMADO o PENDIENTE_CONFIRMACION.

    - Portal sin incidencias: confirmación automática (el propio cliente identificado).
    - Con incidencias o desde un mensaje: PENDIENTE_CONFIRMACION; si la persona lo pide
      expresamente (`confirmar_ahora`) y no hay bloqueantes, se confirma a continuación.
    """
    if not lineas:
        raise HTTPException(422, "El pedido no tiene líneas.")
    pedido = nuevo_borrador(session, cliente, canal, mensaje=mensaje, urgente=urgente, observaciones=observaciones)
    fijar_lineas(session, pedido, lineas)
    return enviar(session, pedido, usuario, fecha_solicitada=fecha_solicitada, confirmar_ahora=confirmar_ahora)


def nuevo_borrador(
    session: Session,
    cliente: Cliente,
    canal: str,
    mensaje: MensajeEntrante | None = None,
    urgente: bool = False,
    observaciones: str = "",
) -> Pedido:
    ahora = config.now()
    pedido = Pedido(
        numero=siguiente_numero(session, ahora),
        cliente_codigo=cliente.codigo,
        canal=canal,
        mensaje_id=mensaje.id if mensaje else None,
        creado_en=ahora,
        estado="BORRADOR",
        urgente=urgente,
        observaciones=observaciones,
    )
    pedido.cliente = cliente
    session.add(pedido)
    session.flush()
    return pedido


def fijar_lineas(session: Session, pedido: Pedido, lineas: list[tuple[str, int]]) -> None:
    """Sustituye las líneas de un pedido no confirmado (agrupa por artículo; bultos ≤ 0 se eliminan)."""
    if pedido.estado not in {"BORRADOR", "RECIBIDO", "PENDIENTE_CONFIRMACION"}:
        raise HTTPException(409, "Solo se pueden cambiar las líneas de un pedido sin confirmar.")
    agregadas: dict[str, int] = {}
    for cod, bultos in lineas:
        agregadas[cod] = agregadas.get(cod, 0) + int(bultos)
    pedido.lineas.clear()
    session.flush()
    for cod, bultos in agregadas.items():
        if bultos <= 0:
            continue
        art = session.get(Articulo, cod)
        if art is None or not art.activo:
            raise HTTPException(422, f"Línea no válida: {cod}")
        pedido.lineas.append(construir_linea(session, pedido.cliente, art, bultos))
    recalcular_totales(pedido)
    session.flush()


def enviar(
    session: Session,
    pedido: Pedido,
    usuario: str,
    fecha_solicitada: date | None = None,
    confirmar_ahora: bool = False,
) -> Pedido:
    """BORRADOR → RECIBIDO → CONFIRMADO o PENDIENTE_CONFIRMACION según reglas y canal."""
    if not pedido.lineas:
        raise HTTPException(422, "El pedido no tiene líneas.")
    cliente = pedido.cliente
    urgente = pedido.urgente
    canal = pedido.canal
    pedido.creado_en = config.now()
    transicion(pedido, "RECIBIDO")
    res = evaluar_pedido(session, pedido, fecha_solicitada)
    pedido.fecha_entrega = res.fecha_propuesta or zones.fecha_entrega(
        session, cliente.zona_codigo, momento_referencia(session, pedido), urgente=urgente, cliente=cliente.codigo
    )
    _registrar_hallazgos(session, pedido, res)
    audit.log(session, usuario, "crear_pedido", f"pedido:{pedido.numero}", canal=canal, reglas=res.reglas)
    if canal == "portal":
        # v4 (13): todo pedido del portal entra a validación en la oficina y nunca se aprueba solo
        # (en la v2, sin hallazgos, se confirmaba automáticamente)
        transicion(pedido, "PENDIENTE_CONFIRMACION")
    else:
        transicion(pedido, "PENDIENTE_CONFIRMACION")
        if confirmar_ahora and not res.bloqueantes:
            confirmar(session, pedido, usuario)
    return pedido


def confirmar(session: Session, pedido: Pedido, usuario: str, automatico: bool = False) -> None:
    if pedido.estado not in {"RECIBIDO", "PENDIENTE_CONFIRMACION", "NO_ENTREGADO"}:
        raise HTTPException(409, f"No se puede confirmar un pedido en estado {pedido.estado}")
    abiertas = session.scalars(
        select(IncidenciaPedido).where(IncidenciaPedido.pedido_id == pedido.id, IncidenciaPedido.estado == "abierta")
    ).all()
    if any(i.severidad == "bloqueante" for i in abiertas):
        raise HTTPException(409, "Hay incidencias bloqueantes abiertas.")
    momento = momento_referencia(session, pedido)
    minima = zones.fecha_entrega(session, pedido.cliente.zona_codigo, momento, urgente=pedido.urgente, cliente=pedido.cliente_codigo)
    if pedido.fecha_entrega is None or pedido.fecha_entrega < minima:
        pedido.fecha_entrega = minima
    for inc in abiertas:
        inc.estado = "resuelta"
        inc.resuelta_por = usuario
        inc.resuelta_en = config.now()
    transicion(pedido, "CONFIRMADO")
    pedido.confirmado_por = usuario
    pedido.confirmado_en = config.now()
    audit.log(
        session,
        usuario,
        "confirmar_pedido",
        f"pedido:{pedido.numero}",
        automatico=automatico,
        fecha_entrega=pedido.fecha_entrega.isoformat(),
    )
    outbox.notificar(
        session,
        pedido.cliente_codigo,
        "recibido",
        relacion=f"pedido:{pedido.id}",
        usuario=usuario,
        numero=pedido.numero,
        cajas=pedido.total_cajas,
        fecha_larga=utils.fecha_larga(pedido.fecha_entrega),
    )


def rechazar(session: Session, pedido: Pedido, usuario: str, motivo: str = "") -> None:
    transicion(pedido, "RECHAZADO")
    for inc in session.scalars(
        select(IncidenciaPedido).where(IncidenciaPedido.pedido_id == pedido.id, IncidenciaPedido.estado == "abierta")
    ):
        inc.estado = "descartada"
        inc.resuelta_por = usuario
        inc.resuelta_en = config.now()
    audit.log(session, usuario, "rechazar_pedido", f"pedido:{pedido.numero}", motivo=motivo)


def marcar_urgente(session: Session, pedido: Pedido, usuario: str) -> None:
    """Solo administración. Siguiente día laborable aunque no sea día de su zona."""
    if pedido.estado not in {"RECIBIDO", "PENDIENTE_CONFIRMACION", "CONFIRMADO"}:
        raise HTTPException(409, "Solo se puede marcar urgente un pedido no planificado.")
    pedido.urgente = True
    pedido.fecha_entrega = zones.fecha_entrega(
        session, pedido.cliente.zona_codigo, momento_referencia(session, pedido), urgente=True, cliente=pedido.cliente_codigo
    )
    audit.log(session, usuario, "marcar_urgente", f"pedido:{pedido.numero}", fecha_entrega=pedido.fecha_entrega.isoformat())


def unir(session: Session, destino: Pedido, lineas: list[tuple[str, int]], usuario: str, origen: str = "") -> None:
    if destino.estado not in {"RECIBIDO", "PENDIENTE_CONFIRMACION", "CONFIRMADO"}:
        raise HTTPException(409, "Solo se puede unir con un pedido no planificado.")
    por_cod = {lp.articulo_codigo: lp for lp in destino.lineas}
    for cod, bultos in lineas:
        art = session.get(Articulo, cod)
        if art is None:
            continue
        if cod in por_cod:
            lp = por_cod[cod]
            nueva = construir_linea(session, destino.cliente, art, lp.bultos + int(bultos))
            lp.bultos, lp.unidades, lp.importe = nueva.bultos, nueva.unidades, nueva.importe
        else:
            lp = construir_linea(session, destino.cliente, art, int(bultos))
            destino.lineas.append(lp)
            por_cod[cod] = lp
    recalcular_totales(destino)
    audit.log(session, usuario, "unir_pedido", f"pedido:{destino.numero}", origen=origen, lineas=lineas)


def no_entregado_a_confirmado(session: Session, pedido: Pedido, dia: date, usuario: str) -> None:
    """NO_ENTREGADO vuelve a CONFIRMADO para el siguiente día de su zona."""
    transicion(pedido, "CONFIRMADO")
    dias = zones.dias_cliente(session, pedido.cliente)
    pedido.fecha_entrega = zones.siguiente_dia_zona(dias, dia)
    audit.log(session, usuario, "reprogramar_pedido", f"pedido:{pedido.numero}", fecha_entrega=pedido.fecha_entrega.isoformat())


def linea_resumen(lp: LineaPedido) -> str:
    return f"{lp.bultos} × {lp.articulo.denominacion}"
