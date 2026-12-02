"""v4 · H4: replay de ruta tipo Strava (`/api/rutas/replay`, `/rutas/replay`)."""

from __future__ import annotations

import hashlib
import json
import threading

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from .. import auth, config
from ..db import get_session
from ..models import PlanV3, Usuario
from ..routing_v3 import planes, replay
from .routes_v3_rutas import ATRIBUCION_MADRID, ATRIBUCION_OSM, fecha_param
from .templating import json_para_script, render

router = APIRouter()

_cache: dict[tuple, dict] = {}
_lock = threading.Lock()
requiere_replay = auth.require_roles("gerencia", "almacen")


def _huella(plan: PlanV3) -> str:
    base = json.dumps([plan.kpis_json, plan.estado], sort_keys=True, default=str).encode()
    return hashlib.sha1(base).hexdigest()[:12]


def replay_de(session: Session, plan: PlanV3, comparar: bool = False) -> dict:
    """JSON del replay con caché en memoria por plan (se invalida si el plan cambia)."""
    clave = (str(config.settings.db_url), plan.id, _huella(plan))
    with _lock:
        datos = _cache.get(clave)
    if datos is None:
        datos = replay.construir(session, plan)
        with _lock:
            if len(_cache) > 64:
                _cache.clear()
            _cache[clave] = datos
    if comparar and "comparacion" not in datos:
        datos = {**datos, "comparacion": replay.comparacion_habitual(session, plan)}
        with _lock:
            _cache[clave] = datos
    return datos


@router.get("/api/rutas/replay")
def api_replay(plan: int = 0, fecha: str = "", ruta: str = "", comparar: int = 0, fuente: str = "", user: Usuario = Depends(requiere_replay),
               session: Session = Depends(get_session)):
    p = session.get(PlanV3, plan) if plan else (planes.plan_de(session, fecha_param(fecha), ruta or "NORTE") if fecha or ruta else None)
    if p is None:
        return JSONResponse({"error": "sin_plan", "mensaje": "No hay plan guardado para esa ruta y ese día."}, status_code=404)
    if fuente == "real":
        from ..routing_v3 import vivo

        datos = vivo.replay_real(session, p)
        if datos is None:
            return JSONResponse({"error": "sin_gps", "mensaje": "No hay traza GPS de esta ruta."}, status_code=404)
        return JSONResponse(datos)
    try:
        return JSONResponse(replay_de(session, p, bool(comparar)))
    except Exception as exc:  # noqa: BLE001 - el visor muestra el motivo en español
        return JSONResponse({"error": "calculo", "mensaje": f"No se ha podido calcular la ruta por calles: {exc}"}, status_code=500)


def contexto_replay(session: Session, fecha: str, ruta: str, plan_id: int = 0, puede_generar: bool = False, modo: str = "panel") -> dict:
    if plan_id:
        p = session.get(PlanV3, plan_id)
        if p is None:
            raise HTTPException(404)
        f, ruta = p.fecha, p.ruta_codigo
    else:
        f = fecha_param(fecha) if fecha else config.today()
        if not fecha and planes.plan_de(session, f, ruta) is None:
            f = fecha_param("")  # sin plan hoy: el siguiente día laborable
        p = planes.plan_de(session, f, ruta)
    return {
        "fecha": f, "ruta": ruta, "plan": p, "rutas": planes.rutas(session),
        "config_replay": json_para_script({
            "url": f"/api/rutas/replay?plan={p.id}" if p else None, "plan_id": p.id if p else None,
            "fecha": f.isoformat(), "ruta": ruta, "base": "/api/rutas/base.geojson", "modo": modo, "puede_generar": puede_generar,
            "atribucion": f"{ATRIBUCION_OSM} · {ATRIBUCION_MADRID}",
        }),
    }


@router.get("/rutas/replay")
def replay_pantalla_completa(request: Request, plan: int = 0, fecha: str = "", ruta: str = "NORTE", fuente: str = "", user: Usuario = Depends(requiere_replay),
                             session: Session = Depends(get_session)):
    ctx = contexto_replay(session, fecha, ruta, plan, puede_generar=user.rol == "almacen", modo="real" if fuente == "real" else "completo")
    if fuente == "real" and ctx["plan"] is not None:
        ctx["config_replay"] = ctx["config_replay"].replace(f"/api/rutas/replay?plan={ctx['plan'].id}", f"/api/rutas/replay?plan={ctx['plan'].id}&fuente=real")
    return render(request, "interno/replay_completo.html", modo="real" if fuente == "real" else "completo", **ctx)
