"""Comparaciones honestas (v4, 11.7 y 11.19): bootstrap pareado con semilla fija.

Las diferencias se miden siempre «campeón − aspirante» con los mismos días (positivo = el aspirante mejora).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SEMILLA_BOOTSTRAP = 20261201
REMUESTREOS = 2000


@dataclass(frozen=True)
class Intervalo:
    media: float
    bajo: float
    alto: float
    n: int

    @property
    def significativo(self) -> bool:
        """El límite inferior del intervalo del 95 % es mayor que cero."""
        return self.n > 1 and self.bajo > 0

    def pct(self, base: float) -> tuple[float, float, float]:
        """Media e intervalo en % sobre una base (p. ej. el coste medio del campeón)."""
        if not base:
            return (0.0, 0.0, 0.0)
        return (100 * self.media / base, 100 * self.bajo / base, 100 * self.alto / base)

    def dict(self) -> dict:
        return {"media": round(self.media, 4), "bajo": round(self.bajo, 4), "alto": round(self.alto, 4), "n": self.n}


def bootstrap_pareado(a, b, remuestreos: int = REMUESTREOS, semilla: int = SEMILLA_BOOTSTRAP) -> Intervalo:
    """Intervalo del 95 % de la media de (a − b) remuestreando los pares (por día o por ruta-día)."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    d = a - b
    n = len(d)
    if n == 0:
        return Intervalo(0.0, 0.0, 0.0, 0)
    if n == 1:
        return Intervalo(float(d[0]), float(d[0]), float(d[0]), 1)
    rng = np.random.default_rng(semilla)
    idx = rng.integers(0, n, size=(remuestreos, n))
    medias = d[idx].mean(axis=1)
    return Intervalo(float(d.mean()), float(np.percentile(medias, 2.5)), float(np.percentile(medias, 97.5)), n)


__all__ = ["Intervalo", "bootstrap_pareado"]
