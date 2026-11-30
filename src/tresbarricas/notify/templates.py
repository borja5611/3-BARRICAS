"""Plantillas de avisos de servicio (12.2, literales). Categoría WhatsApp `utility`: nunca promociones."""

from __future__ import annotations

PLANTILLAS: dict[str, dict[str, str]] = {
    "recibido": {
        "cuando": "Pedido pasa a CONFIRMADO",
        "texto": "3Barricas: hemos recibido tu pedido {numero} ({cajas} cajas). Te lo llevamos el {fecha_larga}.",
    },
    "aclaracion": {
        "cuando": "Botón «Pedir aclaración»",
        "texto": "3Barricas: para preparar tu pedido necesitamos que nos confirmes: {dudas}. Gracias.",
    },
    "franja": {
        "cuando": "Plan aprobado",
        "texto": "3Barricas: mañana {fecha_corta} llegamos a {local} entre las {inicio} y las {fin}.",
    },
    "en_camino": {
        "cuando": "Conductor pulsa «Voy de camino»",
        "texto": "3Barricas: vamos de camino. Llegada estimada entre {inicio} y {fin}.",
    },
    "entregado": {
        "cuando": "Entrega registrada",
        "texto": "3Barricas: pedido {numero} entregado a las {hora}. Albarán digital: {enlace_portal}.",
    },
    "incidencia": {
        "cuando": "Cliente abre incidencia",
        "texto": "3Barricas: hemos registrado tu incidencia sobre {numero}. Te contestamos hoy.",
    },
}

COSTE_UTILITY_EUR = 0.0166  # tarifa utility de referencia en España, 2026 («verificar tarifa vigente»)


def render(plantilla: str, **ctx) -> str:
    return PLANTILLAS[plantilla]["texto"].format(**ctx)
