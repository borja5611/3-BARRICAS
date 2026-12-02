"""Aplicación FastAPI de 3-BARRICAS."""

from __future__ import annotations

import logging
import time
import traceback

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import audit, auth, db, utils
from . import routes_auth, routes_customers, routes_insights, routes_documents, routes_driver, routes_notify, routes_inbox, routes_internal, routes_orders, routes_portal, routes_public, routes_routes, routes_v3_captacion, routes_v3_llamadas, routes_v3_motor, routes_v3_organizar, routes_v3_redireccion, routes_v3_rutas, routes_panel, routes_acceso, routes_v4_replay, routes_v4_conductor, routes_v4_vivo, routes_v4_pedidos, routes_v4_planificador, routes_v4_almacen, routes_v4_inicio, routes_v4_motor, routes_area_clientes
from .templating import STATIC_DIR, render

log = logging.getLogger("tresbarricas")

app = FastAPI(title="3-BARRICAS", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.middleware("http")
async def _cabeceras_y_sesion(request: Request, call_next):
    """Cabeceras del panel (4.2) y renovación de la cookie de equipo con la actividad (4.3)."""
    from .. import seguridad_web

    response = await call_next(request)
    path = request.url.path
    if not seguridad_web.es_publica(path):
        for k, v in seguridad_web.CABECERAS_PANEL.items():
            response.headers.setdefault(k, v)
    token = request.cookies.get(auth.COOKIE_EQUIPO)
    if token and "set-cookie" not in {k.lower() for k in response.headers.keys()}:
        datos = auth.leer_sesion_equipo(token)
        if datos is None:
            response.delete_cookie(auth.COOKIE_EQUIPO, path="/")
        elif time.time() - float(datos.get("a", 0)) > 60:
            response.set_cookie(auth.COOKIE_EQUIPO, auth.renovar_token(datos), max_age=auth.MAX_AGE_INTERNO, httponly=True,
                                samesite="lax", secure=seguridad_web.cookie_segura(), path="/")
    return response


from ..seguridad_web import CsrfMiddleware  # noqa: E402

app.add_middleware(CsrfMiddleware)


@app.get("/salud")
def salud() -> dict:
    return {"ok": True}


app.include_router(routes_auth.router)
app.include_router(routes_area_clientes.router)
app.include_router(routes_panel.router)
app.include_router(routes_acceso.router)
app.include_router(routes_v4_replay.router)
app.include_router(routes_v4_conductor.router)
app.include_router(routes_v4_vivo.router)
app.include_router(routes_v4_planificador.router)
app.include_router(routes_v4_almacen.router)
routes_v4_conductor.montar_visor(app)
app.include_router(routes_v4_motor.router)  # antes que routes_v3_motor: /motor v4
app.include_router(routes_v4_inicio.router)  # antes que routes_internal: Centro de mando
app.include_router(routes_v4_pedidos.router)  # antes que routes_orders: tapa la lista v2 y /pedidos/nuevo
app.include_router(routes_internal.router)
app.include_router(routes_public.router)
app.include_router(routes_documents.router)
app.include_router(routes_inbox.router)
app.include_router(routes_orders.router)
app.include_router(routes_portal.router)
app.include_router(routes_routes.router)
app.include_router(routes_driver.router)
app.include_router(routes_notify.router)
app.include_router(routes_customers.router)
app.include_router(routes_insights.router)
app.include_router(routes_v3_rutas.router)
app.include_router(routes_v3_llamadas.router)
app.include_router(routes_v3_organizar.router)
app.include_router(routes_v3_motor.router)
app.include_router(routes_v3_captacion.router)
app.include_router(routes_v3_redireccion.router)
# La ruta secreta del panel (/{ruta}) va la última: todo lo demás tiene prioridad.
app.include_router(routes_acceso.router_entrada)

# Carpeta vigilada de llamadas (12.1); los tests la desactivan con BARRICAS_VIGILAR_LLAMADAS=0
from ..calls import vigilante  # noqa: E402
from ..routing_v3 import organizer  # noqa: E402

vigilante.arrancar()
organizer.arrancar_programador()  # organiza mañana a la hora de corte (BARRICAS_ORGANIZAR_AUTO=0 lo desactiva)


# ---------------------------------------------------------------------------
# Errores
# ---------------------------------------------------------------------------

_TITULOS = {
    401: "Acceso necesario",
    403: "Sin permiso",
    404: "Página no encontrada",
    409: "Acción no permitida en este estado",
    413: "Fichero demasiado grande",
    422: "Datos no válidos",
}


def _wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "") and "text/html" not in request.headers.get(
        "accept", ""
    )


@app.exception_handler(auth.LoginRequired)
async def _login_required(request: Request, exc: auth.LoginRequired):
    """Sin sesión de equipo: 404 neutro, idéntico al de una URL inexistente (v4, 4.2).
    En el portal del cliente se lleva al área de clientes."""
    if exc.portal:
        return RedirectResponse("/clientes", status_code=303)
    return _no_encontrada(request)


def _no_encontrada(request: Request):
    if _wants_json(request):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    request.state.user = None
    return render(request, "error.html", status_code=404, titulo=_TITULOS[404], detalle="La página que buscas no existe.", inicio="/")


@app.exception_handler(auth.CompletarCuenta)
async def _completar_cuenta(request: Request, exc: auth.CompletarCuenta):
    return RedirectResponse(exc.destino, status_code=303)


@app.exception_handler(auth.SinPermiso)
async def _sin_permiso(request: Request, exc: auth.SinPermiso):
    """Pantalla de permisos (v4, 3.3): 403 dentro del armazón, o JSON para /api y Accept: application/json."""
    from . import permisos

    sec = permisos.seccion_de(exc.path)
    nombre = sec.nombre if sec else exc.path
    if request.url.path.startswith("/api/") or _wants_json(request):
        return JSONResponse({"error": "sin_permiso", "seccion": nombre, "roles": exc.roles, "tu_rol": exc.user.rol}, status_code=403)
    request.state.user = exc.user
    return render(
        request,
        "interno/sin_permiso.html",
        status_code=403,
        nombre_seccion=nombre,
        roles_texto=permisos.roles_texto(exc.roles),
        inicio_url=auth.home_for(exc.user.rol),
    )


@app.exception_handler(StarletteHTTPException)
async def _http_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404 and getattr(request.state, "user", None) is None:
        return _no_encontrada(request)
    if _wants_json(request):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    user = getattr(request.state, "user", None)
    detalle = exc.detail if isinstance(exc.detail, str) and exc.detail not in {"Not Found"} else None
    return render(
        request,
        "error.html",
        status_code=exc.status_code,
        titulo=_TITULOS.get(exc.status_code, "Error"),
        detalle=detalle or ("La página que buscas no existe." if exc.status_code == 404 else utils.GENERIC_ERROR),
        inicio=auth.home_for(user.rol) if user is not None else "/",
    )


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):  # pragma: no cover - depende del fallo
    log.error("Error no controlado en %s: %s", request.url.path, traceback.format_exc())
    try:
        with db.session_scope() as s:
            user = getattr(request.state, "user", None)
            audit.log(s, user.usuario if user else None, "error", request.url.path, error=repr(exc)[:500])
    except Exception:
        pass
    return render(request, "error.html", status_code=500, titulo="Error", detalle=utils.GENERIC_ERROR, inicio="/")


__all__ = ["app", "HTTPException"]
