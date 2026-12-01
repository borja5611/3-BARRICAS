"""Entorno Jinja2 compartido, filtros es-ES y helpers de respuesta."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.templating import Jinja2Templates

from .. import auth, config, utils

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
env = templates.env
env.filters["fecha"] = utils.fecha_corta
env.filters["fecha_larga"] = utils.fecha_larga
env.filters["fecha_hora"] = utils.fecha_hora
env.filters["num"] = utils.num_es
env.filters["eur"] = utils.eur
env.filters["pct"] = utils.pct
env.globals["FOOTER_INTERNO"] = utils.FOOTER_INTERNO
env.globals["ROL_NOMBRE"] = auth.ROL_NOMBRE


def csrf_token(request: Request) -> str:
    """Token CSRF firmado por sesión (4.3). Vacío si no hay sesión de equipo."""
    try:
        from .. import seguridad_web

        return seguridad_web.token_csrf(request)
    except Exception:  # noqa: BLE001
        return ""


def json_para_script(valor) -> str:
    """JSON seguro dentro de <script type="application/json"> (escapa «</»)."""
    import json

    texto = valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False)
    return texto.replace("</", r"<\/")

ESTADO_PEDIDO_TEXTO = {
    "BORRADOR": "Borrador",
    "RECIBIDO": "Recibido",
    "PENDIENTE_CONFIRMACION": "Pendiente de confirmar",
    "CONFIRMADO": "Confirmado",
    "PLANIFICADO": "En reparto",
    "EN_RUTA": "En camino",
    "ENTREGADO": "Entregado",
    "ENTREGADO_CON_INCIDENCIA": "Entregado con incidencia",
    "NO_ENTREGADO": "No entregado",
    "RECHAZADO": "Rechazado",
}
ESTADO_DOC_TEXTO = {
    "RECIBIDO": "Recibido",
    "EXTRAIDO": "Extraído",
    "ERROR_EXTRACCION": "Error de lectura",
    "VALIDADO_AUTOMATICO": "Validado sin intervención",
    "EN_MUESTREO": "En muestreo de supervisión",
    "PENDIENTE_REVISION": "Pendiente de revisión",
    "CONFIRMADO": "Confirmado por persona",
    "CORREGIDO": "Corregido por persona",
    "RECHAZADO": "Rechazado · nueva captura",
}
_BADGE = {
    "verde": {
        "CONFIRMADO", "ENTREGADO", "VALIDADO_AUTOMATICO", "CORREGIDO", "aprobado", "entregada",
        "convertido", "hecha", "convertida", "en_bandeja", "enviada_simulada", "cerrado", "propuesta_aprobada",
    },
    "ambar": {
        "PENDIENTE_CONFIRMACION", "EN_MUESTREO", "PENDIENTE_REVISION", "borrador", "pendiente", "nuevo",
        "interpretado", "abierta", "nueva", "en_camino", "aviso", "contactada", "calculado",
    },
    "rojo": {
        "RECHAZADO", "ERROR_EXTRACCION", "NO_ENTREGADO", "ENTREGADO_CON_INCIDENCIA", "no_entregada",
        "entregada_con_incidencia", "bloqueante", "descartado", "descartada", "omitida_sin_consentimiento",
    },
    "azul": {"PLANIFICADO", "EN_RUTA", "en_curso"},
}


def badge_class(estado: str | None) -> str:
    for color, values in _BADGE.items():
        if estado in values:
            return color
    return "gris"


def estado_texto(estado: str | None) -> str:
    if estado is None:
        return "—"
    return ESTADO_PEDIDO_TEXTO.get(estado) or ESTADO_DOC_TEXTO.get(estado) or estado.replace("_", " ")


env.filters["badge"] = badge_class
env.filters["estado"] = estado_texto


def render(request: Request, name: str, status_code: int = 200, **context: Any):
    user = getattr(request.state, "user", None)
    nav = auth.nav_for(user.rol) if user is not None else []
    panel_ctx: dict = {}
    if user is not None and user.rol in auth.OFICINA and name.startswith("interno/"):
        from . import panel

        panel_ctx = panel.contexto(user, request.url.path)
    path = request.url.path
    matches = [href for _, href in nav if path == href or path.startswith(href + "/")]
    base = {
        "request": request,
        "user": user,
        "nav": nav,
        "nav_activo": max(matches, key=len) if matches else None,
        "path": request.url.path,
        "hoy": config.today(),
        "csrf_token": csrf_token(request),
        **panel_ctx,
    }
    base.update(context)
    return templates.TemplateResponse(request, name, base, status_code=status_code)
