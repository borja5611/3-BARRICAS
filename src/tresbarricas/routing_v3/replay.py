"""Replay de ruta tipo Strava (v4, sección 6.1): contrato JSON `version: 1`.

- Geometría por calles de cada tramo (la que guarda el plan, calculada con el grafo OSM de la v3).
- El instante de cada punto reparte la duración del tramo entre sus segmentos según la velocidad relativa
  del perfil de tráfico del campeón en la franja de 15 min (los `factores` del tramo): un segmento con
  factor 0,5 tarda el doble por metro que uno con factor 1.
- En cada parada hay dos puntos en la misma posición (llegada y fin de servicio) para que el marcador se pare.
- Douglas-Peucker (3 m) si hay más de 6.000 puntos, sin tocar los puntos de parada.
- Tramo sin geometría → línea recta y `calidad.geometria = "aproximada"`.
- `t` (segundos desde la salida) y `d_m` (metros acumulados) estrictamente no decrecientes.
- Si el plan termina en el almacén, incluye el tramo de vuelta a Algete.
"""

from __future__ import annotations

import math

from sqlalchemy.orm import Session

from .. import utils
from ..models import Cliente, NodoCliente, PlanV3, Zona
from .schemas import PlanV3Out

MAX_PUNTOS = 6000
TOLERANCIA_M = 3.0


def _dist_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _hhmm_a_min(h: str) -> float:
    return float(utils.hhmm_to_min(h))


def _direcciones(session: Session, out: PlanV3Out) -> dict[str, str]:
    """Calle de cada cliente según el grafo (si está cargado o se puede cargar); vacío si no."""
    out_d: dict[str, str] = {}
    try:
        from ..geo import grafo as grafo_mod
        from ..world_v3 import _nombre_calle
        from .planes import _indice_osm

        g = grafo_mod.cargar(grafo_mod.directorio())
        for p in out.paradas:
            nc = session.get(NodoCliente, p.cliente)
            if nc is None:
                continue
            idx = _indice_osm(g, nc.nodo_osm)
            if idx is not None:
                out_d[p.cliente] = _nombre_calle(g, idx)
    except Exception:  # noqa: BLE001 - sin grafo, sin dirección
        pass
    return out_d


def _douglas_peucker(puntos: list[dict], fijos: set[int], tol: float) -> list[dict]:
    """Simplifica en metros (proyección local equirectangular) respetando los índices fijos."""
    if len(puntos) < 3:
        return puntos
    lat0 = math.radians(puntos[0]["lat"])
    xy = [((p["lon"]) * 111320.0 * math.cos(lat0), p["lat"] * 110540.0) for p in puntos]
    conservar = [False] * len(puntos)
    conservar[0] = conservar[-1] = True
    for i in fijos:
        conservar[i] = True
    # Simplifica cada tramo entre puntos fijos de forma iterativa
    cortes = sorted({0, len(puntos) - 1, *fijos})
    for a, b in zip(cortes, cortes[1:], strict=False):
        pila = [(a, b)]
        while pila:
            i, j = pila.pop()
            if j <= i + 1:
                continue
            (x1, y1), (x2, y2) = xy[i], xy[j]
            dx, dy = x2 - x1, y2 - y1
            norma = math.hypot(dx, dy) or 1e-9
            mejor, k_mejor = -1.0, -1
            for k in range(i + 1, j):
                x0, y0 = xy[k]
                d = abs(dy * x0 - dx * y0 + x2 * y1 - y2 * x1) / norma
                if d > mejor:
                    mejor, k_mejor = d, k
            if mejor > tol:
                conservar[k_mejor] = True
                pila += [(i, k_mejor), (k_mejor, j)]
    return [p for p, c in zip(puntos, conservar, strict=True) if c]


