"""Lanzador de tareas de 3-BARRICAS (solo biblioteca estándar; Windows, macOS y Linux).

Uso: python tasks.py <comando> [opciones]

v2: install | seed | demo-data | run | test | demo   (seed, demo-data y demo trabajan sobre la base v2)
v3: datos-mapa | datos-trafico [--meses N] | datos-zbe | datos-voz | datos-leaflet
    mundo-v3 | demo-v3 | organizar | entrenar --horas N [--reanudar] [--nucleos N] | captar
v4: copia-seguridad | copias | acceso [--regenerar] | servir | tunel | visor-exportar | retencion
    regenerar-tramos-sinteticos | entrenar --horas N [--hasta-estancar] [--noche] | demo-v4

Los comandos que recrean bases, descargan datos o consumen muchos recursos se niegan a ejecutar si hay un
entrenamiento en marcha (salida con código 2). `--forzar` lo salta tras escribir SI.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable


def _modulo(nombre: str):
    """Carga un módulo de solo biblioteca estándar del paquete sin importar el paquete (antes de `install`)."""
    ruta = ROOT / "src" / "tresbarricas" / f"{nombre}.py"
    spec = importlib.util.spec_from_file_location(f"_tb_{nombre}", ruta)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _run(*args: str, env: dict[str, str] | None = None) -> None:
    print(">", " ".join(args), flush=True)
    full_env = {**os.environ, **(env or {})}
    full_env.setdefault("PYTHONIOENCODING", "utf-8")
    subprocess.run([PY, *args], check=True, cwd=ROOT, env=full_env)


def _v2() -> dict[str, str]:
    """Los comandos de la v2 usan su base salvo que se indique otro mundo de forma explícita."""
    return {} if "BARRICAS_MUNDO" in os.environ else {"BARRICAS_MUNDO": "v2"}


def install(_: list[str]) -> None:
    _run("-m", "pip", "install", "-e", ".[dev]")


def seed(_: list[str]) -> None:
    _run("-m", "tresbarricas.seed", "--reset", env=_v2())


def demo_data(_: list[str]) -> None:
    _run("-m", "tresbarricas.history", env=_v2())
    _run("-m", "tresbarricas.delivery.documents.synthetic", "--out", "data/albaranes_demo", env=_v2())


def run(_: list[str]) -> None:
    _run("-m", "uvicorn", "tresbarricas.web.app:app", "--reload", "--port", "8000")


def test(args: list[str]) -> None:
    _run("-m", "pytest", "-q", *args)


def demo(_: list[str]) -> None:
    install([])
    seed([])
    demo_data([])
    _run("-m", "uvicorn", "tresbarricas.web.app:app", "--reload", "--port", "8000", env=_v2())


def _cli(nombre: str):
    def comando(args: list[str]) -> None:
        _run("-m", "tresbarricas.cli_v3", nombre, *args)

    return comando


def copia_seguridad(args: list[str]) -> None:
    _run("-m", "tresbarricas.copias", *(args or ["manual"]))


def copias(_: list[str]) -> None:
    _run("-m", "tresbarricas.copias", "listar")


def entrenar(args: list[str]) -> None:
    info = _modulo("bloqueo").entrenamiento_activo()
    if info is not None:
        print(f"Ya hay un entrenamiento en marcha (PID {info.pid}). No se lanza otro.", flush=True)
        raise SystemExit(2)
    _run("-m", "tresbarricas.cli_v3", "entrenar", *args)


def _cli4(nombre: str):
    def comando(args: list[str]) -> None:
        _run("-m", "tresbarricas.cli_v4", nombre, *args)

    return comando


def demo_v3(args: list[str]) -> None:
    _run("-m", "tresbarricas.cli_v3", "demo-v3", *args)
    run([])


COMMANDS = {
    "install": install,
    "seed": seed,
    "demo-data": demo_data,
    "run": run,
    "test": test,
    "demo": demo,
    "datos-mapa": _cli("datos-mapa"),
    "datos-trafico": _cli("datos-trafico"),
    "datos-zbe": _cli("datos-zbe"),
    "datos-voz": _cli("datos-voz"),
    "datos-leaflet": _cli("datos-leaflet"),
    "mundo-v3": _cli("mundo-v3"),
    "demo-v3": demo_v3,
    "organizar": _cli("organizar"),
    "entrenar": entrenar,
    "captar": _cli("captar"),
    "copia-seguridad": copia_seguridad,
    "copias": copias,
    "acceso": _cli4("acceso"),
    "servir": _cli4("servir"),
    "tunel": _cli4("tunel"),
    "visor-exportar": _cli4("visor-exportar"),
    "retencion": _cli4("retencion"),
    "regenerar-tramos-sinteticos": _cli4("regenerar-tramos-sinteticos"),
    "demo-v4": _cli4("demo-v4"),
}


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] not in COMMANDS:
        print("Uso: python tasks.py <" + "|".join(COMMANDS) + "> [opciones]")
        return 2
    puede, resto = _modulo("bloqueo").comprobar_comando(argv[1], argv[2:])
    if not puede:
        return 2
    try:
        COMMANDS[argv[1]](resto)
    except subprocess.CalledProcessError as exc:
        return exc.returncode or 1
    except KeyboardInterrupt:
        return 130
    except SystemExit as exc:
        return int(exc.code or 0)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
