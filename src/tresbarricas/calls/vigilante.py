"""Carpeta vigilada de llamadas (12.1): `data/llamadas/entrada/`, comprobación cada 10 s.

Sirve para grabaciones exportadas de una centralita VoIP o sincronizadas desde el móvil. Cada fichero se
procesa y se mueve a `data/llamadas/procesadas/AAAA-MM-DD/`. Se desactiva con `BARRICAS_VIGILAR_LLAMADAS=0`.
"""

from __future__ import annotations

import logging
import os
import shutil
import threading
from pathlib import Path

from .. import config, db

log = logging.getLogger("tresbarricas.llamadas")
INTERVALO_S = 10
_hilo: threading.Thread | None = None
_parar = threading.Event()


def dir_entrada() -> Path:
    return config.settings.llamadas_dir / "entrada"


def dir_procesadas() -> Path:
    return config.settings.llamadas_dir / "procesadas"


def revisar_una_vez() -> int:
    from . import pipeline

    entrada = dir_entrada()
    entrada.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in sorted(entrada.iterdir()):
        if not f.is_file() or f.suffix.lower() not in pipeline.EXTENSIONES:
            continue
        try:
            with db.session_scope() as s:
                ll, nueva = pipeline.registrar(s, f.read_bytes(), f.name, "carpeta")
                if nueva or ll.estado == "nueva":
                    pipeline.procesar(s, ll)
            destino = dir_procesadas() / config.today().isoformat()
            destino.mkdir(parents=True, exist_ok=True)
            shutil.move(str(f), str(destino / f.name))
            n += 1
        except Exception:  # noqa: BLE001 - un fichero dañado no para la vigilancia
            log.exception("No se ha podido procesar la llamada %s", f.name)
    return n


def _bucle() -> None:
    while not _parar.wait(INTERVALO_S):
        try:
            revisar_una_vez()
        except Exception:  # noqa: BLE001
            log.exception("Error en la carpeta vigilada de llamadas")


def arrancar() -> bool:
    global _hilo
    if os.environ.get("BARRICAS_VIGILAR_LLAMADAS", "1") == "0" or (_hilo is not None and _hilo.is_alive()):
        return False
    _parar.clear()
    _hilo = threading.Thread(target=_bucle, name="vigilante-llamadas", daemon=True)
    _hilo.start()
    return True


def parar() -> None:
    _parar.set()
