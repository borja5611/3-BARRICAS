"""Lanzador de tareas de 3-BARRICAS (solo biblioteca estándar; Windows, macOS y Linux).

Uso: python tasks.py <install|seed|demo-data|run|test|demo>
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable


def _run(*args: str) -> None:
    print(">", " ".join(args), flush=True)
    subprocess.run([PY, *args], check=True, cwd=ROOT)


def install() -> None:
    _run("-m", "pip", "install", "-e", ".[dev]")


def seed() -> None:
    _run("-m", "tresbarricas.seed", "--reset")


def demo_data() -> None:
    _run("-m", "tresbarricas.history")
    _run("-m", "tresbarricas.delivery.documents.synthetic", "--out", "data/albaranes_demo")


def run() -> None:
    _run("-m", "uvicorn", "tresbarricas.web.app:app", "--reload", "--port", "8000")


def test() -> None:
    _run("-m", "pytest", "-q")


def demo() -> None:
    install()
    seed()
    demo_data()
    run()


COMMANDS = {
    "install": install,
    "seed": seed,
    "demo-data": demo_data,
    "run": run,
    "test": test,
    "demo": demo,
}


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in COMMANDS:
        print("Uso: python tasks.py <" + "|".join(COMMANDS) + ">")
        return 2
    try:
        COMMANDS[argv[1]]()
    except subprocess.CalledProcessError as exc:
        return exc.returncode or 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
