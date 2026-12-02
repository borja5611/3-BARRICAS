"""v3 · Motor que aprende (/motor, gerencia) y validación opcional con Google Routes (/motor/validar)."""

from __future__ import annotations

import os
from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from markupsafe import Markup, escape
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth, config, utils
from ..db import get_session
from ..models import Cliente, PlanV3, Usuario, VersionMotor
from ..routing_v3 import planes
from ..trainer import loop, versiones
from .templating import render

router = APIRouter()

QUE_APRENDE = [
    ("Tiempos de viaje", "Sí", "Perfil Madrid (7.3) + corrección por tramos reales (7.4)"),
    ("Tiempo de aparcar y descargar", "Sí", "Modelo de servicio de la v2 + aparcar por anillo, con entregas reales"),
    ("Demanda por cliente", "Sí", "Probabilidad de pedir por día de la semana y cajas esperadas"),
    ("Calendario de reparto", "Sí (optimiza)", "Qué días visita cada cliente para que cada día tenga 30–35 cajas en zonas compactas"),
    ("Parámetros del optimizador", "Sí (ajusta)", "Búsqueda aleatoria sobre días de validación"),
    ("La ruta de un día concreto", "No «aprende»: se optimiza cada día con PyVRP usando todo lo anterior", "Un optimizador exacto/heurístico es mejor que una red neuronal para 10–15 paradas"),
]
DIAS = ["L", "M", "X", "J", "V"]


def svg_linea(puntos: list[tuple[float, float]], titulo: str, unidad: str, color: str = "#6b1e2e") -> Markup:
    """Gráfico de líneas SVG propio (sin librerías): ciclo en el eje X, valor en el Y."""
    an, al, mi, md, ms, mb = 420, 200, 52, 14, 28, 34
    if not puntos:
        return Markup(f'<svg viewBox="0 0 {an} {al}" class="curva" role="img" aria-label="{escape(titulo)}: sin datos"><text x="{an / 2}" y="{al / 2}" text-anchor="middle" fill="#6e6e73">{escape(titulo)}: aún sin ciclos</text></svg>')
    xs = [p[0] for p in puntos]
    ys = [p[1] for p in puntos]
    x0, x1 = min(xs), max(xs) if max(xs) > min(xs) else min(xs) + 1
    y0, y1 = min(ys), max(ys)
    if y1 - y0 < 1e-9:
        y0, y1 = y0 - 1, y1 + 1
    margen = (y1 - y0) * 0.1
    y0, y1 = y0 - margen, y1 + margen

    def px(x):
        return mi + (x - x0) / (x1 - x0) * (an - mi - md)

    def py(y):
        return ms + (y1 - y) / (y1 - y0) * (al - ms - mb)

    partes = [f'<svg viewBox="0 0 {an} {al}" class="curva" role="img" aria-label="{escape(titulo)}">',
              f'<text x="{mi}" y="16" font-size="13" font-weight="600" fill="#1d1d1f">{escape(titulo)}</text>']
    for k in range(4):
        v = y0 + (y1 - y0) * k / 3
        partes.append(f'<line x1="{mi}" x2="{an - md}" y1="{py(v):.1f}" y2="{py(v):.1f}" stroke="#e5e3dc"/>')
        partes.append(f'<text x="{mi - 6}" y="{py(v) + 4:.1f}" font-size="11" text-anchor="end" fill="#6e6e73">{utils.num_es(v, 1)}</text>')
    partes.append(f'<text x="{an - md}" y="{al - 6}" font-size="11" text-anchor="end" fill="#6e6e73">ciclo · {escape(unidad)}</text>')
    for x in sorted(set(xs)):
        partes.append(f'<text x="{px(x):.1f}" y="{al - mb + 16}" font-size="11" text-anchor="middle" fill="#6e6e73">{int(x)}</text>')
    camino = " ".join(f"{px(x):.1f},{py(y):.1f}" for x, y in puntos)
    partes.append(f'<polyline points="{camino}" fill="none" stroke="{color}" stroke-width="2.5"/>')
    for x, y in puntos:
        partes.append(f'<circle cx="{px(x):.1f}" cy="{py(y):.1f}" r="3.5" fill="{color}"><title>Ciclo {int(x)}: {utils.num_es(y, 2)} {escape(unidad)}</title></circle>')
    partes.append("</svg>")
    return Markup("".join(partes))


def _curvas(registro: list[dict]) -> dict[str, Markup]:
    def serie(etapa: str, clave: str) -> list[tuple[float, float]]:
        out = {}
        for r in registro:
            if r.get("etapa") == etapa and isinstance((r.get("metricas") or {}).get(clave), (int, float)):
                out[r["ciclo"]] = float(r["metricas"][clave])
        return sorted(out.items())

    return {
        "coste": svg_linea(serie("E4", "coste_semanal_eur"), "Coste semanal esperado del mejor calendario", "€"),
        "llegada": svg_linea(serie("E2", "mae_llegada"), "Error medio de llegada (MAE)", "min", "#1f5f8b"),
        "cajas": svg_linea(serie("E3", "mae_cajas"), "Error medio de cajas por pedido (MAE)", "cajas", "#2e7d4f"),
    }


