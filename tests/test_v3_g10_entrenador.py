"""G10 · Entrenador y /motor (11): un ciclo corto en el mini-mundo, descubre el sesgo oculto y no promueve solo."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import select

from tresbarricas import config, db, world_v3
from tresbarricas.models import ClienteDia, VersionMotor
from tresbarricas.routing_v3 import planes
from tresbarricas.traffic import leg_learning
from tresbarricas.trainer import etapas, loop, versiones


def test_un_ciclo_corto_no_promueve_solo(mundo_entreno):
    antes = mundo_entreno.scalar(select(VersionMotor).where(VersionMotor.estado == "campeon"))
    mundo_entreno.close()
    r = loop.entrenar(0.05, cfg=etapas.ConfigEntreno.prueba(), red=False, max_ciclos=1, nucleos=1)
    assert r["ciclos"] == 1
    registro = loop.leer_registro()
    etapas_ciclo = [x["etapa"] for x in registro if x["ciclo"] == registro[-1]["ciclo"]]
    assert etapas_ciclo == ["E1", "E2", "E3", "E4", "E5", "E6"]
    assert all({"ciclo", "etapa", "inicio", "fin", "metricas"} <= set(x) for x in registro)
    cp = loop.ultimo_checkpoint()
    for f in ["estado.json", "metricas.json", "calendario.json", "demanda.joblib"]:
        assert (cp / f).exists(), f
    # v4 (11.8): la corrección solo se guarda si mejora a «sin corrección» con intervalo > 0
    e2 = [x for x in registro if x["etapa"] == "E2"][-1]["metricas"]
    assert (cp / "correccion.joblib").exists() == bool(e2.get("adoptada"))
    assert not loop.ruta_bloqueo().exists()  # el bloqueo se libera al terminar
    s = db.new_session()
    campeones = s.scalars(select(VersionMotor).where(VersionMotor.estado == "campeon")).all()
    assert [v.id for v in campeones] == [antes.id]  # nunca se promueve solo
    for v in s.scalars(select(VersionMotor).where(VersionMotor.id != antes.id)):
        assert v.estado == "aspirante" and v.promovida_por is None
    s.close()


def test_reanudar_continua_el_ciclo(mundo_entreno):
    mundo_entreno.close()
    loop.entrenar(0.05, cfg=etapas.ConfigEntreno.prueba(), red=False, max_ciclos=1, nucleos=1)
    n = json.loads((loop.ultimo_checkpoint() / "estado.json").read_text(encoding="utf-8"))["ciclo"]
    loop.entrenar(0.05, reanudar=True, cfg=etapas.ConfigEntreno.prueba(), red=False, max_ciclos=1, nucleos=1)
    assert json.loads((loop.ultimo_checkpoint() / "estado.json").read_text(encoding="utf-8"))["ciclo"] == n + 1


def test_e2_descubre_el_sesgo_oculto(mundo_entreno):
    """11.5: A0 a las 08:00–09:30 un 25 % más lento; A3 un 10 % más rápido."""
    g = planes.contexto(mundo_entreno).g
    d = leg_learning.datos(mundo_entreno, g)
    corr = leg_learning.entrenar(d)
    assert corr is not None and corr.n_tramos >= 200
    f = corr.factor(d.X)
    a0_manana = (d.X[:, 3] == 0) & (d.X[:, 0] >= 32) & (d.X[:, 0] < 38)
    a3 = d.X[:, 3] == 3
    assert f[a0_manana].mean() > 1.12
    assert 0.85 <= f[a3].mean() <= 0.95
    assert 0.95 <= f[~a0_manana & ~a3].mean() <= 1.05
    assert corr.mae_llegada_corregido < corr.mae_llegada_defecto


def test_e2_alcanza_el_techo_del_oraculo_con_la_historia_del_mapa_real(tmp_path, monkeypatch):
    """Con la historia de 26 semanas del mapa real (si está en este equipo).

    11.5 pide que el MAE de llegada baje ≥ 20 %, pero con ruido σ = 0,15 ni un oráculo que conozca el sesgo
    exacto llega siempre a ese 20 % (11–23 % según el periodo). Se comprueba que el modelo mejora al perfil por
    defecto y llega al techo del oráculo en los mismos días de validación.
    """
    base_real = config.PROJECT_ROOT / "data" / "tresbarricas_v3.sqlite3"
    grafo_real = config.PROJECT_ROOT / "data" / "osm" / "grafo"
    if not base_real.exists() or not (grafo_real / "aristas.npz").exists():
        pytest.skip("Sin mapa real ni mundo v3 generado (python tasks.py datos-mapa y demo-v3)")
    copia = tmp_path / "real.sqlite3"
    shutil.copyfile(base_real, copia)
    monkeypatch.setenv("BARRICAS_GRAFO_DIR", str(grafo_real))
    db.configure(f"sqlite:///{copia.as_posix()}")
    s = db.new_session()
    try:
        from tresbarricas.geo import grafo

        d = leg_learning.datos(s, grafo.cargar(grafo_real))
        if len(d.y) < 2000:
            pytest.skip("La base real no tiene la historia completa")
        reservadas = etapas.semanas_reservadas(etapas.dias_historia(s), 4)
        corr = leg_learning.entrenar(d, excluir=reservadas)
        fechas = sorted({f for f in d.fecha if f not in reservadas})
        val = np.array([f >= fechas[-10] and f not in reservadas for f in d.fecha])
        grupos = [g for g, v in zip(d.grupo, val, strict=True) if v]
        X = d.X[val]
        sesgo = np.array([world_v3.sesgo_oculto(int(x[3]), int(x[0])) for x in X])
        defecto = leg_learning.mae_llegada(d.previsto[val], d.real[val], grupos)
        oraculo = leg_learning.mae_llegada(d.previsto[val] * sesgo, d.real[val], grupos)
        assert corr.mae_llegada_corregido < defecto * 0.95
        assert corr.mae_llegada_corregido <= oraculo * 1.05
    finally:
        s.close()
        db.get_engine().dispose()


def test_pantalla_motor_y_promocion_manual(mundo_login, mundo):
    c = mundo_login("gerencia")
    r = c.get("/motor")
    assert r.status_code == 200
    # v4 (H10): gráficas por tiempo con coste operativo y error de llegada con el perfil de producción
    for t in ["Qué aprende y qué no", "Un optimizador exacto/heurístico es mejor que una red neuronal para 10–15 paradas", "Coste operativo del mejor calendario", "Error de llegada", "Calendario: clientes × días"]:
        assert t in r.text, t
    assert mundo_login("almacen").get("/motor").status_code == 403
    # Aspirante con un cliente que cambia de día
    cal = versiones.calendario_bd(mundo)
    cliente = sorted(cal)[0]
    nuevo = {**cal, cliente: [(cal[cliente][0] + 1) % 5] + cal[cliente][1:]}
    ruta = Path(config.settings.motor_dir) / "prueba_calendario.json"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(nuevo), encoding="utf-8")
    campeon = mundo.scalar(select(VersionMotor).where(VersionMotor.estado == "campeon"))
    asp = VersionMotor(nombre="motor-20261130-1200", creada_en=campeon.creada_en, estado="aspirante", componentes_json={"calendario": str(ruta), "segundos_optimizacion": 10}, metricas_json={"campeon": {"km_semana": 800}, "aspirante": {"km_semana": 780}, "mejora_coste_pct": 2.5})
    mundo.add(asp)
    mundo.commit()
    c = mundo_login("gerencia")
    assert "Promover aspirante" in c.get("/motor").text
    # v4 (11.17): sin escribir PROMOVER no se promueve
    r = c.post(f"/motor/{asp.id}/promover", follow_redirects=True)
    assert "escribe PROMOVER" in r.text
    r = c.post(f"/motor/{asp.id}/promover", data={"confirmacion": "PROMOVER"}, follow_redirects=True)
    assert "Aspirante promovido" in r.text and "1 clientes cambian de día" in r.text
    mundo.expire_all()
    assert mundo.get(VersionMotor, asp.id).estado == "campeon" and mundo.get(VersionMotor, asp.id).promovida_por == "gerencia"
    assert mundo.get(VersionMotor, campeon.id).estado == "retirado"
    dias = sorted(cd.dia_semana for cd in mundo.scalars(select(ClienteDia).where(ClienteDia.cliente_codigo == cliente)))
    assert dias == sorted(nuevo[cliente])
    assert {cd.origen for cd in mundo.scalars(select(ClienteDia).where(ClienteDia.cliente_codigo == cliente))} == {"motor"}
    # Restaurar la versión anterior devuelve el calendario de entonces
    r = c.post(f"/motor/{campeon.id}/restaurar", follow_redirects=True)
    assert "Versión restaurada" in r.text
    mundo.expire_all()
    assert sorted(cd.dia_semana for cd in mundo.scalars(select(ClienteDia).where(ClienteDia.cliente_codigo == cliente))) == sorted(cal[cliente])
    assert c.post(f"/motor/{campeon.id}/promover", data={"confirmacion": "PROMOVER"}).status_code == 409  # ya es campeón (y no es aspirante)


def test_validar_sin_clave_explica_como_activarla(mundo_login):
    r = mundo_login("gerencia").get("/motor/validar")
    assert r.status_code == 200 and "BARRICAS_GOOGLE_MAPS_KEY" in r.text and "Sin clave no sale ningún dato" in r.text
    assert mundo_login("gerencia").post("/motor/validar", data={"plan_id": 1}).status_code == 409
    _ = np
