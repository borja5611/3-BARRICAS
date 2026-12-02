"""Versiones del motor (11.4): promover un aspirante o restaurar una versión que ya fue campeona (v4, 11.17). Siempre por una persona."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, config
from ..models import ClienteDia, Parametro, VersionMotor
from ..routing_v3 import planes


def calendario_bd(session: Session) -> dict[str, list[int]]:
    cal: dict[str, list[int]] = {}
    for cd in session.scalars(select(ClienteDia).order_by(ClienteDia.cliente_codigo, ClienteDia.dia_semana)):
        cal.setdefault(cd.cliente_codigo, []).append(cd.dia_semana)
    return cal


def calendario_de(v: VersionMotor) -> dict[str, list[int]] | None:
    comp = v.componentes_json or {}
    if isinstance(comp.get("calendario_snapshot"), dict):
        return comp["calendario_snapshot"]
    ruta = comp.get("calendario")
    if isinstance(ruta, str) and Path(ruta).exists():
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    return None


def aplicar_calendario(session: Session, cal: dict[str, list[int]], origen: str) -> int:
    """Escribe el calendario en `cliente_dia` (cada cliente conserva su ruta). Devuelve los clientes cambiados."""
    actual = calendario_bd(session)
    ruta = planes.ruta_de_clientes(session)
    version = (session.scalar(select(func.max(ClienteDia.version_calendario))) or 1) + 1
    cambiados = 0
    for cliente, dias in cal.items():
        if cliente not in ruta or sorted(dias) == sorted(actual.get(cliente, [])):
            continue
        cambiados += 1
        for cd in session.scalars(select(ClienteDia).where(ClienteDia.cliente_codigo == cliente)):
            session.delete(cd)
        session.flush()
        for d in sorted(set(dias)):
            session.add(ClienteDia(cliente_codigo=cliente, dia_semana=int(d), ruta_codigo=ruta[cliente], origen=origen, version_calendario=version))
    session.flush()
    return cambiados


def _activar(session: Session, v: VersionMotor, usuario: str, accion: str) -> dict:
    anterior = planes.motor_campeon(session)
    if anterior is not None and anterior.id != v.id:
        comp = dict(anterior.componentes_json or {})
        comp["calendario_snapshot"] = calendario_bd(session)  # para poder restaurarla tal cual
        anterior.componentes_json = comp
        anterior.estado = "retirado"
    cal = calendario_de(v)
    cambiados = aplicar_calendario(session, cal, "motor") if cal else 0
    seg = (v.componentes_json or {}).get("segundos_optimizacion")
    p = session.get(Parametro, "segundos_optimizacion")
    if seg and p is not None:
        p.valor = str(int(float(seg))) if float(seg) >= 1 else str(seg)
    v.estado = "campeon"
    v.promovida_por = usuario
    v.promovida_en = config.now()
    session.flush()
    planes._routers.clear()
    audit.log(session, usuario, accion, f"version_motor:{v.nombre}", anterior=anterior.nombre if anterior else None, clientes_cambiados=cambiados)
    return {"clientes_cambiados": cambiados, "anterior": anterior.nombre if anterior else None}


def promover(session: Session, version_id: int, usuario: str) -> dict:
    v = session.get(VersionMotor, version_id)
    if v is None:
        raise HTTPException(404)
    if v.estado != "aspirante":
        raise HTTPException(409, "Solo se puede promover un aspirante.")
    return _activar(session, v, usuario, "promover_version_motor")


def restaurar(session: Session, version_id: int, usuario: str) -> dict:
    v = session.get(VersionMotor, version_id)
    if v is None:
        raise HTTPException(404)
    if v.estado == "campeon":
        raise HTTPException(409, "Esa versión ya es la campeona.")
    if v.promovida_en is None:
        # v4 (11.17): restaurar un aspirante nunca promovido equivaldría a promoverlo sin revisar
        raise HTTPException(409, "Solo se pueden restaurar versiones que ya fueron campeonas. Esta nunca se promovió.")
    return _activar(session, v, usuario, "restaurar_version_motor")
