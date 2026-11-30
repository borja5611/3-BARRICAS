"""Lanzador de tareas de 3-BARRICAS (solo biblioteca estándar; Windows, macOS y Linux).

Uso: python tasks.py <comando> [opciones]

v2: install | seed | demo-data | run | test | demo   (seed, demo-data y demo trabajan sobre la base v2)
v3: datos-mapa | datos-trafico [--meses N] | datos-zbe | datos-voz | datos-leaflet
    mundo-v3 | demo-v3 | organizar | entrenar --horas N [--reanudar] [--nucleos N] | captar
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable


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
    "entrenar": _cli("entrenar"),
    "captar": _cli("captar"),
}


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] not in COMMANDS:
        print("Uso: python tasks.py <" + "|".join(COMMANDS) + "> [opciones]")
        return 2
    try:
        COMMANDS[argv[1]](argv[2:])
    except subprocess.CalledProcessError as exc:
        return exc.returncode or 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