def construir(session: Session, plan: PlanV3, out: PlanV3Out | None = None) -> dict:
    from .planes import leer_out

    out = out or leer_out(plan)
    salida_min = _hhmm_a_min(out.salida)
    aproximada = False
    trazado: list[dict] = []
    fijos: set[int] = set()
    d_acum = 0.0
    alg = out.algete or [40.5970, -3.4970]
    pos = (alg[0], alg[1])

    def añadir(t_s: float, lat: float, lon: float, v: float, fijo: bool = False) -> None:
        nonlocal d_acum, pos
        if trazado:
            d_acum += _dist_m(pos[0], pos[1], lat, lon)
            t_s = max(t_s, trazado[-1]["t"])
        trazado.append({"t": round(t_s, 1), "lat": round(lat, 6), "lon": round(lon, 6), "v_kmh": round(max(0.0, v), 1), "d_m": round(d_acum, 1)})
        pos = (lat, lon)
        if fijo:
            fijos.add(len(trazado) - 1)

    añadir(0.0, alg[0], alg[1], 0.0, fijo=True)
    paradas_por_cliente = {p.cliente: p for p in out.paradas}
    for tr in out.tramos:
        t0 = (_hhmm_a_min(tr.salida) - salida_min) * 60.0
        dur = max(1.0, tr.minutos * 60.0)
        destino = paradas_por_cliente.get(tr.hasta)
        if destino is not None:
            fin_lat, fin_lon = destino.lat, destino.lon
        elif out.fin_punto and tr.hasta not in ("ALG",):
            fin_lat, fin_lon = out.fin_punto[0], out.fin_punto[1]
        else:
            fin_lat, fin_lon = alg[0], alg[1]
        coords = [(c[1], c[0]) for c in (tr.coords or [])]
        if len(coords) < 2:
            aproximada = True
            coords = [pos, (fin_lat, fin_lon)]
            factores = [1.0]
        else:
            factores = list(tr.factores or [])
        # Pausa en la posición actual hasta la salida del tramo (fin de servicio de la parada anterior)
        if trazado and t0 > trazado[-1]["t"]:
            añadir(t0, pos[0], pos[1], 0.0, fijo=True)
        t0 = trazado[-1]["t"] if trazado else t0
        if destino is not None:
            # Las horas del plan van en HH:MM: se ancla el tramo para llegar justo a la hora de la parada
            llegada_obj = (destino.llegada_min - salida_min) * 60.0
            if llegada_obj > t0 + 1:
                dur = llegada_obj - t0
        segs = []
        for k in range(1, len(coords)):
            lng = _dist_m(coords[k - 1][0], coords[k - 1][1], coords[k][0], coords[k][1])
            f = factores[k - 1] if k - 1 < len(factores) else (factores[-1] if factores else 1.0)
            segs.append((lng, max(0.05, float(f))))
        peso = sum(lng / f for lng, f in segs) or 1.0
        t = t0
        if _dist_m(pos[0], pos[1], coords[0][0], coords[0][1]) > 1:
            añadir(t, coords[0][0], coords[0][1], 0.0)
        for k, (lng, f) in enumerate(segs, start=1):
            dt = dur * (lng / f) / peso
            v = (lng / dt * 3.6) if dt > 0 else 0.0
            t += dt
            añadir(t, coords[k][0], coords[k][1], v)
        if destino is not None:
            llegada_s = (destino.llegada_min - salida_min) * 60.0
            añadir(max(llegada_s, t), destino.lat, destino.lon, 0.0, fijo=True)
            fin_s = (_hhmm_a_min(destino.salida) - salida_min) * 60.0
            añadir(fin_s, destino.lat, destino.lon, 0.0, fijo=True)
        else:
            añadir(t, fin_lat, fin_lon, 0.0, fijo=True)
    if len(trazado) > MAX_PUNTOS:
        trazado = _douglas_peucker(trazado, fijos, TOLERANCIA_M)

    clientes = {c.codigo: c for c in session.query(Cliente).filter(Cliente.codigo.in_([p.cliente for p in out.paradas]))}
    zonas = {z.codigo: z.nombre for z in session.query(Zona)}
    calles = _direcciones(session, out)
    paradas = []
    for p in out.paradas:
        c = clientes.get(p.cliente)
        ini, _, fin = (p.ventana or "-").replace("–", "-").replace("—", "-").partition("-")
        llegada_s = round((p.llegada_min - salida_min) * 60.0, 1)
        paradas.append({
            "n": p.orden, "id": p.cliente, "cliente": p.nombre,
            "direccion": calles.get(p.cliente, ""),
            "municipio": (zonas.get(c.zona_codigo, "") if c else "").replace("Madrid · ", "Madrid, "),
            "lat": round(p.lat, 6), "lon": round(p.lon, 6),
            "t_llegada": llegada_s, "t_fin": round((_hhmm_a_min(p.salida) - salida_min) * 60.0, 1),
            "cajas": p.cajas, "ventana": [ini.strip(), fin.strip()], "espera_s": round(p.espera_min * 60.0, 1), "zbe": bool(p.zbe),
            "llegada": p.llegada, "salida": p.salida, "estado_ventana": p.estado_ventana,
        })
    k = out.kpis
    perfil = out.perfil_trafico or ""
    return {
        "version": 1,
        "plan": {"id": plan.id, "fecha": out.fecha, "ruta": out.ruta, "vehiculo": out.vehiculo, "salida": out.salida,
                 "fin_estimado": k.fin, "fin_en": out.fin_tipo},
        "resumen": {
            "km": k.km, "min_conduccion": round(k.horas_conduccion * 60, 1),
            "min_servicio": round(sum(p.minutos_servicio for p in out.paradas), 1),
            "min_aparcar": round(sum(p.minutos_aparcar for p in out.paradas), 1),
            "min_espera": round(k.minutos_espera, 1), "cajas": k.cajas, "paradas": k.paradas,
        },
        "trazado": trazado,
        "paradas": paradas,
        "calidad": {"geometria": "aproximada" if aproximada else "calles", "trafico": "madrid" if "madrid" in perfil else "base", "perfil": perfil},
    }


def comparacion_habitual(session: Session, plan: PlanV3, out: PlanV3Out | None = None) -> dict | None:
    """Frente al orden habitual del conductor del mismo día (si está registrado). En la demo es simulado."""
    try:
        from . import comparar, optimizer, planes
        from .planes import leer_out

        oh = comparar.orden_habitual(session, plan.fecha, plan.ruta_codigo)
        if oh is None:
            return None
        out = out or leer_out(plan)
        ctx = planes.contexto(session)
        pedidos = comparar.pedidos_fecha(session, plan.fecha, plan.ruta_codigo)
        cfg = planes.config_ruta(session, plan.fecha, plan.ruta_codigo, ctx, segundos=1.0)
        paradas = planes.paradas_ruta(session, plan.fecha, plan.ruta_codigo, ctx, pedidos=pedidos)
        cond = optimizer.evaluar_orden(paradas, cfg, planes.router_para(ctx, plan.fecha), oh.secuencia_json, ctx.perfil.version, ctx.correccion)
        return {
            "km": cond.kpis.km, "min": round(cond.kpis.horas_totales * 60), "fin": cond.kpis.fin,
            "dif_km": round(cond.kpis.km - out.kpis.km, 1), "dif_min": round((cond.kpis.horas_totales - out.kpis.horas_totales) * 60),
            "simulado": oh.registrado_por == "simulado",
        }
    except Exception:  # noqa: BLE001 - la comparación es un dato secundario
        return None
