"""Matriz de distancias y tiempos dependiente de la franja (sección 10.1)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

from . import traffic

RADIO_TIERRA_KM = 6371.0


@dataclass(frozen=True)
class Punto:
    codigo: str
    lat: float
    lon: float
    urbana: bool = False
    zbe: bool = False


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * RADIO_TIERRA_KM * math.asin(math.sqrt(a))


def distancia_m(a: Punto, b: Punto, factor_carretera: float) -> int:
    """Haversine × factor de carretera, en metros enteros."""
    return int(round(haversine_km(a.lat, a.lon, b.lat, b.lon) * factor_carretera * 1000))


def tiempo_s(dist_m: int, a: Punto, b: Punto, minuto_salida: float) -> int:
    """Segundos de viaje: velocidad urbana si algún extremo está en zona urbana."""
    if dist_m == 0:
        return 0
    v = traffic.velocidad(minuto_salida, a.urbana or b.urbana)
    return int(round(dist_m / 1000 / v * 3600))


class TravelMatrixProvider(Protocol):
    def matrix(self, points: list[Punto], franja: int | list[int]) -> tuple[list[list[int]], list[list[int]]]:
        """Devuelve (distancias en m, duraciones en s).

        `franja` es el índice de la franja de salida (tabla 6.11) para todos los orígenes o una
        lista con la franja de salida de cada origen.
        """
        ...


class HaversineTrafficProvider:
    """Proveedor por defecto: haversine × factor de carretera y velocidad por franja."""

    def __init__(self, factor_carretera: float = 1.35):
        self.factor_carretera = factor_carretera

    def matrix(self, points: list[Punto], franja: int | list[int]) -> tuple[list[list[int]], list[list[int]]]:
        n = len(points)
        franjas = franja if isinstance(franja, list) else [franja] * n
        dist = [[0] * n for _ in range(n)]
        dur = [[0] * n for _ in range(n)]
        for i, a in enumerate(points):
            salida = traffic.FRANJAS[franjas[i]].inicio_min
            for j, b in enumerate(points):
                if i == j:
                    continue
                d = distancia_m(a, b, self.factor_carretera)
                dist[i][j] = d
                dur[i][j] = tiempo_s(d, a, b, salida)
        return dist, dur


class GoogleRouteMatrixProvider:
    """Routes API, facturación por elemento; activar en producción con datos reales."""

    def matrix(self, points: list[Punto], franja: int | list[int]):  # pragma: no cover
        raise NotImplementedError(
            "Routes API, facturación por elemento; activar en producción con datos reales"
        )
