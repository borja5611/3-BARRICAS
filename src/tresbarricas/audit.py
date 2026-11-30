"""Registro de actividad: toda acción que cambia estado, login/logout y consultas al asistente."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from . import config
from .models import RegistroActividad


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def log(session: Session, usuario: str | None, accion: str, objeto: str = "", **detalle: Any) -> RegistroActividad:
    entry = RegistroActividad(
        fecha=config.now(),
        usuario=usuario or "sistema",
        accion=accion,
        objeto=objeto,
        detalle_json=_jsonable(detalle) if detalle else None,
    )
    session.add(entry)
    return entry
