"""Secretos locales (v4, sección 2.5).

Si `BARRICAS_SECRET_KEY` no existe o es la de ejemplo, al primer arranque se genera una con
`secrets.token_urlsafe(48)` y se guarda en `data/secretos.json` (en `.gitignore`), junto con
`secreto_clientes` (cookie del área de clientes) y `secreto_enlaces` (enlaces del conductor, TOTP).
Las variables de entorno, si existen, mandan.
"""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

EJEMPLO = {"", "cambia-esto-en-local", "cambia-esto", "changeme"}
CLAVES = {
    "secret_key": "BARRICAS_SECRET_KEY",
    "secreto_clientes": "BARRICAS_SECRETO_CLIENTES",
    "secreto_enlaces": "BARRICAS_SECRETO_ENLACES",
}


def ruta(data_dir: Path) -> Path:
    return data_dir / "secretos.json"


def cargar(data_dir: Path) -> dict[str, str]:
    f = ruta(data_dir)
    guardados: dict[str, str] = {}
    if f.exists():
        try:
            guardados = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            guardados = {}
    cambiado = False
    for clave in CLAVES:
        if not guardados.get(clave):
            guardados[clave] = secrets.token_urlsafe(48)
            cambiado = True
    if cambiado:
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(guardados, indent=2), encoding="utf-8")
        except OSError:
            pass
    out = {}
    for clave, var in CLAVES.items():
        env = os.environ.get(var, "")
        out[clave] = env if env and env not in EJEMPLO else guardados[clave]
    return out
