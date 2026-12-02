"""`python tasks.py regenerar-tramos-sinteticos` (v4, 11.9).

Los tramos sintéticos de la v3 se fabricaron sobre el perfil base, así que la simulación castigaba al perfil
de Madrid. Este comando hace antes una copia de seguridad y recalcula **solo** las filas `origen='sintetico'`
con «verdad» = perfil Madrid × sesgo inyectado (interior M-30 de 08:00 a 09:30 ×1,25; fuera de la M-50 ×0,90)
× ruido lognormal σ 0,15 (semilla 20261201). Los tramos de entregas y GPS no se tocan. Es una simulación para
validar el método, no un dato real.
"""

from __future__ import annotations

from datetime import timedelta

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, config, copias, db
from ..models import TramoReal
from ..routing_v3 import planes
from ..traffic import leg_learning
from ..traffic import perfil as perfiles

SEMILLA = 20261201
SIGMA = 0.15


def regenerar(session: Session, perfil: perfiles.Perfil | None = None) -> dict:
    from ..world_v3 import sesgo_oculto

    ctx = planes.contexto(session)
    g = ctx.g
    perfil = perfil or perfiles.perfil_activo()
    nodo = leg_learning.nodos_clientes(session, g)
    filas = [t for t in session.scalars(select(TramoReal).where(TramoReal.origen == "sintetico").order_by(TramoReal.id))
             if t.desde in nodo and t.hasta in nodo]
    if not filas:
        return {"recalculados": 0}
    previstos = leg_learning.previstos_con_perfil(g, perfil, [nodo[t.desde] for t in filas], [t.franja for t in filas])
    rng = np.random.default_rng(SEMILLA)
    ruido = np.exp(rng.normal(0.0, SIGMA, size=len(filas)))
    ref = f"{perfil.version}#{perfiles.huella(perfil)}"
    n = 0
    for t, r in zip(filas, ruido, strict=True):
        seg = float(previstos[(t.franja, nodo[t.desde])][nodo[t.hasta]])
        if not np.isfinite(seg) or seg <= 0:
            continue
        previsto = seg / 60.0
        verdad = previsto * sesgo_oculto(int(g.anillo_nodo[nodo[t.hasta]]), t.franja) * float(r)
        t.minutos_previstos = round(previsto, 3)
        t.minutos_reales = round(verdad, 3)
        t.llegada_real = t.salida_real + timedelta(minutes=verdad)
        t.perfil_ref = ref[:80]
        n += 1
    session.flush()
    return {"recalculados": n, "perfil": perfil.version, "huella": perfiles.huella(perfil), "semilla": SEMILLA}


def main() -> None:
    db.configure(config.settings.db_url)
    copia = copias.copia_base("regenerar-tramos-sinteticos", motor=True)
    print(f"Copia de seguridad: {copia}", flush=True)
    with db.session_scope() as s:
        r = regenerar(s)
        audit.log(s, "sistema", "regenerar_tramos_sinteticos", "tramo_real", **r)
    print(f"Tramos sintéticos recalculados sobre {r.get('perfil')}: {r['recalculados']}. Es una simulación para validar el método.", flush=True)