def _mapa_calendario(session: Session, campeon: dict, aspirante: dict | None) -> list[dict]:
    rdc = planes.ruta_de_clientes(session)
    nombres = {c.codigo: c.nombre for c in session.scalars(select(Cliente))}
    filas = []
    for c in sorted(campeon, key=lambda x: (rdc.get(x, ""), x)):
        a = set((aspirante or campeon).get(c, []))
        k = set(campeon.get(c, []))
        celdas = []
        for d in range(5):
            if d in a and d in k:
                celdas.append("ambos")
            elif d in k:
                celdas.append("quitado")
            elif d in a:
                celdas.append("nuevo")
            else:
                celdas.append("")
        filas.append({"cliente": c, "nombre": nombres.get(c, c), "ruta": rdc.get(c, ""), "celdas": celdas, "cambia": a != k})
    return filas


@router.get("/motor")
def motor(request: Request, user: Usuario = Depends(auth.require_route("/motor")), session: Session = Depends(get_session)):
    versiones_ = session.scalars(select(VersionMotor).order_by(VersionMotor.id.desc())).all()
    campeon = next((v for v in versiones_ if v.estado == "campeon"), None)
    aspirante = next((v for v in versiones_ if v.estado == "aspirante"), None)
    cal_campeon = versiones.calendario_bd(session)
    cal_aspirante = versiones.calendario_de(aspirante) if aspirante else None
    registro = loop.leer_registro()
    ultimo = registro[-1] if registro else None
    filas = _mapa_calendario(session, cal_campeon, cal_aspirante)
    return render(
        request,
        "interno/motor.html",
        estado=loop.estado_entrenador(),
        ultimo=ultimo,
        ciclos=max((r.get("ciclo", 0) for r in registro), default=0),
        curvas=_curvas(registro),
        versiones=versiones_,
        campeon=campeon,
        aspirante=aspirante,
        metricas=(aspirante.metricas_json or {}) if aspirante else {},
        filas=filas,
        cambios=sum(1 for f in filas if f["cambia"]),
        dias=DIAS,
        que_aprende=QUE_APRENDE,
        mensaje_ok=request.query_params.get("ok"),
        mensaje_error=request.query_params.get("error"),
    )


@router.post("/motor/{version_id}/promover")
def promover(version_id: int, confirmacion: str = Form(""), user: Usuario = Depends(auth.require_route("/motor")), session: Session = Depends(get_session)):
    # v4 (11.17): promover exige ver el panel de recomendación y escribir PROMOVER
    if confirmacion.strip() != "PROMOVER":
        return RedirectResponse("/motor?error=Para promover escribe PROMOVER en la casilla de confirmación#promocion", status_code=303)
    r = versiones.promover(session, version_id, user.usuario)
    session.commit()
    return RedirectResponse(f"/motor?ok=Aspirante promovido por {user.nombre}: {r['clientes_cambiados']} clientes cambian de día", status_code=303)


@router.post("/motor/{version_id}/restaurar")
def restaurar(version_id: int, user: Usuario = Depends(auth.require_route("/motor")), session: Session = Depends(get_session)):
    r = versiones.restaurar(session, version_id, user.usuario)
    session.commit()
    return RedirectResponse(f"/motor?ok=Versión restaurada: {r['clientes_cambiados']} clientes cambian de día", status_code=303)


# ---------------------------------------------------------------------------
# Validación con Google Routes (6.5)
# ---------------------------------------------------------------------------


def _clientes_reales() -> bool:
    return os.environ.get("BARRICAS_CLIENTES_REALES", "0") == "1"


@router.get("/motor/validar")
def validar(request: Request, user: Usuario = Depends(auth.require_route("/motor/validar")), session: Session = Depends(get_session)):
    plan = session.scalar(select(PlanV3).where(PlanV3.estado != "cerrado").order_by(PlanV3.fecha.desc(), PlanV3.id.desc()))
    return render(request, "interno/motor_validar.html", con_clave=bool(config.settings.google_maps_key), plan=plan, reales=_clientes_reales(), resultado=None)


@router.post("/motor/validar")
def validar_post(
    request: Request,
    plan_id: int = Form(...),
    confirmo: str = Form(""),
    user: Usuario = Depends(auth.require_route("/motor/validar")),
    session: Session = Depends(get_session),
):
    if not config.settings.google_maps_key:
        raise HTTPException(409, "Sin clave de Google: la página explica cómo activarla.")
    if _clientes_reales() and confirmo != "si":
        raise HTTPException(422, "Marca «Confirmo el envío de coordenadas de clientes a Google».")
    from ..geo.providers import GoogleRoutesProvider

    p = session.get(PlanV3, plan_id)
    if p is None:
        raise HTTPException(404)
    out = planes.leer_out(p)
    prov = GoogleRoutesProvider()
    coords = {"ALG": tuple(out.algete), **{pp.cliente: (pp.lat, pp.lon) for pp in out.paradas}}
    filas = []
    for t in out.tramos[:20]:
        if t.desde not in coords or t.hasta not in coords:
            continue
        salida = datetime.combine(utils.siguiente_laborable(config.today()), utils.parse_hhmm(t.salida))
        g = prov.leg_minutes(coords[t.desde], coords[t.hasta], salida)
        filas.append({"tramo": f"{t.desde} → {t.hasta}", "salida": t.salida, "nuestro": t.minutos, "google": round(g, 1), "error": round(t.minutos - g, 1)})
    error = round(sum(abs(f["error"]) for f in filas) / len(filas), 2) if filas else None
    return render(request, "interno/motor_validar.html", con_clave=True, plan=p, reales=_clientes_reales(), resultado={"filas": filas, "error_medio": error})
