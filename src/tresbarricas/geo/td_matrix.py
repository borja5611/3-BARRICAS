"""Matriz dependiente de la hora (6.4).

Pasadas: (1) matriz con la franja de salida de Algete; resolver; (2) cada fila con la franja de la hora de
salida prevista de ese origen en la solución anterior; resolver de nuevo; (3) repetir hasta que ninguna
llegada cambie más de 2 min o se llegue a 3 pasadas. Se registra el nº de pasadas.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

import numpy as np

from ..traffic import perfil as perfiles
from .grafo import Grafo
from .router import Matriz, Router

MAX_PASADAS = 3
TOLERANCIA_MIN = 2.0


def router_con_trafico(g: Grafo, perfil: perfiles.Perfil, fecha: date) -> Router:
    tipo = perfiles.tipo_dia(fecha)

    def factores(franja: int) -> np.ndarray:
        return perfil.factores_aristas(g.grupo, g.anillo, franja, tipo)

    return Router(g, factores, version_trafico=f"{perfil.version}|{tipo}")


# Corrección por tramos reales (7.4): devuelve un multiplicador n × n para la matriz de tiempos.
Correccion = Callable[[Matriz, Grafo, date], np.ndarray]


@dataclass
class SolucionTD:
    """Lo que el resolvedor devuelve a cada pasada: minuto de llegada y de salida por índice de punto."""

    llegadas: dict[int, float]
    salidas: dict[int, float]
    datos: object = None


@dataclass
class ResultadoTD:
    solucion: SolucionTD
    matriz: Matriz
    segundos: np.ndarray  # matriz final usada (con corrección si la hay)
    pasadas: list[dict] = field(default_factory=list)

    @property
    def n_pasadas(self) -> int:
        return len(self.pasadas)


def segundos_corregidos(m: Matriz, g: Grafo, fecha: date, correccion: Correccion | None) -> np.ndarray:
    if correccion is None:
        return m.segundos
    mult = np.clip(correccion(m, g, fecha), 0.6, 2.5)
    return m.segundos * mult


def resolver_td(
    router: Router,
    nodos: list[int],
    salida_min: float,
    fecha: date,
    resolver: Callable[[Matriz, np.ndarray], SolucionTD],
    correccion: Correccion | None = None,
    max_pasadas: int = MAX_PASADAS,
    tolerancia_min: float = TOLERANCIA_MIN,
) -> ResultadoTD:
    n = len(nodos)
    franjas = [perfiles.franja_de_minuto(salida_min)] * n
    pasadas: list[dict] = []
    anterior: dict[int, float] | None = None
    resultado: ResultadoTD | None = None
    for k in range(1, max_pasadas + 1):
        m = router.matriz(nodos, franjas)
        seg = segundos_corregidos(m, router.g, fecha, correccion)
        sol = resolver(m, seg)
        cambio = None
        if anterior is not None:
            comunes = set(anterior) & set(sol.llegadas)
            cambio = max((abs(sol.llegadas[i] - anterior[i]) for i in comunes), default=0.0)
        pasadas.append({
            "pasada": k,
            "franjas": sorted({perfiles.hhmm_franja(f) for f in franjas}),
            "cambio_max_min": None if cambio is None else round(float(cambio), 1),
        })
        resultado = ResultadoTD(sol, m, seg, pasadas)
        if cambio is not None and cambio <= tolerancia_min:
            break
        nuevas = [perfiles.franja_de_minuto(sol.salidas[i]) if i in sol.salidas else franjas[i] for i in range(n)]
        if nuevas == franjas:
            break
        anterior = dict(sol.llegadas)
        franjas = nuevas
    assert resultado is not None
    return resultado
