"""Contrato JSON de extracción de albaranes (Pydantic). Sin cambios respecto a la v1."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Cabecera(BaseModel):
    emisor: str | None = None
    numero: str | None = None
    fecha: str | None = None
    cliente: str | None = None
    agente: str | None = None
    forma_pago: str | None = None


class Linea(BaseModel):
    cod: str | None = None
    art: str | None = None
    bultos: float | None = None
    uds: float | None = None


class Totales(BaseModel):
    importe: float | None = None


class Firma(BaseModel):
    presente: bool = False


class Extraccion(BaseModel):
    tipo_documento: Literal["albaran", "ticket", "factura", "otro"]
    calidad_imagen: Literal["suficiente", "insuficiente"]
    cabecera: Cabecera = Field(default_factory=Cabecera)
    lineas: list[Linea] = Field(default_factory=list)
    totales: Totales = Field(default_factory=Totales)
    firma: Firma = Field(default_factory=Firma)
    anotaciones: list[str] = Field(default_factory=list)
    confianza: dict[str, float] = Field(default_factory=dict)


def json_schema() -> dict:
    """JSON Schema para la herramienta `registrar_albaran`."""
    return Extraccion.model_json_schema()
