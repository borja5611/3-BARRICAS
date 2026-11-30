"""Utilidades comunes: parámetros, fechas y formatos visibles (es-ES)."""

from __future__ import annotations

import unicodedata
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
DIAS_CORTOS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
MESES = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
]

GENERIC_ERROR = "No se ha podido completar la acción. Se ha registrado el error."
FOOTER_INTERNO = "Prototipo con datos ficticios · La IA propone, una persona decide"
PAGE_SIZE = 25


# ---------------------------------------------------------------------------
# Texto
# ---------------------------------------------------------------------------


def sin_tildes(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def norm_texto(texto: str) -> str:
    """Minúsculas y sin tildes (para comparar y buscar)."""
    return sin_tildes(texto or "").lower()


# ---------------------------------------------------------------------------
# Parámetros
# ---------------------------------------------------------------------------


def param(session: Session, clave: str, default: str | None = None) -> str:
    from .models import Parametro

    p = session.get(Parametro, clave)
    if p is None:
        if default is None:
            raise KeyError(clave)
        return default
    return p.valor


def param_float(session: Session, clave: str, default: float | None = None) -> float:
    return float(param(session, clave, None if default is None else str(default)))


def all_params(session: Session) -> dict[str, str]:
    from .models import Parametro

    return {p.clave: p.valor for p in session.scalars(select(Parametro))}


# ---------------------------------------------------------------------------
# Fechas y horas
# ---------------------------------------------------------------------------


def hhmm_to_min(valor: str) -> int:
    h, m = valor.split(":")
    return int(h) * 60 + int(m)


def min_to_hhmm(minutos: float) -> str:
    m = int(round(minutos))
    return f"{m // 60:02d}:{m % 60:02d}"


def parse_hhmm(valor: str) -> time:
    h, m = valor.split(":")
    return time(int(h), int(m))


def fecha_corta(d: date | datetime | None) -> str:
    if d is None:
        return "—"
    return d.strftime("%d/%m/%Y")


def fecha_dm(d: date) -> str:
    return d.strftime("%d/%m")


def fecha_larga(d: date) -> str:
    """«miércoles 2 de diciembre»."""
    return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]}"


def fecha_hora(d: datetime | None) -> str:
    if d is None:
        return "—"
    return d.strftime("%d/%m/%Y %H:%M")


def es_laborable(d: date) -> bool:
    return d.weekday() < 5


def siguiente_laborable(d: date) -> date:
    n = d + timedelta(days=1)
    while not es_laborable(n):
        n += timedelta(days=1)
    return n


def laborables_entre(inicio: date, fin: date) -> list[date]:
    out = []
    d = inicio
    while d <= fin:
        if es_laborable(d):
            out.append(d)
        d += timedelta(days=1)
    return out


# ---------------------------------------------------------------------------
# Números
# ---------------------------------------------------------------------------

CENT = Decimal("0.01")


def money(valor) -> Decimal:
    return Decimal(str(valor)).quantize(CENT, rounding=ROUND_HALF_UP)


def num_es(valor, decimales: int = 0) -> str:
    """Formato es-ES: punto de miles y coma decimal."""
    if valor is None:
        return "—"
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return str(valor)
    s = f"{v:,.{decimales}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def eur(valor, decimales: int = 2) -> str:
    return f"{num_es(valor, decimales)} €"


def pct(valor, decimales: int = 0) -> str:
    if valor is None:
        return "—"
    return f"{num_es(float(valor) * 100, decimales)} %"
