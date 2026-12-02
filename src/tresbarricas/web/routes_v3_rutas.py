"""v3 · Visualización de rutas (9): /rutas/mapa, /rutas/pantalla y los GeoJSON que usan.

«Recalcular con salida a las…» es una simulación que no se guarda; el plan se guarda y se aprueba en
/rutas/manana (almacén). Las atribuciones de OpenStreetMap y del Ayuntamiento de Madrid son siempre visibles.
"""

from __future__ import annotations

import io
import json
import math
import threading
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth, config, utils
from ..db import get_session
from ..geo import grafo as grafo_mod
from ..geo import zbe
from ..geo.build_graph import SOL, anillo_de, haversine_m
from ..models import PlanV3, RutaPlantilla, Usuario
from ..routing_v3 import planes
from ..traffic import perfil as perfiles
from .templating import json_para_script, render

router = APIRouter()

ATRIBUCION_OSM = "© colaboradores de OpenStreetMap"
ATRIBUCION_MADRID = "Datos de tráfico: Ayuntamiento de Madrid, portal de datos abiertos"


def fecha_param(valor: str) -> date:
    try:
        return date.fromisoformat(valor) if valor else utils.siguiente_laborable(config.today())
    except ValueError:
        raise HTTPException(422, "Fecha no válida.") from None


def _hhmm_param(valor: str) -> str | None:
    if not valor:
        return None
    try:
        h, m = valor.split(":")
        if 0 <= int(h) < 24 and 0 <= int(m) < 60:
            return f"{int(h):02d}:{int(m):02d}"
    except ValueError:
        pass
    raise HTTPException(422, "Hora no válida.")


