"""Franjas de tráfico (tabla 6.11, literal). Velocidades ficticias a calibrar con datos reales."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Franja:
    nombre: str
    inicio_min: int  # minuto del día (incluido)
    fin_min: int  # minuto del día (incluido)
    vel_urbana: float  # km/h
    vel_interurbana: float  # km/h


FRANJAS: list[Franja] = [
    Franja("07:00–08:59", 7 * 60, 8 * 60 + 59, 15, 40),
    Franja("09:00–10:59", 9 * 60, 10 * 60 + 59, 19, 50),
    Franja("11:00–13:59", 11 * 60, 13 * 60 + 59, 22, 55),
    Franja("14:00–15:59", 14 * 60, 15 * 60 + 59, 18, 45),
]


def franja_de(minuto: float) -> Franja:
    """Franja de una hora de salida (minuto del día). Fuera de la tabla se usa la más cercana."""
    m = int(minuto)
    for f in FRANJAS:
        if f.inicio_min <= m <= f.fin_min:
            return f
    return FRANJAS[0] if m < FRANJAS[0].inicio_min else FRANJAS[-1]


def indice_franja(minuto: float) -> int:
    return FRANJAS.index(franja_de(minuto))


def velocidad(minuto_salida: float, urbana: bool) -> float:
    f = franja_de(minuto_salida)
    return f.vel_urbana if urbana else f.vel_interurbana
