"""Caché persistente de días resueltos (v4, 11.4) en `data/motor/cache/dias.sqlite3` (solo `sqlite3` estándar).

Clave = hash de (ruta, día de la semana, lista ordenada de clientes y cajas, firma de la matriz base —que
cambia con el perfil de tráfico y la corrección—, segundos y parada sin mejora). Solo lee y escribe el
proceso principal; los procesos auxiliares solo resuelven.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from pathlib import Path

from .. import config

_lock = threading.Lock()


def ruta() -> Path:
    return config.settings.motor_dir / "cache" / "dias.sqlite3"


def clave(ruta_codigo: str, dia: int, paradas: tuple, firma_base: str, segundos: float, sin_mejora: int, semilla: int) -> str:
    texto = json.dumps([ruta_codigo, int(dia), sorted([list(p) for p in paradas]), firma_base, float(segundos), int(sin_mejora), int(semilla)],
                       separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(texto.encode()).hexdigest()


class CacheDias:
    def __init__(self, path: Path | None = None):
        self.path = path or ruta()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.aciertos = 0
        with _lock, sqlite3.connect(self.path) as con:
            con.execute("CREATE TABLE IF NOT EXISTS dia (clave TEXT PRIMARY KEY, resultado TEXT NOT NULL)")

    def obtener(self, claves: list[str]) -> dict[str, dict]:
        out: dict[str, dict] = {}
        if not claves:
            return out
        with _lock, sqlite3.connect(self.path) as con:
            for k in range(0, len(claves), 500):
                trozo = claves[k:k + 500]
                filas = con.execute(f"SELECT clave, resultado FROM dia WHERE clave IN ({','.join('?' * len(trozo))})", trozo).fetchall()
                for c, r in filas:
                    out[c] = json.loads(r)
        self.aciertos += len(out)
        return out

    def guardar(self, datos: dict[str, dict]) -> None:
        if not datos:
            return
        with _lock, sqlite3.connect(self.path) as con:
            con.executemany("INSERT OR REPLACE INTO dia (clave, resultado) VALUES (?, ?)", [(k, json.dumps(v)) for k, v in datos.items()])

    def tamano(self) -> int:
        with _lock, sqlite3.connect(self.path) as con:
            return int(con.execute("SELECT COUNT(*) FROM dia").fetchone()[0])
