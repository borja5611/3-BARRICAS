"""Seguimiento GPS y rutas en vivo (v4, sección 9).

Finalidad única: (1) hora estimada de llegada en vivo para la oficina y para avisar a clientes y (2) aprender
tiempos de tramo agregados. **Prohibido** evaluar, puntuar, comparar o sancionar a conductores: aquí no hay
nada por persona; todo va por plan, ruta y vehículo.

- Posiciones por lotes; se descartan las de precisión peor de 100 m. Solo con `gps_habilitado=1`, antes de
  `gps_hora_corte` (16:30) y mientras la ruta no ha terminado.
- Hora estimada recalculada desde la última posición real (o la última marca de entrega si no hay GPS) con la
  matriz por calles y el perfil de tráfico de la franja, más aparcar y descargar en cada parada pendiente.
- Avisos: retraso previsto de más de `retraso_aviso_min`, sin posición desde hace `sin_posicion_aviso_min`,
  ventana horaria en riesgo.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, config, utils
from ..models import Cliente, ParadaV3, PlanV3, PosicionGps, RutaPlantilla
from . import planes

PRECISION_MAX_M = 100.0
FINALES = ("entregada", "parcial", "no_entregada")


class GpsNoPermitido(Exception):
    pass


def gps_habilitado(session: Session) -> bool:
    return utils.param(session, "gps_habilitado", "1") == "1"


def hora_corte(session: Session) -> str:
    return utils.param(session, "gps_hora_corte", "16:30") or "16:30"


def _ts(plan: PlanV3, valor) -> datetime:
    from .ejecucion import hora_cliente

    return hora_cliente(plan, str(valor) if valor else None)


def ruta_terminada(plan: PlanV3) -> bool:
    return bool(plan.paradas) and all(p.estado in FINALES for p in plan.paradas)


def registrar_posiciones(session: Session, plan: PlanV3, lote: list[dict]) -> dict:
    if not gps_habilitado(session):
        raise GpsNoPermitido("El envío de la ubicación está desactivado en Ajustes.")
    if plan.estado == "borrador":
        raise GpsNoPermitido("El plan aún no está aprobado.")
    if ruta_terminada(plan):
        raise GpsNoPermitido("La ruta ya ha terminado: se deja de compartir la ubicación.")
    corte = utils.hhmm_to_min(hora_corte(session))
    aceptadas = descartadas = 0
    for x in lote[:500]:
        try:
            lat, lon = float(x["lat"]), float(x["lon"])
            prec = float(x.get("precision") or x.get("precision_m") or 0)
        except (KeyError, TypeError, ValueError):
            descartadas += 1
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or prec > PRECISION_MAX_M:
            descartadas += 1
            continue
        ts = _ts(plan, x.get("ts"))
        if ts.hour * 60 + ts.minute >= corte:
            descartadas += 1
            continue
        v = x.get("velocidad")
        session.add(PosicionGps(plan_id=plan.id, ts=ts, lat=lat, lon=lon, precision_m=prec or None,
                                velocidad_kmh=float(v) * (3.6 if x.get("velocidad_ms") else 1.0) if v is not None else None,
                                rumbo=float(x["rumbo"]) if x.get("rumbo") is not None else None))
        aceptadas += 1
    if aceptadas and plan.estado == "aprobado":
        plan.estado = "en_curso"
    session.flush()
    return {"aceptadas": aceptadas, "descartadas": descartadas}


def posiciones(session: Session, plan: PlanV3) -> list[PosicionGps]:
    return list(session.scalars(select(PosicionGps).where(PosicionGps.plan_id == plan.id).order_by(PosicionGps.ts)))


def _minutos(dt: datetime) -> float:
    return dt.hour * 60 + dt.minute + dt.second / 60


def eta_desde(session: Session, plan: PlanV3, origen: tuple[float, float], instante: datetime, pendientes: list[ParadaV3]) -> list[float]:
    """Minutos del día estimados de llegada a cada parada pendiente, en orden, desde una posición real."""
    if not pendientes:
        return []
    out = planes.leer_out(plan)
    coords = {p.cliente: (p.lat, p.lon) for p in out.paradas}
    try:
        from ..geo import snap
        from ..traffic import perfil as perfiles

        ctx = planes.contexto(session)
        router = planes.router_para(ctx, plan.fecha)
        nodos = [snap.ajustar(ctx.g, *origen).nodo] + [snap.ajustar(ctx.g, *coords[p.cliente_codigo]).nodo for p in pendientes]
        franja = perfiles.franja_de_minuto(int(_minutos(instante)))
        m = router.matriz(nodos, franja)
        seg = m.segundos
    except Exception:  # noqa: BLE001 - sin grafo: distancia en línea recta a 30 km/h
        seg = None
    t = _minutos(instante)
    res = []
    previo = 0
    for k, p in enumerate(pendientes, start=1):
        if seg is not None:
            t += float(seg[previo, k]) / 60.0
        else:
            from ..geo.build_graph import haversine_m

            a = origen if previo == 0 else coords[pendientes[previo - 1].cliente_codigo]
            t += haversine_m(a[0], a[1], *coords[p.cliente_codigo]) * 1.35 / 1000 / 30 * 60
        res.append(t)
        t += (p.minutos_aparcar or 0) + (p.minutos_servicio or 0)
        previo = k
    return res


def estado_ruta(session: Session, plan: PlanV3, ahora: datetime | None = None) -> dict:
    ahora = ahora or config.now()
    params = utils.all_params(session)
    umbral_retraso = float(params.get("retraso_aviso_min", 20))
    umbral_sin_pos = float(params.get("sin_posicion_aviso_min", 10))
    paradas = sorted(plan.paradas, key=lambda p: p.orden)
    pend = [p for p in paradas if p.estado not in FINALES]
    hechas = [p for p in paradas if p.estado in FINALES]
    pos = posiciones(session, plan)
    ultima = pos[-1] if pos else None
    if ultima is not None and getattr(ultima, "simulada", False):
        ahora = ultima.ts  # traza simulada de la demo: su reloj es el de la simulación
    rp = session.get(RutaPlantilla, plan.ruta_codigo)
    clientes = {c.codigo: c for c in session.scalars(select(Cliente).where(Cliente.codigo.in_([p.cliente_codigo for p in paradas])))}
    out = planes.leer_out(plan)
    nombres = {p.cliente: p.nombre for p in out.paradas}
    coords = {p.cliente: [p.lat, p.lon] for p in out.paradas}
    # Punto de partida para la hora estimada: última posición GPS o última marca de entrega
    origen, instante, fuente = None, None, "plan"
    if ultima is not None:
        origen, instante, fuente = (ultima.lat, ultima.lon), max(ultima.ts, ahora) if plan.fecha == ahora.date() else ultima.ts, "gps"
    elif hechas:
        h = max(hechas, key=lambda p: p.entregada_ts or datetime.min)
        if h.entregada_ts:
            origen, instante, fuente = tuple(coords[h.cliente_codigo]), h.entregada_ts, "entregas"
    etas = eta_desde(session, plan, origen, instante, pend) if origen else []
    filas, avisos = [], []
    for k, p in enumerate(pend):
        previsto = utils.hhmm_to_min(p.llegada_prevista)
        eta = etas[k] if k < len(etas) else float(previsto)
        retraso = round(eta - previsto)
        c = clientes.get(p.cliente_codigo)
        fin_ventana = utils.hhmm_to_min(c.ventana_fin) if c else 24 * 60
        filas.append({"parada": p.id, "n": p.orden, "cliente": nombres.get(p.cliente_codigo, p.cliente_codigo), "prevista": p.llegada_prevista,
                      "eta": utils.min_to_hhmm(eta), "retraso_min": retraso, "ventana_fin": c.ventana_fin if c else None})
        if fuente != "plan" and retraso > umbral_retraso:
            avisos.append({"tipo": "retraso", "gravedad": "aviso", "parada": p.id, "n": p.orden,
                           "texto": f"Retraso previsto de más de {int(umbral_retraso)} min en la parada {p.orden} ({retraso} min)"})
        if fuente != "plan" and eta > fin_ventana:
            avisos.append({"tipo": "ventana", "gravedad": "error", "parada": p.id, "n": p.orden,
                           "texto": f"Ventana horaria en riesgo en la parada {p.orden}: llegada estimada {utils.min_to_hhmm(eta)}, cierra a las {c.ventana_fin}"})
    hace_s = None
    if ultima is not None:
        hace_s = max(0, int((ahora - ultima.ts).total_seconds()))
        if pend and hace_s > umbral_sin_pos * 60:
            avisos.append({"tipo": "sin_posicion", "gravedad": "aviso", "texto": f"Sin posición desde hace {hace_s // 60} min"})
    estado_txt = {"borrador": "borrador", "aprobado": "aprobado", "en_curso": "en ruta", "cerrado": "terminado"}.get(plan.estado, plan.estado)
    if ruta_terminada(plan):
        estado_txt = "terminado"
    return {
        "plan": plan.id, "ruta": plan.ruta_codigo, "vehiculo": rp.vehiculo_codigo if rp else "", "estado": estado_txt,
        "paradas_hechas": len(hechas), "paradas": len(paradas), "cajas_entregadas": sum(p.cajas_entregadas or 0 for p in hechas),
        "cajas": sum(p.cajas for p in paradas), "siguiente": filas[0] if filas else None, "pendientes": filas,
        "fuente_eta": fuente, "retraso_min": filas[0]["retraso_min"] if (filas and fuente != "plan") else 0,
        "posicion": {"lat": ultima.lat, "lon": ultima.lon, "ts": ultima.ts.strftime("%H:%M:%S"), "hace_s": hace_s} if ultima else None,
        "traza": [[x.lat, x.lon] for x in pos][-3000:],
        "plan_geo": [[c[1], c[0]] for f in (plan.geometria_json or {}).get("features", []) for c in f["geometry"]["coordinates"][:: max(1, len(f["geometry"]["coordinates"]) // 60)]],
        "marcas": [{"n": p.orden, "lat": coords[p.cliente_codigo][0], "lon": coords[p.cliente_codigo][1], "estado": p.estado, "cliente": nombres.get(p.cliente_codigo, "")} for p in paradas],
        "avisos": avisos,
        "replay_real": bool(pos),
        "gps_simulado": any(getattr(x, "simulada", False) for x in pos),
    }


def vivo(session: Session, fecha) -> list[dict]:
    planes_dia = session.scalars(select(PlanV3).where(PlanV3.fecha == fecha, PlanV3.estado != "borrador").order_by(PlanV3.ruta_codigo)).all()
    return [estado_ruta(session, p) for p in planes_dia]


def eta_cliente(session: Session, plan: PlanV3, pv: ParadaV3) -> tuple[str, str] | None:
    """Franja de llegada estimada para el área de clientes (H11), sin exponer posiciones: «entre 10:40 y 11:10»."""
    if pv.estado in FINALES or plan.estado not in ("aprobado", "en_curso"):
        return None
    e = estado_ruta(session, plan)
    for f in e["pendientes"]:
        if f["parada"] == pv.id:
            m = utils.hhmm_to_min(f["eta"])
            return utils.min_to_hhmm(m - 15), utils.min_to_hhmm(m + 15)
    return None


def crear_aviso_retraso(session: Session, plan: PlanV3, parada_id: int, usuario: str) -> bool:
    from ..notify import outbox

    pv = session.get(ParadaV3, parada_id)
    if pv is None or pv.plan_id != plan.id:
        return False
    franja = eta_cliente(session, plan, pv)
    if franja is None:
        return False
    outbox.notificar(session, pv.cliente_codigo, "en_camino", relacion=f"parada_v3:{pv.id}", usuario=usuario, inicio=franja[0], fin=franja[1])
    audit.log(session, usuario, "aviso_retraso", f"parada_v3:{pv.id}", inicio=franja[0], fin=franja[1])
    return True


def replay_real(session: Session, plan: PlanV3) -> dict | None:
    """Replay con la traza GPS (fuente real), mismo contrato que el replay del plan."""
    pos = posiciones(session, plan)
    if len(pos) < 2:
        return None
    from ..geo.build_graph import haversine_m
    from .replay import construir

    base = construir(session, plan)
    t0 = pos[0].ts
    tr, d = [], 0.0
    for k, x in enumerate(pos):
        if k:
            d += haversine_m(pos[k - 1].lat, pos[k - 1].lon, x.lat, x.lon)
        dt = (x.ts - t0).total_seconds()
        if tr and dt < tr[-1]["t"]:
            dt = tr[-1]["t"]
        v = x.velocidad_kmh if x.velocidad_kmh is not None else 0.0
        tr.append({"t": round(dt, 1), "lat": x.lat, "lon": x.lon, "v_kmh": round(v, 1), "d_m": round(d, 1)})
    paradas = []
    for p in base["paradas"]:
        pv = next((q for q in plan.paradas if q.orden == p["n"]), None)
        if pv is not None and pv.llegada_real:
            ll = (pv.llegada_real - t0).total_seconds()
            fin = ((pv.entregada_ts or pv.llegada_real) - t0).total_seconds()
            p = {**p, "t_llegada": max(0.0, ll), "t_fin": max(ll, fin)}
        paradas.append(p)
    return {**base, "plan": {**base["plan"], "salida": t0.strftime("%H:%M")}, "trazado": tr, "paradas": paradas,
            "resumen": {**base["resumen"], "km": round(d / 1000, 1)}, "calidad": {**base["calidad"], "geometria": "gps"}, "fuente": "real",
            "simulado": any(getattr(x, "simulada", False) for x in pos)}


__all__ = ["registrar_posiciones", "estado_ruta", "vivo", "eta_cliente", "crear_aviso_retraso", "replay_real", "GpsNoPermitido", "timedelta"]
