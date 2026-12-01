"""Copias de seguridad automáticas (v4, sección 2.3).

- `copia_base(motivo)` copia la base SQLite con la API de backup de `sqlite3` (consistente aunque haya
  lectores) a `data/copias/<AAAAMMDD-HHMMSS>_<motivo>_<nombre>.sqlite3` y, si el motivo afecta al motor,
  copia también `data/motor/checkpoints/` y `data/motor/entrenamiento.jsonl` a `data/copias/<sello>_motor/`.
- `retirar_base(motivo)`: antes de recrear una base, la vieja se **renombra** a la carpeta de copias
  (nunca `unlink`). Si no se puede renombrar (la tiene abierta el servidor en Windows), se copia con la API
  de backup y se vacían sus tablas para recrearlas.
- Las copias nunca se borran solas.

Solo biblioteca estándar (lo usa también `tasks.py`).
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

MOTIVOS_MOTOR = {"motor", "entrenar", "regenerar-tramos-sinteticos", "demo-v3", "mundo-v3", "demo-v4", "datos-trafico", "manual"}


def dir_datos() -> Path:
    d = os.environ.get("BARRICAS_DATA_DIR")
    return Path(d).resolve() if d else Path(__file__).resolve().parent.parent.parent / "data"


def dir_copias() -> Path:
    return dir_datos() / "copias"


def ruta_base_actual() -> Path | None:
    """Fichero de la base que usaría la app (respeta BARRICAS_DB_URL y BARRICAS_MUNDO)."""
    url = os.environ.get("BARRICAS_DB_URL")
    if url:
        if not url.startswith("sqlite:///"):
            return None
        return Path(url.removeprefix("sqlite:///"))
    mundo = (os.environ.get("BARRICAS_MUNDO", "v3") or "v3").lower()
    return dir_datos() / ("tresbarricas_v3.sqlite3" if mundo == "v3" else "tresbarricas.sqlite3")


def ruta_de_url(url: str) -> Path | None:
    return Path(url.removeprefix("sqlite:///")) if url.startswith("sqlite:///") else None


def _sello() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _limpiar(texto: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", texto).strip("-") or "copia"


def _destino_libre(p: Path) -> Path:
    if not p.exists():
        return p
    k = 2
    while True:
        q = p.with_name(f"{p.stem}-{k}{p.suffix}")
        if not q.exists():
            return q
        k += 1


def copia_base(motivo: str, base: Path | None = None, motor: bool | None = None) -> Path | None:
    """Copia consistente de la base. Devuelve la ruta de la copia (None si no hay base)."""
    base = base or ruta_base_actual()
    sello = _sello()
    dir_copias().mkdir(parents=True, exist_ok=True)
    destino = None
    if base is not None and base.exists():
        destino = _destino_libre(dir_copias() / f"{sello}_{_limpiar(motivo)}_{base.stem}.sqlite3")
        src = sqlite3.connect(f"file:{base.as_posix()}?mode=ro", uri=True)
        dst = sqlite3.connect(str(destino))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    if motor if motor is not None else motivo in MOTIVOS_MOTOR:
        copia_motor(sello, motivo)
    return destino


def copia_motor(sello: str | None = None, motivo: str = "motor") -> Path | None:
    m = dir_datos() / "motor"
    cps, reg = m / "checkpoints", m / "entrenamiento.jsonl"
    if not cps.exists() and not reg.exists():
        return None
    destino = _destino_libre(dir_copias() / f"{sello or _sello()}_{_limpiar(motivo)}_motor")
    destino.mkdir(parents=True, exist_ok=True)
    if cps.exists():
        shutil.copytree(cps, destino / "checkpoints", dirs_exist_ok=True)
    if reg.exists():
        shutil.copy2(reg, destino / "entrenamiento.jsonl")
    return destino


def retirar_base(motivo: str, base: Path | None = None) -> tuple[Path | None, bool]:
    """Aparta la base antes de recrearla: (ruta de la copia, renombrada).

    `renombrada=False` significa que se copió con backup porque el fichero estaba en uso: quien llama debe
    vaciar las tablas (drop_all) para recrearlas, pero los datos ya están a salvo en la copia.
    """
    base = base or ruta_base_actual()
    if base is None or not base.exists():
        return None, False
    sello = _sello()
    dir_copias().mkdir(parents=True, exist_ok=True)
    destino = _destino_libre(dir_copias() / f"{sello}_{_limpiar(motivo)}_{base.stem}.sqlite3")
    if motivo in MOTIVOS_MOTOR:
        copia_motor(sello, motivo)
    try:
        os.replace(base, destino)
        for extra in ("-wal", "-shm", "-journal"):
            q = base.with_name(base.name + extra)
            if q.exists():
                os.replace(q, destino.with_name(destino.name + extra))
        return destino, True
    except OSError:
        return copia_base(motivo, base, motor=False), False


@dataclass
class Copia:
    ruta: Path
    tamano: int
    fecha: datetime
    tipo: str  # base | motor


def listar() -> list[Copia]:
    d = dir_copias()
    if not d.exists():
        return []
    out = []
    for p in d.iterdir():
        if p.is_file() and p.suffix == ".sqlite3":
            out.append(Copia(p, p.stat().st_size, datetime.fromtimestamp(p.stat().st_mtime), "base"))
        elif p.is_dir():
            tam = sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
            out.append(Copia(p, tam, datetime.fromtimestamp(p.stat().st_mtime), "motor"))
    return sorted(out, key=lambda c: c.ruta.name, reverse=True)


def tamano_legible(n: int) -> str:
    for unidad in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidad == "GB":
            return f"{n:.0f} {unidad}" if unidad == "B" else f"{n:.1f} {unidad}".replace(".", ",")
        n /= 1024
    return str(n)


def main(argv: list[str]) -> int:
    if argv and argv[0] == "listar":
        copias = listar()
        if not copias:
            print(f"No hay copias en {dir_copias()}")
            return 0
        print(f"Copias en {dir_copias()} (nunca se borran solas):")
        for c in copias:
            print(f"  {c.fecha:%d/%m/%Y %H:%M}  {tamano_legible(c.tamano):>10}  {c.tipo:5}  {c.ruta.name}")
        return 0
    motivo = argv[0] if argv else "manual"
    destino = copia_base(motivo, motor=True)
    if destino is None:
        print("No hay base que copiar en", ruta_base_actual())
    else:
        print("Copia hecha:", destino)
    return 0


if __name__ == "__main__":
    import sys

    raise SystemExit(main(sys.argv[1:]))
