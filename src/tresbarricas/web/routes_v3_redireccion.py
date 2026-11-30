"""Direcciones del módulo de rutas de la v2: redirigen a las pantallas de la v3 (G11). El código v2 sigue en /v2/rutas/…"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

router = APIRouter()

DESTINOS = {
    "plan": "/rutas/manana",
    "escenarios": "/motor",
    "modelo": "/motor",
}


def _destino(request: Request, seccion: str) -> RedirectResponse:
    destino = DESTINOS[seccion]
    fecha = request.query_params.get("fecha")
    if fecha and seccion == "plan":
        destino += f"?fecha={fecha}"
    return RedirectResponse(destino, status_code=303)


@router.get("/rutas/plan")
@router.post("/rutas/plan/calcular")
def plan(request: Request):
    return _destino(request, "plan")


@router.post("/rutas/plan/{plan_id:int}/mover")
@router.post("/rutas/plan/{plan_id:int}/aprobar")
def plan_acciones(plan_id: int, request: Request):
    return _destino(request, "plan")


@router.get("/rutas/escenarios")
@router.post("/rutas/escenarios/calcular")
def escenarios(request: Request):
    return _destino(request, "escenarios")


@router.post("/rutas/escenarios/{esc_id:int}/propuesta")
def escenarios_propuesta(esc_id: int, request: Request):
    return _destino(request, "escenarios")


@router.get("/rutas/modelo")
@router.post("/rutas/modelo/reentrenar")
def modelo(request: Request):
    return _destino(request, "modelo")
