"""Interpretación de mensajes en pedidos (9.4 y 9.7): proveedor `mock` determinista y `anthropic`."""

from __future__ import annotations

import json
import re
from datetime import date, timedelta

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config, utils
from ..models import Articulo, Cliente, Pedido

# ---------------------------------------------------------------------------
# Contrato JSON de interpretación (9.4)
# ---------------------------------------------------------------------------


class LineaInterpretada(BaseModel):
    texto_original: str
    articulo_codigo: str | None = None
    bultos: int | None = None
    confianza: float = Field(ge=0, le=1)


class Interpretacion(BaseModel):
    es_pedido: bool
    cliente_detectado: str | None = None
    lineas: list[LineaInterpretada] = Field(default_factory=list)
    fecha_solicitada: str | None = None
    observaciones: str = ""
    necesita_aclaracion: list[str] = Field(default_factory=list)


PROMPT_SISTEMA = """Eres el asistente de pedidos de un distribuidor de vino a hostelería en Madrid. Conviertes mensajes de clientes en pedidos usando SOLO los artículos del catálogo que se te da.
1. Si un artículo no se puede identificar con seguridad, deja articulo_codigo en null, pon confianza baja y añade la duda en necesita_aclaracion.
2. No inventes cantidades ni artículos. "Lo de siempre" no es un pedido concreto: márcalo como aclaración.
3. Convierte días ("el miércoles", "mañana") a fecha ISO tomando como hoy la fecha indicada.
4. Si el mensaje no es un pedido (información, quejas, saludos), es_pedido = false.
5. Nunca confirmes nada al cliente: una persona revisa cada pedido."""

# ---------------------------------------------------------------------------
# Mock (diccionario literal de sinónimos; la coincidencia más larga gana)
# ---------------------------------------------------------------------------

SINONIMOS: dict[str, str] = {
    "petit pittacum": "05011",
    "pittacum crianza": "05010",
    "pittacum": "05010",
    "dominio de tares": "10199",
    "tares": "10199",
    "protos roble": "10210",
    "protos": "10210",
    "protos crianza": "10211",
    "terras gauda": "20101",
    "rosal": "20101",
    "verdejo de bornos": "20201",
    "bornos": "20201",
    "verdejo": "20201",
    "eguia crianza": "20301",
    "eguia": "20301",
    "quinta sardonia": "20401",
    "sardonia": "20401",
    "heraclio": "20501",
    "estola": "20601",
    "sarria": "20701",
    "royal oporto": "20801",
    "oporto": "20801",
    "moet": "20901",
}
_SIN_RE = re.compile(
    r"\b(" + "|".join(re.escape(s) for s in sorted(SINONIMOS, key=len, reverse=True)) + r")\b"
)
NUMEROS = {
    "un": 1,
    "una": 1,
    "uno": 1,
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
}
_NUM_RE = re.compile(r"\b(\d+|" + "|".join(NUMEROS) + r")\b")
_CAJA_RE = re.compile(r"\b(cajas?|cj)\b")
_SEPARADORES = re.compile(r"[,;.!?\n]|\s+y\s+")
DIAS_SEMANA = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6}
_PISTAS_PEDIDO = ("lo de siempre", "pedido", "pon ", "manda", "necesit", "caja", "añade", "anade")


def _cantidad(fragmento: str) -> int | None:
    nums = _NUM_RE.findall(fragmento)
    if not nums:
        return None
    ultimo = nums[-1]
    return int(ultimo) if ultimo.isdigit() else NUMEROS[ultimo]


def fecha_desde_texto(texto_norm: str, hoy: date) -> date | None:
    if re.search(r"\bpasado manana\b", texto_norm):
        return hoy + timedelta(days=2)
    if re.search(r"\bmanana\b", texto_norm):
        return hoy + timedelta(days=1)
    for palabra, wd in DIAS_SEMANA.items():
        if re.search(rf"\b{palabra}\b", texto_norm):
            delta = (wd - hoy.weekday()) % 7 or 7
            return hoy + timedelta(days=delta)
    return None


