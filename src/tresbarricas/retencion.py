"""Retención legal (v4, 8.7): la única eliminación de datos permitida, y solo cuando la persona lanza el comando.

- Fotos de entrega (`data/uploads/entregas/`): se conservan 2 años (documento de entrega).
- Posiciones GPS (`posicion_gps`): 30 días; después solo quedan los tiempos de tramo, sin identificar a nadie.
`python tasks.py retencion` lista lo vencido y, tras escribir SI, lo elimina y lo anota en el registro de actividad.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import inspect, text

from . import audit, config, db

DIAS_FOTOS = 730
DIAS_GPS = 30


def fotos_vencidas(ahora: datetime | None = None) -> list[Path]:
    ahora = ahora or datetime.now()
    carpeta = config.settings.uploads_dir / "entregas"
    if not carpeta.exists():
        return []
    limite = (ahora - timedelta(days=DIAS_FOTOS)).timestamp()
    return sorted(f for f in carpeta.iterdir() if f.is_file() and f.stat().st_mtime < limite)


def posiciones_vencidas(session, hoy=None) -> int:
    if "posicion_gps" not in inspect(session.get_bind()).get_table_names():
        return 0
    limite = datetime.combine((hoy or config.today()) - timedelta(days=DIAS_GPS), datetime.min.time())
    return int(session.execute(text("SELECT COUNT(*) FROM posicion_gps WHERE ts < :l"), {"l": limite.isoformat(sep=" ")}).scalar() or 0)


def ejecutar(confirmar=input, hoy=None, ahora: datetime | None = None, configurar: bool = True) -> dict:
    if configurar:
        db.configure(config.settings.db_url)
    with db.session_scope() as s:
        fotos = fotos_vencidas(ahora)
        n_gps = posiciones_vencidas(s, hoy)
        print(f"Fotos de entrega con más de 2 años: {len(fotos)}")
        for f in fotos[:20]:
            print("  ", f.name)
        print(f"Posiciones GPS con más de {DIAS_GPS} días: {n_gps}")
        if not fotos and not n_gps:
            print("No hay nada vencido.")
            return {"fotos": 0, "gps": 0}
        if confirmar("Escribe SI para eliminarlo (no se puede deshacer): ").strip() != "SI":
            print("Cancelado: no se ha eliminado nada.")
            return {"fotos": 0, "gps": 0, "cancelado": True}
        audit.log(s, "sistema", "retencion", "datos_vencidos", fotos=len(fotos), posiciones_gps=n_gps)
        if n_gps:
            limite = datetime.combine((hoy or config.today()) - timedelta(days=DIAS_GPS), datetime.min.time())
            s.execute(text("DELETE FROM posicion_gps WHERE ts < :l"), {"l": limite.isoformat(sep=" ")})
        s.flush()
        for f in fotos:
            f.unlink()
        print(f"Eliminadas {len(fotos)} fotos y {n_gps} posiciones. Anotado en el registro de actividad.")
        return {"fotos": len(fotos), "gps": n_gps}
