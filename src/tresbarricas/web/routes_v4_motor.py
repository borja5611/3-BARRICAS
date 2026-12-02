"""v4 · H10: /motor honesto y comprensible (sección 12). Se monta antes que la pantalla de la v3, que se conserva."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Request
from markupsafe import Markup, escape
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import auth, utils
from ..db import get_session
from ..models import TramoReal, Usuario, VersionMotor
from ..routing_v3 import planes
from ..traffic import perfil as perfiles
from ..trainer import loop, versiones
from .routes_v3_motor import DIAS, _mapa_calendario
from .templating import render

router = APIRouter()
COMANDO = "python tasks.py entrenar --hasta-estancar --horas 24"
UMBRAL_REALES = 200


def _ts(r: dict) -> datetime | None:
    for k in ("ts", "fin", "inicio"):
        try:
            return datetime.fromisoformat(str(r.get(k)))
        except (TypeError, ValueError):
            continue
    return None


def serie(registro: list[dict], etapa: str, clave: str, escala: float = 1.0) -> list[tuple[datetime, float, str]]:
    out = []
    for r in registro:
        v = (r.get("metricas") or {}).get(clave)
        t = _ts(r)
        if r.get("etapa") == etapa and isinstance(v, (int, float)) and t is not None:
            out.append((t, float(v) * escala, str(r.get("sesion") or "v3")))
    return out


def svg_tiempo(series: list[tuple[str, str, list[tuple[datetime, float, str]]]], titulo: str, unidad: str) -> Markup:
    """Gráfica SVG propia con el tiempo en el eje X; una línea vertical separa cada sesión (11.16)."""
    an, al, mi, md, ms, mb = 460, 210, 56, 14, 30, 34
    puntos = [p for _, _, s in series for p in s]
    if not puntos:
        return Markup(f'<svg viewBox="0 0 {an} {al}" class="curva" role="img" aria-label="{escape(titulo)}: sin datos"><text x="{an / 2}" y="{al / 2}" text-anchor="middle" fill="#6e6e73">{escape(titulo)}: aún sin datos</text></svg>')
    t0 = min(p[0] for p in puntos).timestamp()
    t1 = max(p[0] for p in puntos).timestamp()
    if t1 - t0 < 1:
        t1 = t0 + 3600
    y0 = min(p[1] for p in puntos)
    y1 = max(p[1] for p in puntos)
    if y1 - y0 < 1e-9:
        y0, y1 = y0 - 1, y1 + 1
    m = (y1 - y0) * 0.1
    y0, y1 = y0 - m, y1 + m

    def px(t: datetime) -> float:
        return mi + (t.timestamp() - t0) / (t1 - t0) * (an - mi - md)

    def py(v: float) -> float:
        return ms + (y1 - v) / (y1 - y0) * (al - ms - mb)

    p = [f'<svg viewBox="0 0 {an} {al}" class="curva" role="img" aria-label="{escape(titulo)}">',
         f'<text x="{mi}" y="16" font-size="13" font-weight="600" fill="#1d1d1f">{escape(titulo)}</text>']
    for k in range(4):
        v = y0 + (y1 - y0) * k / 3
        p.append(f'<line x1="{mi}" x2="{an - md}" y1="{py(v):.1f}" y2="{py(v):.1f}" stroke="#e5e3dc"/>')
        p.append(f'<text x="{mi - 6}" y="{py(v) + 4:.1f}" font-size="11" text-anchor="end" fill="#6e6e73">{utils.num_es(v, 1)}</text>')
    sesiones: dict[str, datetime] = {}
    for t, _, s in sorted(puntos):
        sesiones.setdefault(s, t)
    for k, (s, t) in enumerate(sorted(sesiones.items(), key=lambda x: x[1])):
        if k:
            p.append(f'<line x1="{px(t):.1f}" x2="{px(t):.1f}" y1="{ms}" y2="{al - mb}" stroke="#999" stroke-dasharray="4 3"><title>Sesión {escape(s)}</title></line>')
    p.append(f'<text x="{mi}" y="{al - 8}" font-size="11" fill="#6e6e73">{datetime.fromtimestamp(t0):%d/%m %H:%M}</text>')
    p.append(f'<text x="{an - md}" y="{al - 8}" font-size="11" text-anchor="end" fill="#6e6e73">{datetime.fromtimestamp(t1):%d/%m %H:%M} · {escape(unidad)}</text>')
    for nombre, color, s in series:
        if not s:
            continue
        for ses in sorted({x[2] for x in s}):
            tramo = sorted(x for x in s if x[2] == ses)
            p.append(f'<polyline points="{" ".join(f"{px(t):.1f},{py(v):.1f}" for t, v, _ in tramo)}" fill="none" stroke="{color}" stroke-width="2.2"/>')
        for t, v, ses in s:
            p.append(f'<circle cx="{px(t):.1f}" cy="{py(v):.1f}" r="3.2" fill="{color}"><title>{escape(nombre)}: {utils.num_es(v, 2)} {escape(unidad)} · {t:%d/%m %H:%M} · sesión {escape(ses)}</title></circle>')
    leyenda_x = mi
    for nombre, color, s in series:
        if s:
            p.append(f'<rect x="{leyenda_x}" y="22" width="10" height="3" fill="{color}"/><text x="{leyenda_x + 14}" y="26" font-size="10" fill="#6e6e73">{escape(nombre)}</text>')
            leyenda_x += 14 + 6 * len(nombre) + 12
    p.append("</svg>")
    return Markup("".join(p))


def semaforo(estado: dict, registro: list[dict], aspirante: VersionMotor | None) -> dict:
    if estado.get("situacion") == "colgado":
        return {"color": "rojo", "texto": f"Algo falla: el entrenamiento no da señales desde hace más de 5 minutos (ciclo {estado.get('ciclo')}, {estado.get('etapa')})."}
    ultimos = [r for r in registro if r.get("etapa") in ("E1", "E2", "E3", "E4", "E5", "E6")][-6:]
    errores = [r for r in ultimos if (r.get("metricas") or {}).get("error")]
    if errores:
        return {"color": "rojo", "texto": f"Algo falla: error en {errores[-1]['etapa']}: {errores[-1]['metricas']['error']}"}
    e4 = [r["metricas"] for r in registro if r.get("etapa") == "E4" and isinstance(r.get("metricas"), dict)][-2:]
    if len(e4) == 2 and all(m.get("recalentado") is not None for m in e4) and any(m.get("recalentado") for m in e4) \
            and all(m.get("aceptados", 1) == 0 for m in e4):
        return {"color": "rojo", "texto": "Algo falla: E4 no acepta ningún candidato en dos ciclos tras recalentar."}
    if aspirante is not None:
        m = aspirante.metricas_json or {}
        iv = m.get("intervalo_coste_pct")
        if iv and (m.get("intervalo_coste") or {}).get("bajo", 0) > 0:
            return {"color": "verde", "texto": f"Hay un aspirante con mejora significativa: −{utils.num_es(iv[0], 1)} % de coste operativo (intervalo de −{utils.num_es(iv[1], 1)} a −{utils.num_es(iv[2], 1)} %)."}
        il = m.get("intervalo_llegada")
        if il and il.get("bajo", 0) > 0:
            return {"color": "verde", "texto": f"Hay un aspirante con mejora significativa del error de llegada: −{utils.num_es(il['media'], 2)} min por ruta-día (intervalo de −{utils.num_es(il['bajo'], 2)} a −{utils.num_es(il['alto'], 2)} min)."}
    if not registro:
        return {"color": "ambar", "texto": f"Todavía no se ha entrenado. Para empezar: {COMANDO}"}
    ultima_mejora = None
    for r in registro:
        if r.get("etapa") == "E6" and (r.get("metricas") or {}).get("aspirante_creado"):
            ultima_mejora = _ts(r)
    desde = ultima_mejora or _ts(registro[0])
    return {"color": "ambar", "texto": f"Funciona, pero sin mejoras significativas desde el {desde:%d/%m/%Y %H:%M}. Con los datos actuales no hay más que aprender."
            if desde else "Funciona, pero sin mejoras significativas. Con los datos actuales no hay más que aprender."}


def comprobaciones(session: Session, aspirante: VersionMotor | None) -> list[dict]:
    if aspirante is None:
        return []
    m = aspirante.metricas_json or {}
    comp = aspirante.componentes_json or {}
    ivc = m.get("intervalo_coste") or {}
    ivl = m.get("intervalo_llegada")
    max_c = int(float(utils.param(session, "max_clientes_cambiados", "12") or 12))
    n_cambios = len(comp.get("clientes_a_llamar") or []) if comp.get("calendario") else 0
    campeon = planes.motor_campeon(session)
    perfil_c = ((campeon.componentes_json or {}).get("perfil_trafico") if campeon else None)
    perfil_a = comp.get("perfil_trafico") or perfil_c
    camp = m.get("campeon") or {}
    asp = m.get("aspirante") or {}
    return [
        {"ok": ivc.get("bajo", 0) > 0, "texto": "Mejora de coste operativo con intervalo del 95 % por encima de cero"},
        {"ok": ivl is None or ivl.get("bajo", 0) > 0 or abs(ivl.get("media", 0)) < 0.05, "texto": "Mejora del error de llegada con intervalo > 0 (o neutra)"},
        {"ok": (asp.get("ventanas_incumplidas") or 0) <= (camp.get("ventanas_incumplidas") or 0), "texto": "Sin más ventanas incumplidas que el campeón"},
        {"ok": n_cambios <= max_c, "texto": f"Clientes a cambiar de día: {n_cambios} (máximo {max_c})"},
        {"ok": perfil_a == perfil_c or bool(comp.get("perfil_justificacion")), "texto": "Perfil de tráfico idéntico al del campeón o nuevo justificado" + ("" if perfil_a == perfil_c else f" (nuevo: {perfil_a})")},
    ]


def datos_tramos(session: Session) -> dict:
    cuenta = dict(session.execute(select(TramoReal.origen, func.count()).group_by(TramoReal.origen)).all())
    entregas, gps = int(cuenta.get("entrega", 0)), int(cuenta.get("gps", 0))
    p = perfiles.perfil_activo()
    meses = sorted(perfiles.dir_trafico().glob("descargas/resumen_*.npz")) if perfiles.dir_trafico().exists() else []
    return {"reales": entregas + gps, "entregas": entregas, "gps": gps, "sinteticos": int(cuenta.get("sintetico", 0)), "umbral": UMBRAL_REALES,
            "perfil": p.version, "huella": perfiles.huella(p), "meses": [m.stem.removeprefix("resumen_") for m in meses]}


@router.get("/motor")
def motor(request: Request, user: Usuario = Depends(auth.require_route("/motor")), session: Session = Depends(get_session)):
    versiones_ = session.scalars(select(VersionMotor).order_by(VersionMotor.id.desc())).all()
    campeon = next((v for v in versiones_ if v.estado == "campeon"), None)
    aspirante = next((v for v in versiones_ if v.estado == "aspirante"), None)
    registro = loop.leer_registro()
    estado = loop.estado_entrenador()
    ultimo_e6 = next((r["metricas"] for r in reversed(registro) if r.get("etapa") == "E6" and isinstance(r.get("metricas"), dict)), None)
    metricas_ref = (aspirante.metricas_json if aspirante else None) or ultimo_e6 or {}
    cal_campeon = versiones.calendario_bd(session)
    cal_aspirante = versiones.calendario_de(aspirante) if aspirante else None
    filas = _mapa_calendario(session, cal_campeon, cal_aspirante)
    checks = comprobaciones(session, aspirante)
    graficas = [
        svg_tiempo([("coste operativo", "#6b1e2e", serie(registro, "E4", "coste_operativo_semanal_eur"))], "Coste operativo del mejor calendario (semanas nuevas)", "€/semana"),
        svg_tiempo([("con el perfil de la app", "#1f5f8b", serie(registro, "E2", "mae_llegada_defecto")),
                    ("con corrección", "#2e7d4f", serie(registro, "E2", "mae_llegada"))], "Error de llegada (perfil de producción)", "min"),
        svg_tiempo([("modelo", "#2e7d4f", serie(registro, "E3", "mae_cajas")), ("regla", "#b7791f", serie(registro, "E3", "regla_mae_cajas"))],
                   "Error de cajas frente a la regla sencilla", "cajas"),
        svg_tiempo([("aceptación", "#5b3d99", serie(registro, "E4", "aceptacion_pct"))], "Aceptación de E4", "%"),
    ]
    return render(
        request, "interno/motor_v4.html",
        estado=estado, comando=COMANDO, semaforo=semaforo(estado, registro, aspirante), campeon=campeon, aspirante=aspirante,
        metricas=metricas_ref, referencias=(metricas_ref or {}).get("referencias"), checks=checks,
        recomendado=bool(checks) and all(c["ok"] for c in checks), graficas=graficas, datos=datos_tramos(session),
        versiones=versiones_, filas=filas, cambios=sum(1 for f in filas if f["cambia"]), dias=DIAS,
        clientes_a_llamar=((aspirante.componentes_json or {}).get("clientes_a_llamar") or []) if aspirante else [],
        demanda_tipo=next((r["metricas"].get("usa") for r in reversed(registro) if r.get("etapa") == "E3" and isinstance(r.get("metricas"), dict) and r["metricas"].get("usa")), None),
        mensaje_ok=request.query_params.get("ok"), mensaje_error=request.query_params.get("error"),
    )
