"""H13 · Integración, demostración y cierre (v4, sección 15)."""

from __future__ import annotations

import re
from datetime import date

from sqlalchemy import select

from tresbarricas import demo_v4
from tresbarricas.config import DOCS_DIR, PROJECT_ROOT
from tresbarricas.models import EnlaceConductor, ParadaV3, PlanV3, PosicionGps
from tresbarricas.routing_v3 import vivo

HOY = date(2026, 12, 1)


def test_demo_v4_prepara_sin_borrar_y_es_repetible(mundo):
    antes = mundo.query(PlanV3).count()
    r = demo_v4.preparar(mundo, HOY)
    mundo.commit()
    plan = mundo.get(PlanV3, r["plan_norte"])
    assert plan.fecha == HOY and plan.ruta_codigo == "NORTE" and plan.estado == "en_curso" and plan.salida_real_ts is not None
    assert mundo.scalar(select(EnlaceConductor).where(EnlaceConductor.plan_id == plan.id)) is not None
    hechas = [p for p in mundo.scalars(select(ParadaV3).where(ParadaV3.plan_id == plan.id)) if p.estado == "entregada"]
    assert len(hechas) == 3
    pos = mundo.scalars(select(PosicionGps).where(PosicionGps.plan_id == plan.id)).all()
    assert pos and all(p.simulada for p in pos)
    assert (pos[-1].ts - pos[0].ts).total_seconds() == 2 * 3600
    e = vivo.estado_ruta(mundo, plan)
    assert e["gps_simulado"] and e["paradas_hechas"] == 3
    assert mundo.query(PlanV3).count() >= antes
    # Segunda vez: no duplica nada
    n_pos = len(pos)
    r2 = demo_v4.preparar(mundo, HOY)
    mundo.commit()
    assert r2["plan_norte"] == plan.id and r2["entregas_ejemplo"] == 3
    assert mundo.query(PosicionGps).filter_by(plan_id=plan.id).count() == n_pos


def test_guion_y_documentacion():
    guion = (DOCS_DIR / "GUION_DEMO_v4.md").read_text(encoding="utf-8")
    pasos = re.findall(r"^(\d+)\. \*\*", guion, flags=re.M)
    assert pasos == [str(k) for k in range(1, 11)]
    for t in ("/login", "Planificador", "QR", "Replay", "En vivo", "Carga", "/motor", "No tienes acceso"):
        assert t in guion, t
    claude = (PROJECT_ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "PROMPT_3-BARRICAS_v4_PANEL_Y_REPLAY.md" in claude and "entrenamiento en marcha" in claude
    guia = (DOCS_DIR / "GUIA_APP_Y_MOTOR.md").read_text(encoding="utf-8")
    for t in ("Anexo v4", "servir", "tunel", "visor-exportar", "regenerar-tramos-sinteticos", "--hasta-estancar", "Cómo leer `/motor`"):
        assert t in guia, t
    mapa = (DOCS_DIR / "MAPA_CODIGO_v2.md").read_text(encoding="utf-8")
    assert "Añadido en la v4" in mapa and "routing_v3/replay.py" in mapa
    leeme = (DOCS_DIR / "LEEME.md").read_text(encoding="utf-8")
    assert "GUION_DEMO_v4.md" in leeme and "CHECKLIST_RESPONSIVE.md" in leeme