def interpretar_mock(session: Session, texto: str, remitente: str, hoy: date) -> Interpretacion:
    from .rules import cliente_por_remitente

    cliente = cliente_por_remitente(session, remitente)
    norm = utils.norm_texto(texto)
    lineas: list[LineaInterpretada] = []
    dudas: list[str] = []
    for segmento in _SEPARADORES.split(norm):
        seg = segmento.strip()
        if not seg:
            continue
        matches = list(_SIN_RE.finditer(seg))
        if matches:
            inicio = 0
            for m in matches:
                cantidad = _cantidad(seg[inicio : m.start()])
                original = seg[inicio : m.end()].strip()
                codigo = SINONIMOS[m.group(1)]
                conf = 0.95 if " " in m.group(1) else 0.9
                if cantidad is None:
                    dudas.append(f"cuántas cajas de {m.group(1)}")
                    conf = 0.5
                lineas.append(LineaInterpretada(texto_original=original, articulo_codigo=codigo, bultos=cantidad, confianza=conf))
                inicio = m.end()
        elif _NUM_RE.search(seg) and _CAJA_RE.search(seg):
            # Cantidad de cajas sin artículo reconocible: línea dudosa
            m = _NUM_RE.search(seg)
            original = seg[m.start() :].strip()
            resto = re.sub(r"^\S+\s+(cajas?|cj)?\s*(de\s+)?", "", original).strip()
            lineas.append(LineaInterpretada(texto_original=original, articulo_codigo=None, bultos=_cantidad(original), confianza=0.3))
            dudas.append(f"qué artículo es «{resto}»")
    es_pedido = bool(lineas) or any(p in norm for p in _PISTAS_PEDIDO)
    observaciones = []
    if lineas and re.search(r"\blo de siempre\b", norm):
        # «Lo de siempre» con más artículos (v3, llamadas): no es un pedido concreto → aclaración (regla 2)
        lineas.insert(0, LineaInterpretada(texto_original="lo de siempre", articulo_codigo=None, bultos=None, confianza=0.3))
        dudas.append("qué incluye «lo de siempre»")
    if es_pedido and (not lineas or lineas[0].texto_original == "lo de siempre"):
        dudas.append("qué artículos y cuántas cajas quieres")
        if cliente is not None:
            ultimo = session.scalar(
                select(Pedido)
                .where(Pedido.cliente_codigo == cliente.codigo, Pedido.estado.notin_(["BORRADOR", "RECHAZADO"]))
                .order_by(Pedido.creado_en.desc(), Pedido.id.desc())
            )
            if ultimo is not None:
                detalle = ", ".join(f"{lp.bultos} × {lp.articulo.denominacion}" for lp in ultimo.lineas)
                observaciones.append(f"Sugerencia: repetir el último pedido {ultimo.numero} ({detalle}).")
    if re.search(r"\burgente\b", norm):
        observaciones.append("El cliente indica que es urgente.")
    fecha = fecha_desde_texto(norm, hoy) if es_pedido else None
    return Interpretacion(
        es_pedido=es_pedido,
        cliente_detectado=cliente.codigo if cliente else None,
        lineas=lineas if es_pedido else [],
        fecha_solicitada=fecha.isoformat() if fecha else None,
        observaciones=" ".join(observaciones),
        necesita_aclaracion=dudas if es_pedido else [],
    )


def sugerencia_ultimo_pedido(session: Session, cliente_codigo: str | None) -> Pedido | None:
    if not cliente_codigo:
        return None
    return session.scalar(
        select(Pedido)
        .where(Pedido.cliente_codigo == cliente_codigo, Pedido.estado.notin_(["BORRADOR", "RECHAZADO"]))
        .order_by(Pedido.creado_en.desc(), Pedido.id.desc())
    )


# ---------------------------------------------------------------------------
# Anthropic (opcional; nunca se ejecuta en los tests)
# ---------------------------------------------------------------------------


class InterpretacionError(Exception):
    pass


def interpretar_anthropic(session: Session, texto: str, remitente: str, hoy: date) -> Interpretacion:
    import anthropic

    from .rules import cliente_por_remitente

    if not config.settings.anthropic_api_key:
        raise InterpretacionError("Falta ANTHROPIC_API_KEY para usar el proveedor anthropic.")
    catalogo = [
        {"codigo": a.codigo, "denominacion": a.denominacion, "bodega": a.bodega_codigo, "uds_por_bulto": a.uds_por_bulto}
        for a in session.scalars(select(Articulo).where(Articulo.activo.is_(True)).order_by(Articulo.codigo))
    ]
    system = (
        PROMPT_SISTEMA
        + "\n\nCatálogo activo (JSON):\n"
        + json.dumps(catalogo, ensure_ascii=False)
        + f"\n\nHoy es {utils.DIAS[hoy.weekday()]} {hoy.isoformat()}."
    )
    client = anthropic.Anthropic(api_key=config.settings.anthropic_api_key)
    try:
        # Sin `temperature`: el modelo por defecto rechaza valores no predeterminados.
        response = client.messages.create(
            model=config.settings.anthropic_model,
            max_tokens=2048,
            system=system,
            tools=[
                {
                    "name": "registrar_pedido",
                    "description": "Registra la interpretación del mensaje como propuesta de pedido.",
                    "input_schema": Interpretacion.model_json_schema(),
                }
            ],
            tool_choice={"type": "tool", "name": "registrar_pedido"},
            messages=[{"role": "user", "content": f"Remitente: {remitente}\nMensaje:\n{texto}"}],
        )
    except anthropic.APIConnectionError as exc:
        raise InterpretacionError(f"Error de red: {exc}") from exc
    except anthropic.APIStatusError as exc:
        raise InterpretacionError(f"Error del servicio ({exc.status_code})") from exc
    if response.stop_reason == "refusal":
        raise InterpretacionError("El servicio ha rechazado la petición.")
    for block in response.content:
        if block.type == "tool_use" and block.name == "registrar_pedido":
            interp = Interpretacion.model_validate(block.input)
            # El cliente se detecta siempre por el remitente, no por la IA (9.4).
            cliente = cliente_por_remitente(session, remitente)
            interp.cliente_detectado = cliente.codigo if cliente else None
            return interp
    raise InterpretacionError("La respuesta no contiene la herramienta registrar_pedido.")


def interpretar(session: Session, texto: str, remitente: str, hoy: date, proveedor: str | None = None) -> Interpretacion:
    proveedor = (proveedor or config.settings.ai_provider or "mock").lower()
    if proveedor == "anthropic":
        return interpretar_anthropic(session, texto, remitente, hoy)
    return interpretar_mock(session, texto, remitente, hoy)


__all__ = ["Interpretacion", "LineaInterpretada", "interpretar", "PROMPT_SISTEMA", "SINONIMOS", "Cliente"]
