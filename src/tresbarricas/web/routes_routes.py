"""Rutas Madrid de la v2: plan del día, escenarios y modelo de tiempos.

Desconectadas de la navegación en la v3 (G11): viven en /v2/rutas/… y sus direcciones antiguas redirigen a
las pantallas nuevas (/rutas/manana, /motor). El código se conserva."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from markupsafe import Markup
from sqlalchemy.orm import Session

from .. import audit, auth, utils
from ..db import get_session
from ..logistics import mapa, plan_dia, scenarios, service_time
from ..models import Escenario, PlanReparto, Usuario, Vehiculo
from .templating import render

router = APIRouter()


def _fecha(valor: str) -> date:
    try:
        return date.fromisoformat(valor) if valor else plan_dia.manana()
    except ValueError:
        raise HTTPException(422, "Fecha no válida.") from None


@router.get("/v2/rutas/plan")
def plan(request: Request, fecha: str = "", user: Usuario = Depends(auth.require_route("/v2/rutas/plan")), session: Session = Depends(get_session)):
    f = _fecha(fecha)
    p = plan_dia.plan_de(session, f)
    res = plan_dia.resultado(session, p) if p else None
    from ..logistics import datos

    pendientes = datos.pedidos_confirmados(session, f)
    paradas = sorted(p.paradas, key=lambda x: (x.vehiculo_codigo or "~", x.vuelta, x.orden)) if p else []
    return render(
        request,
        "interno/rutas_plan.html",
        fecha=f,
        manana=plan_dia.manana(),
        fechas=plan_dia.fechas_con_pedidos(session),
        plan=p,
        res=res,
        paradas=paradas,
        pendientes=pendientes,
        mapa=Markup(mapa.svg(res, f"Plan del {utils.fecha_corta(f)}")) if res else None,
        vehiculos=[v for v in session.query(Vehiculo).filter(Vehiculo.activo.is_(True), Vehiculo.hipotetico.is_(False)).order_by(Vehiculo.codigo)],
        puede_escribir=auth.can_write(user, "/v2/rutas/plan"),
        mensaje_ok=request.query_params.get("ok"),
        mensaje_error=request.query_params.get("error"),
    )


@router.post("/v2/rutas/plan/calcular")
def calcular(fecha: str = Form(""), user: Usuario = Depends(auth.require_route("/v2/rutas/plan")), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/v2/rutas/plan")
    f = _fecha(fecha)
    p = plan_dia.calcular(session, f, user.usuario)
    session.commit()
    n = sum(1 for x in p.paradas if x.vehiculo_codigo)
    return RedirectResponse(f"/v2/rutas/plan?fecha={f.isoformat()}&ok=Plan calculado: {n} paradas asignadas", status_code=303)


def _plan(session: Session, plan_id: int) -> PlanReparto:
    p = session.get(PlanReparto, plan_id)
    if p is None:
        raise HTTPException(404)
    return p


@router.post("/v2/rutas/plan/{plan_id}/mover")
def mover(
    plan_id: int,
    parada_id: int = Form(...),
    destino: str = Form(...),
    user: Usuario = Depends(auth.require_route("/v2/rutas/plan")),
    session: Session = Depends(get_session),
):
    auth.ensure_write(user, "/v2/rutas/plan")
    p = _plan(session, plan_id)
    if destino == "aplazar":
        veh, vuelta = "", 0
    else:
        try:
            veh, v = destino.split(":")
            vuelta = int(v)
        except ValueError:
            raise HTTPException(422, "Destino no válido.") from None
    try:
        plan_dia.mover(session, p, parada_id, veh, vuelta, user.usuario)
    except HTTPException as exc:
        if exc.status_code == 409:
            session.rollback()
            return RedirectResponse(f"/v2/rutas/plan?fecha={p.fecha.isoformat()}&error={exc.detail}", status_code=303)
        raise
    session.commit()
    return RedirectResponse(f"/v2/rutas/plan?fecha={p.fecha.isoformat()}&ok=Parada movida y horas recalculadas", status_code=303)


@router.post("/v2/rutas/plan/{plan_id}/aprobar")
def aprobar(plan_id: int, user: Usuario = Depends(auth.require_route("/v2/rutas/plan")), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/v2/rutas/plan")
    p = _plan(session, plan_id)
    n = plan_dia.aprobar(session, p, user.usuario)
    session.commit()
    return RedirectResponse(f"/v2/rutas/plan?fecha={p.fecha.isoformat()}&ok=Plan aprobado: {n} avisos de franja en la bandeja de salida", status_code=303)


@router.get("/v2/rutas/escenarios")
def escenarios(
    request: Request,
    ver: int = 0,
    dia: str = "",
    user: Usuario = Depends(auth.require_route("/v2/rutas/escenarios")),
    session: Session = Depends(get_session),
):
    lote = scenarios.ultimos(session)
    sel = next((e for e in lote if e.id == ver), lote[1] if len(lote) > 1 else (lote[0] if lote else None))
    dia = dia or scenarios.SEMANA[0].isoformat()
    res_dia = sel.resultado_json["por_dia"].get(dia) if sel else None
    return render(
        request,
        "interno/rutas_escenarios.html",
        lote=lote,
        tabla=scenarios.tabla_comparativa(lote),
        sel=sel,
        dia=dia,
        dias=scenarios.SEMANA,
        res_dia=res_dia,
        mapa=Markup(mapa.svg(res_dia, f"{sel.nombre} · {dia}")) if res_dia else None,
        texto=scenarios.TEXTO_NO_DECISION,
        etiqueta_manual=scenarios.manual_plan.ETIQUETA,
        mensaje_ok=request.query_params.get("ok"),
    )


@router.post("/v2/rutas/escenarios/calcular")
def calcular_escenarios(user: Usuario = Depends(auth.require_route("/v2/rutas/escenarios")), session: Session = Depends(get_session)):
    scenarios.calcular_todos(session, user.usuario)
    session.commit()
    return RedirectResponse("/v2/rutas/escenarios?ok=Calculados los 5 escenarios", status_code=303)


@router.post("/v2/rutas/escenarios/{esc_id}/propuesta")
def propuesta(esc_id: int, user: Usuario = Depends(auth.require_route("/v2/rutas/escenarios")), session: Session = Depends(get_session)):
    e = session.get(Escenario, esc_id)
    if e is None:
        raise HTTPException(404)
    scenarios.aprobar_propuesta(session, e, user.usuario)
    session.commit()
    return RedirectResponse(f"/v2/rutas/escenarios?ver={e.id}&ok=Escenario marcado como propuesta", status_code=303)


@router.get("/v2/rutas/modelo")
def modelo(request: Request, user: Usuario = Depends(auth.require_route("/v2/rutas/modelo")), session: Session = Depends(get_session)):
    m = service_time.modelo_actual(session)
    ejemplos = [
        ("Bar, 3 cajas, acceso normal", m.predecir(3, "normal", "bar", 1)),
        ("Restaurante, 6 cajas, escaleras", m.predecir(6, "escaleras", "restaurante", 1)),
        ("Hotel, 10 cajas, acceso normal", m.predecir(10, "normal", "hotel", 1)),
        ("Vinoteca, 4 cajas, calle peatonal", m.predecir(4, "peatonal", "vinoteca", 1)),
    ]
    return render(
        request,
        "interno/rutas_modelo.html",
        m=m,
        ejemplos=ejemplos,
        entregas=service_time.entregas_registradas(session),
        mensaje_ok=request.query_params.get("ok"),
    )


@router.post("/v2/rutas/modelo/reentrenar")
def reentrenar(user: Usuario = Depends(auth.require_route("/v2/rutas/modelo")), session: Session = Depends(get_session)):
    m = service_time.modelo_actual(session, forzar=True)
    audit.log(session, user.usuario, "reentrenar_modelo_tiempos", "modelo_tiempos", n=m.n_entregas, mae=m.mae)
    session.commit()
    return RedirectResponse("/v2/rutas/modelo?ok=Modelo reentrenado", status_code=303)
