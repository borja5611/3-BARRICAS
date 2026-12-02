"""Migraciones aditivas (v4, sección 18): tablas nuevas y columnas nuevas con valor por defecto.

Nunca renombra ni elimina columnas. `create_all` crea las tablas que falten; las columnas que falten en
tablas existentes se añaden con `ALTER TABLE … ADD COLUMN … DEFAULT …` usando el `server_default` del modelo.
Se ejecuta al configurar el motor de base de datos (una vez por base).
"""

from __future__ import annotations

import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

log = logging.getLogger("tresbarricas.migraciones")
_hechas: set[str] = set()


def _default_sql(col) -> str:
    sd = col.server_default
    if sd is None:
        return ""
    arg = getattr(sd, "arg", None)
    if arg is None:
        return ""
    valor = arg.text if hasattr(arg, "text") else str(arg)
    if not (valor.startswith("'") or valor.replace(".", "", 1).lstrip("-").isdigit() or valor.upper() in {"NULL", "CURRENT_TIMESTAMP"}):
        valor = "'" + valor.replace("'", "''") + "'"
    return f" DEFAULT {valor}"


def aplicar(engine: Engine, forzar: bool = False) -> list[str]:
    """Añade tablas y columnas que falten. Devuelve la lista de cambios hechos."""
    clave = str(engine.url)
    if clave in _hechas and not forzar:
        return []
    from . import models  # noqa: F401  (registra las tablas)
    from .db import Base

    cambios: list[str] = []
    insp = inspect(engine)
    existentes = set(insp.get_table_names())
    if not existentes:
        # Base vacía: la crea quien corresponda (seed, mundo-v3, tests)
        _hechas.add(clave)
        return []
    nuevas = [t for t in Base.metadata.sorted_tables if t.name not in existentes]
    if nuevas:
        Base.metadata.create_all(engine, tables=nuevas)
        cambios += [f"tabla {t.name}" for t in nuevas]
    with engine.begin() as con:
        for tabla in Base.metadata.sorted_tables:
            if tabla.name not in existentes:
                continue
            cols = {c["name"] for c in insp.get_columns(tabla.name)}
            for col in tabla.columns:
                if col.name in cols:
                    continue
                tipo = col.type.compile(dialect=engine.dialect)
                con.execute(text(f'ALTER TABLE "{tabla.name}" ADD COLUMN "{col.name}" {tipo}{_default_sql(col)}'))
                cambios.append(f"columna {tabla.name}.{col.name}")
    # Parámetros nuevos (filas, no esquema): solo en bases ya sembradas
    try:
        from sqlalchemy.orm import Session

        from . import parametros_v4

        with Session(engine) as s:
            if s.execute(text("SELECT COUNT(*) FROM parametro")).scalar():
                if parametros_v4.asegurar(s):
                    cambios.append("parámetros v4")
                s.commit()
    except Exception:  # noqa: BLE001
        log.exception("No se han podido añadir los parámetros v4")
    if cambios:
        log.info("Migración aditiva: %s", ", ".join(cambios))
    _hechas.add(clave)
    return cambios
