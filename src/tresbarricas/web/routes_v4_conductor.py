"""v4 · H5: la ruta en el móvil del conductor.

- `/c/<token>` (capa B): la misma interfaz del visor con datos del servidor; `/c/<token>/datos.json`,
  `/c/<token>/replay.json` y `/c/<token>/replay`. Token inválido, caducado o revocado → 404 neutro.
  Las respuestas JSON de `/c/` admiten CORS sin credenciales: el visor publicado (capa A) puede enviar las
  entregas al servidor con el propio token como única autorización.
- `/rutas/hoja/{plan_id}` (capa C): hoja A4 con la tabla de paradas y un QR de Google Maps por tramo de 4.
- `/rutas/qr/{plan_id}/{k}.png`: el QR elegido según 7.1 (nunca local ni http).
- Enlaces: crear al aprobar, regenerar, revocar y «Probar enlace de conductor» (10 min).
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, auth, config, utils
from ..config import PROJECT_ROOT
from ..db import get_session
from ..models import ParadaV3, PlanV3, Usuario
from ..routing_v3 import enlaces, planes, qr_conductor
from .templating import json_para_script, render

router = APIRouter()
VISOR_DIR = PROJECT_ROOT / "visor"
CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type", "Access-Control-Max-Age": "600", "Cache-Control": "no-store"}


def _valido(session: Session, token: str) -> tuple[PlanV3, object]:
    r = enlaces.validar(session, token)
    if r is None:
        raise HTTPException(404)
    session.commit()
    return r


def datos_b(session: Session, plan: PlanV3, token: str, request: Request | None = None) -> dict:
    from .. import red

    out = planes.leer_out(plan)
    base = red.base_publica(request)
    url_b = f"{base.url}/c/{token}" if base.https else None
    d = qr_conductor.datos_compactos(session, plan, out, url_b)
    d["ids"] = {str(pv.orden): pv.id for pv in session.scalars(select(ParadaV3).where(ParadaV3.plan_id == plan.id))}
    d["estados"] = {str(pv.orden): pv.estado for pv in session.scalars(select(ParadaV3).where(ParadaV3.plan_id == plan.id))}
    return d


def _html_visor(token: str, gps: bool, https: bool, corte: str = "16:30") -> str:
    html = (VISOR_DIR / "index.html").read_text(encoding="utf-8")
    cfg = json_para_script({"base": f"/c/{token}", "gps": gps, "https": https, "corte": corte})
    extra = '<base href="/visor/">\n  <script>window.TB_B = ' + cfg + ";</script>"
    if gps:
        extra += '\n  <script src="/static/gps_conductor.js" defer></script>'
    return html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n  ' + extra, 1)


@router.get("/c/{token}", response_class=HTMLResponse)
def visor_b(token: str, request: Request, session: Session = Depends(get_session)):
    from .. import red

    plan, _ = _valido(session, token)
    gps = utils.param(session, "gps_habilitado", "1") == "1"
    https = red.base_publica(request).https or request.url.scheme == "https"
    return HTMLResponse(_html_visor(token, gps, https, utils.param(session, "gps_hora_corte", "16:30")), headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer"})


@router.get("/c/{token}/datos.json")
def visor_b_datos(token: str, request: Request, session: Session = Depends(get_session)):
    r = enlaces.validar(session, token)
    if r is None:
        return JSONResponse({"detail": "Not Found"}, status_code=404, headers=CORS)
    session.commit()
    return JSONResponse(datos_b(session, r[0], token, request), headers=CORS)


@router.options("/c/{token}/{resto:path}")
def visor_b_preflight(token: str, resto: str):
    return Response(status_code=204, headers=CORS)


@router.get("/c/{token}/replay.json")
def visor_b_replay(token: str, session: Session = Depends(get_session)):
    from .routes_v4_replay import replay_de

    r = enlaces.validar(session, token)
    if r is None:
        return JSONResponse({"detail": "Not Found"}, status_code=404, headers=CORS)
    session.commit()
    return JSONResponse(replay_de(session, r[0]), headers=CORS)


@router.get("/c/{token}/replay")
def visor_b_replay_pagina(token: str, request: Request, session: Session = Depends(get_session)):
    plan, _ = _valido(session, token)
    cfg = json_para_script({"url": f"/c/{token}/replay.json", "plan_id": plan.id, "fecha": plan.fecha.isoformat(), "ruta": plan.ruta_codigo,
                            "base": None, "modo": "conductor", "puede_generar": False,
                            "atribucion": "© colaboradores de OpenStreetMap · Datos de tráfico: Ayuntamiento de Madrid"})
    return render(request, "interno/replay_completo.html", modo="conductor", config_replay=cfg, fecha=plan.fecha, ruta=plan.ruta_codigo,
                  volver=f"/c/{token}")


# ---------------------------------------------------------------------------
# Equipo: QR elegido, hoja impresa por tramos y gestión de enlaces
# ---------------------------------------------------------------------------

requiere_qr = auth.require_roles("gerencia", "almacen")


def eleccion(session: Session, plan: PlanV3, request: Request | None = None) -> qr_conductor.EleccionQR:
    out = planes.leer_out(plan)
    token = enlaces.token_vigente(session, plan) if plan.estado != "borrador" else None
    return qr_conductor.elegir(session, plan, out, request, token)


@router.get("/rutas/qr/{plan_id}/{k}.png")
def qr_plan(plan_id: int, k: int, request: Request, user: Usuario = Depends(requiere_qr), session: Session = Depends(get_session)):
    plan = session.get(PlanV3, plan_id)
    if plan is None:
        raise HTTPException(404)
    e = eleccion(session, plan, request)
    if not 0 <= k < len(e.urls):
        raise HTTPException(404)
    return Response(qr_conductor.qr_png(e.urls[k], box_size=8), media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/rutas/hoja/{plan_id}")
def hoja(plan_id: int, request: Request, user: Usuario = Depends(auth.require_seccion("/rutas/hoja")), session: Session = Depends(get_session)):
    plan = session.get(PlanV3, plan_id)
    if plan is None:
        raise HTTPException(404)
    out = planes.leer_out(plan)
    por = int(float(utils.param(session, "paradas_por_tramo_google", "4") or 4))
    tramos = qr_conductor.tramos_google(out, por)
    e = eleccion(session, plan, request)
    return render(request, "interno/hoja_ruta.html", plan=plan, out=out,
                  tramos=[(t, qr_conductor.qr_data_uri(t.url, 6)) for t in tramos],
                  principal=[(titulo, qr_conductor.qr_data_uri(u, 6)) for titulo, u in zip(e.titulo, e.urls, strict=False)] if e.capa in ("A", "B") else [],
                  capa=e.capa)


@router.post("/rutas/plan_v3/{plan_id}/enlace")
def regenerar_enlace(plan_id: int, user: Usuario = Depends(auth.require_route("/rutas/planificar")), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/rutas/planificar")
    plan = session.get(PlanV3, plan_id)
    if plan is None or plan.estado == "borrador":
        raise HTTPException(409, "Solo los planes aprobados tienen enlace de conductor.")
    enlaces.revocar_plan(session, plan, user.usuario)
    enlaces.crear(session, plan, user.usuario)
    session.commit()
    return RedirectResponse(f"/rutas/planificar?fecha={plan.fecha.isoformat()}&ok=Enlace del conductor regenerado: el anterior ya no funciona", status_code=303)


@router.post("/rutas/plan_v3/{plan_id}/enlace/revocar")
def revocar_enlaces_plan(plan_id: int, user: Usuario = Depends(auth.require_route("/rutas/planificar")), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/rutas/planificar")
    plan = session.get(PlanV3, plan_id)
    if plan is None:
        raise HTTPException(404)
    n = enlaces.revocar_plan(session, plan, user.usuario)
    session.commit()
    return RedirectResponse(f"/rutas/planificar?fecha={plan.fecha.isoformat()}&ok={n} enlaces revocados", status_code=303)


@router.post("/ajustes/acceso/enlaces/{enlace_id}/revocar")
def revocar_desde_acceso(enlace_id: int, user: Usuario = Depends(auth.require_route("/ajustes/acceso")), session: Session = Depends(get_session)):
    ok = enlaces.revocar(session, enlace_id, user.usuario)
    session.commit()
    return RedirectResponse("/ajustes/acceso?ok=" + ("Enlace revocado" if ok else "Ese enlace ya no estaba activo") + "#enlaces", status_code=303)


@router.post("/ajustes/acceso/probar")
def probar_enlace(user: Usuario = Depends(auth.require_route("/ajustes/acceso")), session: Session = Depends(get_session)):
    plan = session.scalar(select(PlanV3).where(PlanV3.estado != "borrador").order_by(PlanV3.fecha.desc(), PlanV3.id.desc())) or \
        session.scalar(select(PlanV3).order_by(PlanV3.fecha.desc(), PlanV3.id.desc()))
    if plan is None:
        return RedirectResponse("/ajustes/acceso?error=No hay ningún plan para probar el enlace", status_code=303)
    _, token = enlaces.crear(session, plan, user.usuario, minutos=10, prueba=True)
    audit.log(session, user.usuario, "probar_enlace_conductor", f"plan_v3:{plan.id}")
    session.commit()
    return RedirectResponse(f"/c/{token}", status_code=303)


def montar_visor(app) -> None:
    """El servidor local también sirve el visor estático en /visor/ para probarlo (7.3)."""
    from fastapi.staticfiles import StaticFiles

    if Path(VISOR_DIR).exists():
        app.mount("/visor", StaticFiles(directory=str(VISOR_DIR), html=True), name="visor")


__all__ = ["router", "montar_visor", "datos_b", "config"]


# ---------------------------------------------------------------------------
# H6 · Entregas desde el móvil (capa B) y cierre por QR (oficina)
# ---------------------------------------------------------------------------

MAX_FOTO = int(1.5 * 1024 * 1024)


@router.post("/c/{token}/parada/{parada_id}/estado")
async def visor_b_estado(token: str, parada_id: int, request: Request, session: Session = Depends(get_session)):
    from ..routing_v3 import ejecucion

    r = enlaces.validar(session, token)
    if r is None:
        return JSONResponse({"detail": "Not Found"}, status_code=404, headers=CORS)
    plan = r[0]
    pv = session.get(ParadaV3, parada_id)
    if pv is None or pv.plan_id != plan.id:
        return JSONResponse({"detail": "Not Found"}, status_code=404, headers=CORS)
    try:
        datos = await request.json()
    except ValueError:
        return JSONResponse({"error": "JSON no válido"}, status_code=422, headers=CORS)
    try:
        res = ejecucion.marcar(session, plan, pv, str(datos.get("estado", "")), datos.get("ts_cliente"), f"enlace:{plan.ruta_codigo}", "token",
                               datos.get("cajas"), datos.get("motivo"), str(datos.get("texto") or "")[:140], datos.get("llegada_ts"))
    except HTTPException as exc:
        session.rollback()
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code, headers=CORS)
    session.commit()
    return JSONResponse(res, headers=CORS)


@router.post("/c/{token}/parada/{parada_id}/foto")
async def visor_b_foto(token: str, parada_id: int, request: Request, session: Session = Depends(get_session)):
    """Foto opcional del albarán firmado: máx. 1,5 MB, reescalada con Pillow a 1600 px (8.2)."""
    import io

    from PIL import Image

    r = enlaces.validar(session, token)
    pv = session.get(ParadaV3, parada_id) if r else None
    if r is None or pv is None or pv.plan_id != r[0].id:
        return JSONResponse({"detail": "Not Found"}, status_code=404, headers=CORS)
    form = await request.form()
    f = form.get("foto")
    if f is None or not hasattr(f, "read"):
        await form.close()
        return JSONResponse({"error": "Falta la foto"}, status_code=422, headers=CORS)
    data = await f.read()
    await form.close()
    if len(data) > MAX_FOTO:
        return JSONResponse({"error": "La foto pasa de 1,5 MB"}, status_code=413, headers=CORS)
    try:
        img = Image.open(io.BytesIO(data)).convert("RGB")
        img.thumbnail((1600, 1600))
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "No es una imagen válida"}, status_code=422, headers=CORS)
    carpeta = config.settings.uploads_dir / "entregas"
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"parada_v3_{pv.id}.jpg"
    img.save(destino, "JPEG", quality=82)
    pv.foto_entrega = str(destino)
    audit.log(session, f"enlace:{r[0].ruta_codigo}", "foto_entrega", f"parada_v3:{pv.id}")
    session.commit()
    return JSONResponse({"ok": True}, headers=CORS)


requiere_cierre = auth.require_seccion("/rutas/cierre")


@router.get("/rutas/cierre")
def cierre_pagina(request: Request, user: Usuario = Depends(requiere_cierre)):
    return render(request, "interno/rutas_cierre.html", puede=user.rol in ("almacen", "administracion"))


@router.post("/rutas/cierre")
async def cierre_registrar(request: Request, user: Usuario = Depends(requiere_cierre), session: Session = Depends(get_session)):
    from ..routing_v3 import ejecucion

    if user.rol not in ("almacen", "administracion"):
        raise HTTPException(403, "Solo almacén y administración registran cierres.")
    if "application/json" in request.headers.get("content-type", ""):
        texto = (await request.json()).get("codigo", "")
    else:
        texto = (await request.form()).get("codigo", "")
    try:
        res = ejecucion.aplicar_cierre(session, str(texto), user.usuario)
    except HTTPException as exc:
        session.rollback()
        if "application/json" in request.headers.get("accept", ""):
            return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
        return render(request, "interno/rutas_cierre.html", status_code=exc.status_code, puede=True, mensaje_error=exc.detail, codigo=texto)
    session.commit()
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse(res)
    return render(request, "interno/rutas_cierre.html", puede=True, resultado=res,
                  mensaje_ok=f"Ruta {res['ruta']} del {res['fecha']}: {res['registradas']} marcas registradas, {res['repetidas']} ya estaban")
