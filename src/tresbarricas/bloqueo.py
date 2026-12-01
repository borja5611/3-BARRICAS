"""Bloqueo entre comandos (v4, sección 2.2): detecta un entrenamiento vivo.

Solo biblioteca estándar: `tasks.py` lo carga por ruta de fichero antes de que el paquete esté instalado.
Método (2.1): se lee `data/motor/entrenando.json`; si su PID está vivo y su línea de comandos contiene
`entrenar`, hay entrenamiento activo. En Windows se usa `OpenProcess` + `GetExitCodeProcess` (== 259,
STILL_ACTIVE); en POSIX, `os.kill(pid, 0)`. `psutil` no está en la lista blanca.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

STILL_ACTIVE = 259
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

# Comandos que se niegan a ejecutar con un entrenamiento vivo (2.2).
COMANDOS_BLOQUEADOS = {
    "seed", "mundo-v3", "demo-v3", "demo-v4", "datos-mapa", "datos-trafico", "datos-zbe",
    "captar", "install", "test", "regenerar-tramos-sinteticos", "demo",
}

MENSAJE = (
    "Hay un entrenamiento en marcha (PID {pid}, ciclo {ciclo}, etapa {etapa}). "
    "Este comando recrea bases, descarga datos o consume muchos recursos y no puede coincidir con él.\n"
    "Para el entrenamiento con Ctrl+C en su ventana y vuelve a lanzar el comando, "
    "o añade --forzar y escribe SI si sabes lo que haces."
)


@dataclass
class InfoProceso:
    pid: int
    linea_comandos: str
    ciclo: int | None = None
    etapa: str | None = None
    latido: float | None = None
    sesion: str | None = None


def dir_datos() -> Path:
    d = os.environ.get("BARRICAS_DATA_DIR")
    if d:
        return Path(d).resolve()
    return Path(__file__).resolve().parent.parent.parent / "data"


def ruta_estado() -> Path:
    return dir_datos() / "motor" / "entrenando.json"


def pid_vivo(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            k32 = ctypes.windll.kernel32
            k32.OpenProcess.restype = wintypes.HANDLE
            h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if not h:
                return False
            try:
                code = wintypes.DWORD()
                if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                    return False
                return code.value == STILL_ACTIVE
            finally:
                k32.CloseHandle(h)
        except Exception:  # noqa: BLE001 - sin ctypes no se puede saber
            return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def linea_comandos(pid: int) -> str:
    """Línea de comandos del proceso ('' si no se puede leer)."""
    if sys.platform == "win32":
        try:
            r = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 f"(Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"],
                capture_output=True, text=True, timeout=15,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return (r.stdout or "").strip()
        except Exception:  # noqa: BLE001
            return ""
    try:
        return Path(f"/proc/{int(pid)}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except OSError:
        try:
            r = subprocess.run(["ps", "-o", "command=", "-p", str(int(pid))], capture_output=True, text=True, timeout=5)
            return (r.stdout or "").strip()
        except Exception:  # noqa: BLE001
            return ""


def es_entrenamiento(pid: int) -> tuple[bool, str]:
    if not pid_vivo(pid):
        return False, ""
    cmd = linea_comandos(pid)
    if not cmd:
        # No se ha podido leer: ante la duda, se trata como entrenamiento (más vale parar que borrar).
        return True, ""
    return ("entrenar" in cmd or "trainer" in cmd), cmd


def entrenamiento_activo(excluir_pid: int | None = None) -> InfoProceso | None:
    f = ruta_estado()
    if not f.exists():
        return None
    try:
        info = json.loads(f.read_text(encoding="utf-8"))
        pid = int(info.get("pid", 0))
    except (OSError, ValueError, TypeError):
        return None
    if excluir_pid is not None and pid == excluir_pid:
        return None
    vivo, cmd = es_entrenamiento(pid)
    if not vivo:
        return None
    return InfoProceso(pid=pid, linea_comandos=cmd, ciclo=info.get("ciclo"), etapa=info.get("etapa"),
                       latido=info.get("latido"), sesion=info.get("sesion"))


def mensaje(info: InfoProceso) -> str:
    return MENSAJE.format(pid=info.pid, ciclo=info.ciclo if info.ciclo is not None else "?", etapa=info.etapa or "?")


def comprobar_comando(comando: str, args: list[str], entrada=input) -> tuple[bool, list[str]]:
    """(se puede ejecutar, argumentos restantes). Imprime el motivo si no se puede.

    `--forzar` solo se consume aquí cuando hay entrenamiento activo; pide escribir SI por teclado.
    """
    if comando not in COMANDOS_BLOQUEADOS:
        return True, args
    info = entrenamiento_activo()
    if info is None:
        return True, args
    print(mensaje(info), flush=True)
    if "--forzar" in args:
        try:
            resp = entrada("Escribe SI para continuar igualmente: ")
        except EOFError:
            resp = ""
        if resp.strip() == "SI":
            return True, [a for a in args if a != "--forzar"] if comando != "datos-mapa" else args
        print("Cancelado.", flush=True)
    return False, args


__all__ = ["InfoProceso", "entrenamiento_activo", "pid_vivo", "linea_comandos", "comprobar_comando", "COMANDOS_BLOQUEADOS"]