def grafo_disponible() -> tuple[bool, dict]:
    d = grafo_mod.directorio()
    if not grafo_mod.existe(d):
        return False, {}
    try:
        return True, json.loads((d / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True, {}


def plan_para_vista(session: Session, fecha: date, ruta: str, salida: str | None = None, segundos: float = 4.0):
    """(plan guardado o None, PlanV3Out, simulado: bool, error)."""
    guardado = planes.plan_de(session, fecha, ruta)
    if guardado is not None and salida is None:
        return guardado, planes.leer_out(guardado), False, None
    ok, _ = grafo_disponible()
    if not ok:
        return guardado, None, False, "No hay mapa construido. Ejecuta «python tasks.py datos-mapa» o «python tasks.py demo-v3»."
    if not planes.pedidos_ruta(session, fecha, ruta):
        return guardado, None, False, None
    out = planes.calcular_out(session, fecha, ruta, salida, segundos=segundos)
    return guardado, out, True, None


def _rutas(session: Session) -> list[RutaPlantilla]:
    return planes.rutas(session)


# ---------------------------------------------------------------------------
# Páginas
# ---------------------------------------------------------------------------


@router.get("/rutas/mapa")
def mapa(
    request: Request,
    fecha: str = "",
    ruta: str = "NORTE",
    salida: str = "",
    user: Usuario = Depends(auth.require_route("/rutas/mapa")),
    session: Session = Depends(get_session),
):
    f = fecha_param(fecha)
    s = _hhmm_param(salida)
    guardado, out, simulado, error = plan_para_vista(session, f, ruta, s)
    ok, meta = grafo_disponible()
    datos = {
        "plan": out.model_dump() if out else None,
        "plan_id": guardado.id if guardado else None,
        "zbe": zbe.geojson(),
        "fecha": f.isoformat(),
        "ruta": ruta,
        "dia_semana": f.weekday(),
        "sintetico": bool(meta.get("sintetico")),
        "atribucion_mapa": meta.get("atribucion") or ATRIBUCION_OSM,
    }
    from .routes_v4_replay import contexto_replay

    rctx = contexto_replay(session, f.isoformat(), ruta, puede_generar=user.rol == "almacen")
    return render(
        request,
        "interno/rutas_mapa.html",
        config_replay=rctx["config_replay"],
        puede_generar=user.rol == "almacen",
        pestana=request.query_params.get("pestana", "simulacion"),
        datos_json=json_para_script(datos),
        out=out,
        guardado=guardado,
        simulado=simulado,
        error=error,
        fecha=f,
        ruta=ruta,
        rutas=_rutas(session),
        salida=s or (out.salida if out else ""),
        meta=meta,
        atribucion_osm=ATRIBUCION_OSM,
        atribucion_madrid=ATRIBUCION_MADRID,
    )


@router.get("/rutas/pantalla")
def pantalla(
    request: Request,
    fecha: str = "",
    ruta: str = "NORTE",
    user: Usuario = Depends(auth.require_route("/rutas/pantalla")),
    session: Session = Depends(get_session),
):
    f = fecha_param(fecha)
    if request.query_params.get("replay") == "1":
        # Televisión de la nave: replay en bucle, controles ocultos tras 3 s sin actividad (6.2)
        from .routes_v4_replay import contexto_replay

        ctx = contexto_replay(session, fecha, ruta, modo="pantalla")
        return render(request, "interno/replay_completo.html", modo="pantalla", **ctx)
    guardado, out, simulado, error = plan_para_vista(session, f, ruta)
    ok, meta = grafo_disponible()
    nombres = {p.cliente: p.nombre for p in (out.paradas if out else [])}
    datos = {"plan": out.model_dump() if out else None, "zbe": zbe.geojson(), "sintetico": bool(meta.get("sintetico")), "pantalla": True}
    return render(
        request,
        "interno/rutas_pantalla.html",
        datos_json=json_para_script(datos),
        out=out,
        guardado=guardado,
        simulado=simulado,
        error=error,
        fecha=f,
        ruta=ruta,
        rutas=_rutas(session),
        nombres=nombres,
        url_conductor=f"{_base_url()}/conductor",
        qr=_eleccion_qr(session, guardado, request),
        atribucion_osm=ATRIBUCION_OSM,
        atribucion_madrid=ATRIBUCION_MADRID,
    )


def _eleccion_qr(session: Session, plan, request: Request):
    if plan is None:
        return None
    from .routes_v4_conductor import eleccion

    try:
        return eleccion(session, plan, request)
    except Exception:  # noqa: BLE001 - la pantalla nunca se rompe por el QR
        return None


def _base_url() -> str:
    import os

    return os.environ.get("BARRICAS_BASE_URL", "http://localhost:8000").rstrip("/")


def qr_png(texto: str) -> bytes:
    import qrcode

    img = qrcode.make(texto, box_size=8, border=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@router.get("/rutas/qr.png")
def qr(plan: int = 0, user: Usuario = Depends(auth.require_roles("gerencia", "almacen"))):
    """v4: el QR a /conductor con localhost no sirve en un móvil. Se redirige al QR elegido del plan (7.1)."""
    from fastapi.responses import RedirectResponse

    if not plan:
        raise HTTPException(404, "Indica el plan: el QR del conductor se genera por plan.")
    return RedirectResponse(f"/rutas/qr/{plan}/0.png", status_code=307)


# ---------------------------------------------------------------------------
# GeoJSON
# ---------------------------------------------------------------------------


def plan_geojson(out) -> dict:
    feats = []
    for k, t in enumerate(out.tramos):
        feats.append({
            "type": "Feature",
            "properties": {"tipo": "tramo", "tramo": k, "desde": t.desde, "hasta": t.hasta, "salida": t.salida, "llegada": t.llegada, "minutos": t.minutos, "km": t.km, "factores": t.factores},
            "geometry": {"type": "LineString", "coordinates": t.coords if len(t.coords) >= 2 else [[out.algete[1], out.algete[0]], [out.algete[1], out.algete[0]]]},
        })
    for p in out.paradas:
        feats.append({
            "type": "Feature",
            "properties": {"tipo": "parada", "orden": p.orden, "cliente": p.cliente, "nombre": p.nombre, "llegada": p.llegada, "ventana": p.ventana, "estado_ventana": p.estado_ventana, "cajas": p.cajas},
            "geometry": {"type": "Point", "coordinates": [p.lon, p.lat]},
        })
    if out.algete:
        feats.append({"type": "Feature", "properties": {"tipo": "almacen", "nombre": "Nave de Algete"}, "geometry": {"type": "Point", "coordinates": [out.algete[1], out.algete[0]]}})
    return {"type": "FeatureCollection", "attribution": ATRIBUCION_OSM, "features": feats}


def _plan_con_permiso(session: Session, plan_id: int, user: Usuario) -> PlanV3:
    p = session.get(PlanV3, plan_id)
    if p is None:
        raise HTTPException(404)
    if user.rol == "conductor":
        rp = session.get(RutaPlantilla, p.ruta_codigo)
        if rp is None or rp.vehiculo_codigo != user.vehiculo_codigo or p.estado == "borrador":
            raise HTTPException(403, "Este plan no es de tu furgoneta.")
    return p


@router.get("/rutas/plan/{plan_id}.gpx")
def plan_gpx(plan_id: int, user: Usuario = Depends(auth.require_roles("gerencia", "almacen", "conductor")), session: Session = Depends(get_session)):
    from ..routing_v3 import navegacion

    p = _plan_con_permiso(session, plan_id, user)
    return Response(navegacion.gpx(planes.leer_out(p)), media_type="application/gpx+xml",
                    headers={"Content-Disposition": f'attachment; filename="ruta_{p.ruta_codigo}_{p.fecha.isoformat()}.gpx"'})


@router.get("/rutas/plan/{plan_id}.kml")
def plan_kml(plan_id: int, user: Usuario = Depends(auth.require_roles("gerencia", "almacen", "conductor")), session: Session = Depends(get_session)):
    from ..routing_v3 import navegacion

    p = _plan_con_permiso(session, plan_id, user)
    return Response(navegacion.kml(planes.leer_out(p)), media_type="application/vnd.google-earth.kml+xml",
                    headers={"Content-Disposition": f'attachment; filename="ruta_{p.ruta_codigo}_{p.fecha.isoformat()}.kml"'})


@router.get("/api/rutas/plan/{plan_id}.geojson")
def api_plan(plan_id: int, user: Usuario = Depends(auth.require_roles("gerencia", "almacen")), session: Session = Depends(get_session)):
    p = session.get(PlanV3, plan_id)
    if p is None:
        raise HTTPException(404)
    return JSONResponse(plan_geojson(planes.leer_out(p)), media_type="application/geo+json")


@router.get("/api/rutas/zbe.geojson")
def api_zbe(user: Usuario = Depends(auth.require_roles("gerencia", "almacen", "comercial"))):
    return JSONResponse(zbe.geojson(), media_type="application/geo+json")


@router.get("/api/rutas/base.geojson")
def api_base(user: Usuario = Depends(auth.require_roles("gerencia", "almacen", "comercial"))):
    d = grafo_mod.directorio()
    f = d / "base_simplificada.geojson"
    if not f.exists():
        return JSONResponse({"type": "FeatureCollection", "features": []}, media_type="application/geo+json")
    return Response(f.read_bytes(), media_type="application/geo+json")


_base_cache: dict[str, tuple] = {}
_base_lock = threading.Lock()


def _base_indexada(d: Path):
    f = d / "base_simplificada.geojson"
    clave = str(f)
    with _base_lock:
        if clave not in _base_cache and f.exists():
            gj = json.loads(f.read_text(encoding="utf-8"))
            items = []
            for feat in gj["features"]:
                cs = feat["geometry"]["coordinates"]
                if len(cs) < 2:
                    continue
                lons = [c[0] for c in cs]
                lats = [c[1] for c in cs]
                mid = cs[len(cs) // 2]
                an = int(anillo_de(haversine_m(mid[1], mid[0], SOL[0], SOL[1]) / 1000))
                items.append((min(lons), min(lats), max(lons), max(lats), int(feat["properties"]["g"]), an, cs))
            _base_cache[clave] = tuple(items)
        return _base_cache.get(clave, ())


@router.get("/api/rutas/trafico.geojson")
def api_trafico(franja: int = 32, bbox: str = "", fecha: str = "", user: Usuario = Depends(auth.require_roles("gerencia", "almacen"))):
    """Vías rápidas y principales del área visible coloreadas por el factor de tráfico de la franja."""
    franja = max(0, min(95, franja))
    try:
        x0, y0, x1, y1 = (float(v) for v in bbox.split(",")) if bbox else (-180.0, -90.0, 180.0, 90.0)
    except ValueError:
        raise HTTPException(422, "bbox no válido") from None
    f = fecha_param(fecha)
    perfil = perfiles.perfil_activo()
    tipo = perfiles.tipo_dia(f)
    feats = []
    for minx, miny, maxx, maxy, g, an, cs in _base_indexada(grafo_mod.directorio()):
        if maxx < x0 or minx > x1 or maxy < y0 or miny > y1:
            continue
        fac = perfil.factor(g, an, franja, tipo)
        feats.append({"type": "Feature", "properties": {"f": round(fac, 2), "g": g}, "geometry": {"type": "LineString", "coordinates": cs}})
        if len(feats) >= 4000:
            break
    return JSONResponse({"type": "FeatureCollection", "franja": perfiles.hhmm_franja(franja), "perfil": perfil.version, "attribution": ATRIBUCION_MADRID, "features": feats}, media_type="application/geo+json")


@router.get("/api/rutas/prospectos.geojson")
def api_prospectos(ruta: str = "", dia: int = -1, user: Usuario = Depends(auth.require_roles("gerencia", "almacen", "comercial")), session: Session = Depends(get_session)):
    from ..models import Prospecto

    q = select(Prospecto).where(Prospecto.estado.in_(["nuevo", "contactado"]))
    if ruta:
        q = q.where(Prospecto.ruta_sugerida == ruta)
    if dia >= 0:
        q = q.where(Prospecto.dia_sugerido == dia)
    feats = [
        {"type": "Feature", "properties": {"osm_id": p.osm_id, "nombre": p.nombre, "tipo": p.tipo, "desvio_min": p.desvio_min, "puntuacion": p.puntuacion},
         "geometry": {"type": "Point", "coordinates": [p.lon, p.lat]}}
        for p in session.scalars(q.order_by(Prospecto.puntuacion.desc()).limit(300))
    ]
    return JSONResponse({"type": "FeatureCollection", "attribution": "Datos de OpenStreetMap (ODbL)", "features": feats}, media_type="application/geo+json")


__all__ = ["router", "plan_geojson", "qr_png", "math"]
