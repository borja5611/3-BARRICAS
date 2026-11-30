"""Bandeja de salida simulada de avisos de servicio (sección 12)."""

from __future__ import annotations

from datetime import date, datetime, time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, config
from ..models import Cliente, Notificacion
from . import providers, templates


def notificar(
    session: Session,
    cliente_codigo: str | None,
    plantilla: str,
    relacion: str = "",
    usuario: str = "sistema",
    **ctx,
) -> Notificacion:
    """Crea un aviso. Solo queda en bandeja si el cliente acepta avisos; si no, se registra como omitido."""
    texto = templates.render(plantilla, **ctx)
    cliente = session.get(Cliente, cliente_codigo) if cliente_codigo else None
    estado = "en_bandeja" if cliente is not None and cliente.acepta_avisos else "omitida_sin_consentimiento"
    n = Notificacion(
        cliente_codigo=cliente_codigo,
        canal="whatsapp",
        plantilla=plantilla,
        categoria_meta="utility",
        texto=texto,
        creada_en=config.now(),
        estado=estado,
        relacion=relacion,
    )
    session.add(n)
    session.flush()
    providers.get_provider().send(n)
    audit.log(session, usuario, "aviso_" + estado, f"notificacion:{n.id}", plantilla=plantilla, relacion=relacion)
    return n


def marcar_enviada(session: Session, n: Notificacion, usuario: str) -> None:
    if n.estado != "en_bandeja":
        return
    n.estado = "enviada_simulada"
    providers.get_provider().send(n)
    audit.log(session, usuario, "marcar_aviso_enviado", f"notificacion:{n.id}")


def coste_estimado(n_mensajes: int) -> float:
    return round(n_mensajes * templates.COSTE_UTILITY_EUR, 4)


def resumen(session: Session, desde: date, hasta: date) -> dict:
    q = (
        select(Notificacion.plantilla, Notificacion.estado, func.count())
        .where(Notificacion.creada_en >= datetime.combine(desde, time.min))
        .where(Notificacion.creada_en <= datetime.combine(hasta, time.max))
        .group_by(Notificacion.plantilla, Notificacion.estado)
    )
    por_plantilla: dict[str, int] = {}
    omitidas = 0
    for plantilla, estado, n in session.execute(q).all():
        if estado == "omitida_sin_consentimiento":
            omitidas += n
        else:
            por_plantilla[plantilla] = por_plantilla.get(plantilla, 0) + n
    total = sum(por_plantilla.values())
    return {
        "por_plantilla": por_plantilla,
        "mensajes": total,
        "omitidas_sin_consentimiento": omitidas,
        "coste_estimado_eur": coste_estimado(total),
        "nota": "Tarifa utility de referencia 0,0166 €/mensaje (verificar tarifa vigente)",
    }
