"""Clasificación de llamadas (12.3.1): `pedido | consulta | queja | otro`.

Con `mock`, por palabras clave sobre el texto sin tildes (queja antes que consulta y que pedido). Además de
las de la especificación se admiten sus variantes de género y número (`rota`, `faltaban`) y «cuánto» como
consulta de precio (L03 pregunta «cuánto está la caja»). Con `anthropic`, la herramienta forzada de la v2
con el campo `clasificacion` añadido.
"""

from __future__ import annotations

import json
import re

from .. import config, utils

CLASES = ["pedido", "consulta", "queja", "otro"]
QUEJA = [r"\brot[oa]s?\b", r"\bfaltaban?\b", r"\bmal\b"]
CONSULTA = [r"\bfactura", r"\bprecio", r"\btarifa", r"\bcuanto\b"]
PEDIDO = [r"\bpedido\b", r"\bmandame\b", r"\bponme\b", r"\bcajas\b", r"\bpara el\b"]


def clasificar_mock(texto: str) -> str:
    t = utils.norm_texto(texto)
    for clase, patrones in (("queja", QUEJA), ("consulta", CONSULTA), ("pedido", PEDIDO)):
        if any(re.search(p, t) for p in patrones):
            return clase
    return "otro"


def clasificar_anthropic(session, texto: str, remitente: str) -> str:  # pragma: no cover - requiere red y clave
    import anthropic

    from ..orders.parser import PROMPT_SISTEMA, Interpretacion

    esquema = Interpretacion.model_json_schema()
    esquema["properties"]["clasificacion"] = {"type": "string", "enum": CLASES}
    esquema.setdefault("required", []).append("clasificacion")
    client = anthropic.Anthropic(api_key=config.settings.anthropic_api_key)
    r = client.messages.create(
        model=config.settings.anthropic_model,
        max_tokens=1024,
        system=PROMPT_SISTEMA + "\nClasifica además la llamada como pedido, consulta, queja u otro.",
        tools=[{"name": "registrar_pedido", "description": "Registra la interpretación de la llamada.", "input_schema": esquema}],
        tool_choice={"type": "tool", "name": "registrar_pedido"},
        messages=[{"role": "user", "content": f"Remitente: {remitente}\nTranscripción de la llamada:\n{texto}"}],
    )
    for b in r.content:
        if b.type == "tool_use":
            c = (b.input or {}).get("clasificacion")
            if c in CLASES:
                return c
    raise ValueError("Respuesta sin clasificación: " + json.dumps([b.type for b in r.content]))


def clasificar(session, texto: str, remitente: str = "", proveedor: str | None = None) -> str:
    proveedor = (proveedor or config.settings.ai_provider or "mock").lower()
    if proveedor == "anthropic":
        try:
            return clasificar_anthropic(session, texto, remitente)
        except Exception:  # noqa: BLE001 - sin red o sin clave: se clasifica con el mock
            return clasificar_mock(texto)
    return clasificar_mock(texto)
