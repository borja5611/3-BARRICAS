"""`python tasks.py demo-v4` (v4, 15.1). No borra nada y se puede repetir.

1. Si la base v3 existe, la usa; si no, la crea con el mundo v3 (con copia previa si hubiera algo que apartar).
2. Fija «hoy» de la demo en el 01/12/2026 (el día con cartera de pedidos; mañana, el 02/12), salvo que
   `BARRICAS_DEMO_TODAY` ya esté definida.
3. Organiza hoy y mañana, aprueba el plan NORTE de hoy como `almacen` (enlace del conductor, QR y hoja),
   marca su salida, registra 3 entregas de ejemplo y una traza GPS **simulada** de 2 horas (marcada como tal).
4. Arranca el servidor accesible desde la red (`servir`) e imprime el cuadro de accesos.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

DIA_DEMO = "2026-12-01"


def preparar(session: Session, hoy: date | None = None) -> dict:
    from . import config
    from .models import ParadaV3, PosicionGps
    from .routing_v3 import ejecucion, enlaces, organizer, planes, replay

    hoy = hoy or config.today()
    manana = organizer.dia_objetivo() if hoy == config.today() else hoy + timedelta(days=1)
    res: dict = {"hoy": hoy.isoformat(), "manana": manana.isoformat()}
    for f in (hoy, manana):
        if not any(planes.plan_de(session, f, r.codigo) for r in planes.rutas(session)):
            r = organizer.organizar(session, f, "sistema")
            res[f"organizar_{f.isoformat()}"] = {"planes": len(r.planes), "llamar": len(r.llamar), "errores": r.errores}
            session.flush()
    plan = planes.plan_de(session, hoy, "NORTE")
    if plan is None:
        res["aviso"] = "No hay plan NORTE para hoy: sin pedidos confirmados."
        return res
    if plan.estado == "borrador":
        planes.aprobar(session, plan, "almacen")
        session.flush()
    token = enlaces.token_vigente(session, plan)
    res["plan_norte"] = plan.id
    res["enlace_conductor"] = f"/c/{token}" if token else None
    if plan.salida_real_ts is None:
        plan.salida_real_ts = datetime.combine(hoy, datetime.strptime(plan.salida, "%H:%M").time())
        plan.estado = "en_curso"
    # 3 entregas de ejemplo en las primeras paradas, con su hora de llegada (generan tramos reales)
    paradas = sorted(session.scalars(select(ParadaV3).where(ParadaV3.plan_id == plan.id)), key=lambda p: p.orden)[:3]
    hechas = 0
    for pv in paradas:
        if pv.estado in ejecucion.FINALES:
            hechas += 1
            continue
        llegada = datetime.combine(hoy, datetime.strptime(pv.llegada_prevista, "%H:%M").time())
        fin = datetime.combine(hoy, datetime.strptime(pv.salida_prevista, "%H:%M").time())
        ejecucion.marcar(session, plan, pv, "en_curso", llegada.isoformat(), "demo", "token")
        ejecucion.marcar(session, plan, pv, "entregada", fin.isoformat(), "demo", "token")
        hechas += 1
    res["entregas_ejemplo"] = hechas
    # Traza GPS simulada de 2 horas a lo largo del recorrido por calles del plan (marcada como simulada)
    if session.scalar(select(PosicionGps).where(PosicionGps.plan_id == plan.id)) is None:
        r = replay.construir(session, plan)
        salida = datetime.combine(hoy, datetime.strptime(r["plan"]["salida"], "%H:%M").time())
        tr = r["trazado"]
        # Las 2 horas acaban a medio camino de la parada siguiente a las 3 entregas de ejemplo (coherente con ellas)
        ps = r["paradas"]
        if len(ps) > 3:
            fin_traza = int(ps[2]["t_fin"] + 0.5 * (ps[3]["t_llegada"] - ps[2]["t_fin"]))
        else:
            fin_traza = int(min(2 * 3600, tr[-1]["t"]))
        k = 0
        n = 0
        for seg_abs in range(fin_traza - 2 * 3600, fin_traza + 1, 15):
            seg = max(0, seg_abs)  # antes de la salida, la furgoneta espera en la nave
            while k + 1 < len(tr) and tr[k + 1]["t"] <= seg:
                k += 1
            a = tr[k]
            b = tr[min(k + 1, len(tr) - 1)]
            dt = (b["t"] - a["t"]) or 1
            f = min(1.0, max(0.0, (seg - a["t"]) / dt))
            session.add(PosicionGps(plan_id=plan.id, ts=salida + timedelta(seconds=seg_abs), lat=a["lat"] + (b["lat"] - a["lat"]) * f,
                                    lon=a["lon"] + (b["lon"] - a["lon"]) * f, precision_m=12.0, velocidad_kmh=b["v_kmh"] if seg_abs > 0 else 0.0,
                                    simulada=True))
            n += 1
        res["posiciones_gps_simuladas"] = n
    session.flush()
    return res


def main(servir: bool = True) -> dict:
    from . import config, db

    if not os.environ.get("BARRICAS_DEMO_TODAY"):
        os.environ["BARRICAS_DEMO_TODAY"] = DIA_DEMO
        config.reload_settings()
    from .copias import ruta_de_url

    base = ruta_de_url(config.settings.db_url)
    if base is not None and not base.exists():
        from . import world_v3

        print("No hay base v3: se crea el mundo v3 (unos minutos).", flush=True)
        world_v3.main_cli(reset=True, motivo="demo-v4")
    db.configure(config.settings.db_url)
    with db.session_scope() as s:
        res = preparar(s)
    print(f"Demo v4 lista (hoy {res.get('hoy')}): plan NORTE {res.get('plan_norte')}, {res.get('entregas_ejemplo', 0)} entregas de ejemplo, "
          f"traza GPS simulada de 2 h. Enlace del conductor: {res.get('enlace_conductor')}", flush=True)
    print(f"Para volver a arrancar con el mismo día: $env:BARRICAS_DEMO_TODAY = \"{config.settings.demo_today.isoformat()}\"; python tasks.py servir", flush=True)
    if servir:
        from . import red

        red.servir()
    return res
