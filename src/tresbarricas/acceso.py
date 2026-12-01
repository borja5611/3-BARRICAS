"""Ruta secreta del panel y datos de acceso (v4, secciones 4.2 y 7.3).

- `BARRICAS_RUTA_ADMIN` manda. Si no existe, al primer arranque se genera `acceso-` + `secrets.token_hex(5)`
  y se guarda en `data/acceso.json` (en `.gitignore`).
- `regenerar()` crea una ruta nueva: la vieja deja de funcionar al momento.
- `data/acceso.json` guarda también la URL del visor publicado (`url_visor`) si se configura desde
  «Ajustes › Acceso y enlaces»; `BARRICAS_URL_VISOR` manda sobre ella.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
from pathlib import Path

from . import config

_lock = threading.Lock()
VALIDA = re.compile(r"^[A-Za-z0-9_-]{6,64}$")


def ruta_fichero() -> Path:
    return config.settings.data_dir / "acceso.json"


def _leer() -> dict:
    f = ruta_fichero()
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    return {}


def _escribir(datos: dict) -> None:
    f = ruta_fichero()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")


def _generar() -> str:
    return "acceso-" + secrets.token_hex(5)


def ruta_secreta() -> str:
    """Segmento de la ruta del panel, sin barras (p. ej. «acceso-3f9a1c2b7d»)."""
    env = (os.environ.get("BARRICAS_RUTA_ADMIN") or "").strip().strip("/")
    if env and VALIDA.match(env):
        return env
    with _lock:
        datos = _leer()
        ruta = datos.get("ruta", "")
        if not ruta or not VALIDA.match(ruta):
            datos["ruta"] = ruta = _generar()
            _escribir(datos)
        return ruta


def url_panel() -> str:
    return "/" + ruta_secreta()


def desde_entorno() -> bool:
    return bool((os.environ.get("BARRICAS_RUTA_ADMIN") or "").strip())


def regenerar() -> str:
    """Nueva ruta secreta. Con `BARRICAS_RUTA_ADMIN` definida no se puede (manda el entorno)."""
    if desde_entorno():
        raise RuntimeError("La ruta está fijada con BARRICAS_RUTA_ADMIN; cámbiala en el entorno.")
    with _lock:
        datos = _leer()
        anterior = datos.get("ruta")
        nueva = _generar()
        while nueva == anterior:
            nueva = _generar()
        datos["ruta"] = nueva
        _escribir(datos)
        return nueva


def url_visor() -> str:
    env = (os.environ.get("BARRICAS_URL_VISOR") or "").strip().rstrip("/")
    if env:
        return env
    return str(_leer().get("url_visor", "") or "").rstrip("/")


def guardar_url_visor(url: str) -> None:
    with _lock:
        datos = _leer()
        datos["url_visor"] = (url or "").strip().rstrip("/")
        _escribir(datos)
