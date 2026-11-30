"""Proveedores de lectura de albaranes: `mock` (determinista, por defecto) y `anthropic` (opcional)."""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import time
from functools import lru_cache
from pathlib import Path

from ... import config
from .schema import Extraccion, json_schema

PROMPT_SISTEMA = """Eres un lector de albaranes de un distribuidor de bebidas español. Tu única tarea es transcribir lo que ves en la imagen al esquema de la herramienta registrar_albaran.
1. Copia los valores tal como aparecen. No corrijas, no completes, no deduzcas códigos a partir del nombre del artículo.
2. Si un campo no se ve o es ilegible, pon null y una confianza baja.
3. Las anotaciones manuscritas (faltas, roturas, devoluciones) van literalmente en "anotaciones".
4. "firma.presente" es true solo si hay un trazo de firma en el recuadro de recepción.
5. Si la imagen no es un albarán o no se puede leer, indícalo en tipo_documento y calidad_imagen.
6. La confianza es tu estimación de 0 a 1 de que el valor transcrito es exactamente el del papel."""

AVISO_ANONIMIZACION = (
    "Con el proveedor anthropic la imagen se envía a un servicio externo. Usa solo documentos anonimizados."
)


class ExtractionError(Exception):
    pass


def rutas_confianza(data: dict) -> list[str]:
    rutas = ["cabecera.numero", "cabecera.fecha", "cabecera.cliente", "cabecera.forma_pago", "firma.presente"]
    for i in range(len(data.get("lineas", []))):
        rutas += [f"lineas[{i}].cod", f"lineas[{i}].bultos", f"lineas[{i}].uds"]
    return rutas


# ---------------------------------------------------------------------------
# Mock
# ---------------------------------------------------------------------------


@lru_cache(maxsize=4)
def _indice(directorio: str, firma_dir: str) -> dict[str, dict]:
    """SHA-256 del PNG → contenido del `.truth.json`."""
    idx: dict[str, dict] = {}
    base = Path(directorio)
    if not base.is_dir():
        return idx
    for png in sorted(base.glob("ALB-*.png")):
        truth = png.with_suffix(".truth.json")
        if truth.exists():
            idx[hashlib.sha256(png.read_bytes()).hexdigest()] = json.loads(truth.read_text(encoding="utf-8"))
    return idx


def indice_demo() -> dict[str, dict]:
    d = config.settings.albaranes_demo_dir
    firma = ""
    if d.is_dir():
        firma = ";".join(f"{p.name}:{p.stat().st_mtime_ns}" for p in sorted(d.glob("ALB-*.png")))
    return _indice(str(d), firma)


def aplicar_perturbaciones(verdad: dict, perturbaciones: list[dict]) -> dict:
    data = copy.deepcopy(verdad)
    conf = {ruta: 0.97 for ruta in rutas_confianza(data)}
    for p in perturbaciones:
        t = p["tipo"]
        if t == "cod_nulo":
            data["lineas"][p["linea"]]["cod"] = None
            conf[f"lineas[{p['linea']}].cod"] = p.get("confianza", 0.45)
        elif t == "cod_leido":
            data["lineas"][p["linea"]]["cod"] = p["valor"]
        elif t == "uds_menos_uno":
            data["lineas"][p["linea"]]["uds"] = data["lineas"][p["linea"]]["uds"] - 1
        elif t == "sin_firma":
            data["firma"]["presente"] = False
        elif t == "desenfoque":
            data["calidad_imagen"] = "insuficiente"
        elif t == "ticket":
            data["tipo_documento"] = "otro"
    data["confianza"] = conf
    return data


class MockExtractor:
    nombre = "mock"

    def extract(self, image_bytes: bytes, media_type: str = "image/png") -> dict:
        latencia = config.settings.mock_latency_ms
        if latencia:
            time.sleep(latencia / 1000)
        sha = hashlib.sha256(image_bytes).hexdigest()
        entry = indice_demo().get(sha)
        if entry is None:
            return Extraccion(tipo_documento="otro", calidad_imagen="insuficiente").model_dump()
        data = aplicar_perturbaciones(entry["verdad"], entry.get("perturbaciones", []))
        return Extraccion.model_validate(data).model_dump()


# ---------------------------------------------------------------------------
# Anthropic (opcional; nunca se ejecuta en los tests)
# ---------------------------------------------------------------------------


class AnthropicExtractor:
    nombre = "anthropic"

    def __init__(self) -> None:
        if not config.settings.anthropic_api_key:
            raise ExtractionError("Falta ANTHROPIC_API_KEY para usar el proveedor anthropic.")

    def extract(self, image_bytes: bytes, media_type: str = "image/png") -> dict:
        import anthropic

        client = anthropic.Anthropic(api_key=config.settings.anthropic_api_key)
        try:
            # Nota: sin `temperature` (el modelo por defecto rechaza valores no predeterminados).
            response = client.messages.create(
                model=config.settings.anthropic_model,
                max_tokens=4096,
                system=PROMPT_SISTEMA,
                tools=[
                    {
                        "name": "registrar_albaran",
                        "description": "Registra la transcripción literal del albarán.",
                        "input_schema": json_schema(),
                    }
                ],
                tool_choice={"type": "tool", "name": "registrar_albaran"},
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": media_type,
                                    "data": base64.standard_b64encode(image_bytes).decode("ascii"),
                                },
                            },
                            {"type": "text", "text": "Transcribe este documento con la herramienta registrar_albaran."},
                        ],
                    }
                ],
            )
        except anthropic.APIConnectionError as exc:
            raise ExtractionError(f"Error de red: {exc}") from exc
        except anthropic.APIStatusError as exc:
            raise ExtractionError(f"Error del servicio ({exc.status_code})") from exc
        if response.stop_reason == "refusal":
            raise ExtractionError("El servicio ha rechazado la petición.")
        for block in response.content:
            if block.type == "tool_use" and block.name == "registrar_albaran":
                try:
                    return Extraccion.model_validate(block.input).model_dump()
                except Exception as exc:  # pydantic.ValidationError
                    raise ExtractionError(f"JSON no válido: {exc}") from exc
        raise ExtractionError("La respuesta no contiene la herramienta registrar_albaran.")


def get_extractor(nombre: str | None = None):
    nombre = (nombre or config.settings.ai_provider or "mock").lower()
    if nombre == "anthropic":
        return AnthropicExtractor()
    return MockExtractor()


def media_type_de(data: bytes) -> str | None:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None
