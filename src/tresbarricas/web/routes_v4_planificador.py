"""v4 · H8 (10.3): Planificador de rutas. El jefe de almacén decide; gerencia lee. Nada se aprueba solo."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from .. import auth, utils
from ..db import get_session
from ..models import PlanV3, Usuario
from ..routing_v3 import enlaces, organizer, planes, planificador
from .routes_v3_rutas import fecha_param
from .templating import json_para_script, render

router = APIRouter()
requiere = auth.require_route("/rutas/planificar")
COLORES = ["#6b1e2e", "#1f5f8b", "#2e7d4f", "#b7791f", "#5b3d99"]


def _puede(user: Usuario) -> bool:
    return auth.can_write(user, "/rutas/planificar")


@router.get("/rutas/planificar")
def pagina(request: Request, fecha: str = "", generar: int = 0, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    f = fecha_param(fecha)
    rutas = planes.rutas(session)
    prop = planificador.propuesta(session, f)
    tarjetas = []
    for k, rp in enumerate(rutas):
        p = planes.plan_de(session, f, rp.codigo)
        out = planes.leer_out(p) if p else None
        geo = []
        if p:
            for feat in (p.geometria_json or {}).get("features", []):
                cs = feat["geometry"]["coordinates"]
                geo += [[c[1], c[0]] for c in cs[:: max(1, len(cs) // 80)]]
        tarjetas.append({"ruta": rp, "plan": p, "out": out, "color": COLORES[k % len(COLORES)], "geo": geo,
                         "pedidos": len(planes.pedidos_ruta(session, f, rp.codigo)), "enlace": enlaces.vigente(session, p) if p else None,
                         "salido": planificador.ha_salido(p) if p else False})
    datos = {"fecha": f.isoformat(), "puede": _puede(user), "algete": list(planes.ALGETE),
             "rutas": [{"ruta": t["ruta"].codigo, "plan": t["plan"].id if t["plan"] else None, "estado": t["plan"].estado if t["plan"] else None,
                        "color": t["color"], "geo": t["geo"], "actual": prop.get(t["ruta"].codigo), "motor": (prop.get(t["ruta"].codigo) or {}).get("motor") or None}
                       for t in tarjetas]}
    return render(request, "interno/rutas_planificar.html", fecha=f, tarjetas=tarjetas, datos_json=json_para_script(datos), puede=_puede(user),
                  llamar=organizer.avisos_llamar(session, f), corte=utils.param(session, "hora_corte_pedidos", "18:00"), generar=generar,
                  mensaje_ok=request.query_params.get("ok"), mensaje_error=request.query_params.get("error"))


@router.post("/api/rutas/plan/{plan_id}/simular")
async def simular(plan_id: int, request: Request, user: Usuario = Depends(auth.require_roles("almacen", "gerencia")), session: Session = Depends(get_session)):
    """Recalcula horas, km, cajas y ventanas con el orden que se pase. No guarda nada."""
    p = session.get(PlanV3, plan_id)
    if p is None:
        raise HTTPException(404)
    datos = await request.json()
    asignacion = {str(k): [str(c) for c in v] for k, v in (datos.get("rutas") or {}).items()}
    try:
        res = planificador.simular(session, p.fecha, asignacion)
    except HTTPException as exc:
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
    finally:
        session.rollback()  # garantía: la simulación no escribe
    return JSONResponse({"fecha": p.fecha.isoformat(), "rutas": res})


def _volver(f, ok: str = "", error: str = "") -> RedirectResponse:
    q = f"&ok={ok}" if ok else f"&error={error}"
    return RedirectResponse(f"/rutas/planificar?fecha={f.isoformat()}{q}", status_code=303)


@router.post("/rutas/planificar/guardar")
def guardar(fecha: str = Form(...), asignacion: str = Form(...), user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/rutas/planificar")
    f = fecha_param(fecha)
    try:
        planificador.guardar(session, f, {str(k): [str(c) for c in v] for k, v in json.loads(asignacion).items()}, user.usuario)
    except HTTPException as exc:
        session.rollback()
        return _volver(f, error=str(exc.detail))
    except ValueError:
        return _volver(f, error="Orden no válido")
    session.commit()
    return _volver(f, ok="Orden guardado. Revísalo y aprueba cuando esté listo")


@router.post("/rutas/planificar/optimizar")
def optimizar(fecha: str = Form(...), ruta: str = Form(...), user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/rutas/planificar")
    f = fecha_param(fecha)
    try:
        planificador.optimizar_ruta(session, f, ruta, user.usuario)
    except HTTPException as exc:
        session.rollback()
        return _volver(f, error=str(exc.detail))
    session.commit()
    return _volver(f, ok=f"Ruta {ruta}: propuesta del motor recalculada")


@router.post("/rutas/planificar/generar")
def generar(fecha: str = Form(...), user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/rutas/planificar")
    f = fecha_param(fecha)
    r = organizer.organizar(session, f, user.usuario)
    session.commit()
    if r.errores:
        return _volver(f, error="; ".join(r.errores))
    return _volver(f, ok=f"Plan generado: {len(r.planes)} rutas en borrador y {len(r.llamar)} clientes a los que llamar")


@router.post("/rutas/planificar/aprobar/{plan_id}")
def aprobar(plan_id: int, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/rutas/planificar")
    p = session.get(PlanV3, plan_id)
    if p is None:
        raise HTTPException(404)
    try:
        n = planes.aprobar(session, p, user.usuario)
    except HTTPException as exc:
        session.rollback()
        return _volver(p.fecha, error=str(exc.detail))
    session.commit()
    return _volver(p.fecha, ok=f"Plan {p.ruta_codigo} aprobado: enlace del conductor, QR y hoja listos; {n} avisos de franja en la bandeja de salida")


@router.post("/rutas/planificar/desaprobar/{plan_id}")
def desaprobar(plan_id: int, user: Usuario = Depends(requiere), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/rutas/planificar")
    p = session.get(PlanV3, plan_id)
    if p is None:
        raise HTTPException(404)
    try:
        planificador.desaprobar(session, p, user.usuario)
    except HTTPException as exc:
        session.rollback()
        return _volver(p.fecha, error=str(exc.detail))
    session.commit()
    return _volver(p.fecha, ok=f"Plan {p.ruta_codigo} vuelto a borrador; su enlace de conductor ya no funciona")
