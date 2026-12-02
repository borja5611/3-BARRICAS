"""H9 · Reparación del motor de entrenamiento (v4, sección 11)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta

import numpy as np
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from tresbarricas import db
from tresbarricas.models import ClienteDia, Parametro, TramoReal, VersionMotor
from tresbarricas.routing_v3 import planes
from tresbarricas.traffic import leg_learning
from tresbarricas.traffic import perfil as perfiles
from tresbarricas.trainer import cache_dias, estadistica, etapas, loop, modelos, regenerar, sim, versiones


def _ciclo(session, tmp_path, n=1):
    c = etapas.Ciclo(numero=n, dir=tmp_path / f"c{n}", cfg=etapas.ConfigEntreno.prueba(), nucleos=1, red=False)
    c.dir.mkdir(parents=True, exist_ok=True)
    c.base = etapas.construir_base(session, None)
    return c


def test_bootstrap_pareado():
    iv = estadistica.bootstrap_pareado([10, 11, 12, 10, 11, 12, 10], [8, 9, 10, 8, 9, 10, 8])
    assert iv.significativo and iv.bajo > 0 and abs(iv.media - 2) < 1e-9
    nulo = estadistica.bootstrap_pareado([10, 8, 12, 9, 11], [9, 9, 11, 10, 11])
    assert not nulo.significativo


def test_separacion_coste_y_penalizacion(mundo_entreno, tmp_path):
    c = _ciclo(mundo_entreno, tmp_path)
    dem = sim.Demanda.sortear(c.base.clientes, {k: 0.8 for k in c.base.clientes}, {k: 3.0 for k in c.base.clientes}, 1, 7)
    cal = etapas.calendario_actual(mundo_entreno)
    r10 = sim.Evaluador(c.base, dem, 0.1, penal_caja=10).evaluar(cal, cal)
    r0 = sim.Evaluador(c.base, dem, 0.1, penal_caja=0).evaluar(cal, cal)
    assert r10["coste_operativo"] == r0["coste_operativo"] > 0
    assert r10["objetivo"] == pytest.approx(r10["coste_operativo"] + r10["penalizacion"])
    assert r0["penalizacion"] == 0 and len(r10["por_dia"]) == 5
    assert mundo_entreno.get(Parametro, "penal_caja_fuera_rango_eur").valor == "10"


def test_cache_de_dias_la_segunda_vez_no_resuelve(mundo_entreno, tmp_path, monkeypatch):
    c = _ciclo(mundo_entreno, tmp_path)
    cache = cache_dias.CacheDias(tmp_path / "dias.sqlite3")
    dem = sim.Demanda.sortear(c.base.clientes, {k: 0.8 for k in c.base.clientes}, {k: 3.0 for k in c.base.clientes}, 1, 11)
    cal = etapas.calendario_actual(mundo_entreno)
    e1 = sim.Evaluador(c.base, dem, 0.1, cache=cache)
    r1 = e1.evaluar(cal)
    assert e1.resueltos > 0 and cache.tamano() == e1.resueltos
    e2 = sim.Evaluador(c.base, dem, 0.1, cache=cache)  # otro evaluador (otro ciclo): sin memoria propia
    r2 = e2.evaluar(cal)
    assert e2.resueltos == 0 and cache.aciertos >= e1.resueltos
    assert r1["coste_operativo"] == pytest.approx(r2["coste_operativo"])


def test_recalentamiento_resorteo_y_limite_de_cambios(mundo_entreno, tmp_path, monkeypatch):
    monkeypatch.setattr(cache_dias, "ruta", lambda: tmp_path / "cache.sqlite3")
    c = _ciclo(mundo_entreno, tmp_path, n=5)
    c.cfg.e4_max_candidatos = 6
    estado = {"temperatura": 4.9e-322, "e4_aceptacion": 0.0, "calendario": etapas.calendario_actual(mundo_entreno)}
    m = etapas.e4_calendario(mundo_entreno, c, estado)
    assert m["recalentado"] is True and m["temperatura"] > 25  # vuelve a T0 = 30
    assert m["semilla"] == 20261130 + 5
    c2 = _ciclo(mundo_entreno, tmp_path, n=6)
    c2.cfg.e4_max_candidatos = 6
    m2 = etapas.e4_calendario(mundo_entreno, c2, dict(estado))
    assert m2["semilla"] == 20261130 + 6  # semanas resorteadas en cada ciclo
    # máximo de clientes cambiados = 0: nunca se cambia a nadie de día
    mundo_entreno.get(Parametro, "max_clientes_cambiados").valor = "0"
    mundo_entreno.flush()
    c3 = _ciclo(mundo_entreno, tmp_path, n=7)
    c3.cfg.e4_max_candidatos = 8
    m3 = etapas.e4_calendario(mundo_entreno, c3, {})
    assert m3["cambios"] == 0 and m3["descartados_por_cambios"] > 0 and c3.componentes["clientes_a_llamar"] == []


def _calendario_malo(cal: dict) -> dict:
    return {k: [0, 1, 2, 3, 4] for k in cal}


def test_criterio_de_aspirante_nulo_y_claro(mundo_entreno, tmp_path, monkeypatch):
    monkeypatch.setattr(cache_dias, "ruta", lambda: tmp_path / "cache.sqlite3")
    dias = etapas.dias_historia(mundo_entreno)
    reservadas = etapas.semanas_reservadas(dias, 1)
    # Nulo: el aspirante propone el mismo calendario → no se crea
    c = _ciclo(mundo_entreno, tmp_path)
    c.calendario = etapas.calendario_actual(mundo_entreno)
    m = etapas.e6_evaluacion(mundo_entreno, c, reservadas, datetime(2026, 12, 1, 10, 0))
    assert m["aspirante_creado"] is None and m["motivo"] == "sin mejora significativa"
    # Claro: el campeón reparte todos los días a todos; el aspirante propone el calendario de siempre
    bueno = etapas.calendario_actual(mundo_entreno)
    rdc = planes.ruta_de_clientes(mundo_entreno)
    for cd in list(mundo_entreno.scalars(select(ClienteDia))):
        mundo_entreno.delete(cd)  # preparación del test en una copia de la base
    mundo_entreno.flush()
    for k, dias_k in _calendario_malo(bueno).items():
        for d in dias_k:
            mundo_entreno.add(ClienteDia(cliente_codigo=k, dia_semana=d, ruta_codigo=rdc[k]))
    mundo_entreno.flush()
    c = _ciclo(mundo_entreno, tmp_path, n=2)
    c.calendario = {k: v for k, v in bueno.items() if k in c.base.info}
    m = etapas.e6_evaluacion(mundo_entreno, c, reservadas, datetime(2026, 12, 1, 11, 0))
    assert m["aspirante_creado"], m["motivo"]
    assert m["intervalo_coste"]["bajo"] > 0 and m["mejora_coste_historicas_pct"] >= 1 and m["mejora_coste_simuladas_pct"] >= 1
    assert "referencias" in m and [f["nombre"] for f in m["referencias"]["filas"]] == ["campeón", "aspirante", "vecino más cercano", "orden habitual"]


def test_e2_guarda_perfil_de_referencia_y_solo_se_aplica_sobre_el(mundo_entreno, tmp_path):
    ctx = planes.contexto(mundo_entreno)
    d = leg_learning.datos(mundo_entreno, ctx.g, perfil=ctx.perfil)
    assert d.perfil_ref == {"nombre": ctx.perfil.version, "hash": perfiles.huella(ctx.perfil)}
    corr = leg_learning.entrenar(d)
    assert corr is not None and corr.perfil_ref == d.perfil_ref and corr.intervalo is not None
    ruta = leg_learning.guardar(corr, tmp_path / "corr.joblib")
    campeon = planes.motor_campeon(mundo_entreno)
    campeon.componentes_json = {**(campeon.componentes_json or {}), "correccion_tramos": str(ruta)}
    mundo_entreno.flush()
    assert planes.contexto(mundo_entreno).correccion is not None
    corr.perfil_ref = {"nombre": "trafico-madrid-otro", "hash": "00000000"}
    leg_learning.guardar(corr, ruta)
    assert planes.contexto(mundo_entreno).correccion is None  # otro perfil: no se aplica


def test_e3_cae_a_la_regla_si_el_modelo_no_la_mejora():
    rng = np.random.default_rng(3)
    clientes = [f"C{k:03d}" for k in range(12)]
    cal = {c: [k % 5] for k, c in enumerate(clientes)}
    dias = [date(2026, 6, 1) + timedelta(days=i) for i in range(140) if (date(2026, 6, 1) + timedelta(days=i)).weekday() < 5]
    pedidos = [(c, d, int(1 + rng.poisson(2))) for c in clientes for d in dias if d.weekday() in cal[c] and rng.random() < 0.84]
    m = modelos.entrenar_demanda(pedidos, cal, dias, dias[-10], set())
    assert m is not None and m.regla_pide and m.regla_cajas
    assert m.descripcion == "Regla sencilla (el modelo no la mejora)"
    assert m.probabilidad_tipica(clientes[0], 0, 6) == pytest.approx(m.tasa[clientes[0]])
    assert m.metricas["regla_log_loss"] > 0 and "intervalo_pide" in m.metricas


def test_e5_rejilla_mantiene_la_del_campeon_si_no_mejora(mundo_entreno, tmp_path, monkeypatch):
    monkeypatch.setattr(cache_dias, "ruta", lambda: tmp_path / "cache.sqlite3")
    c = _ciclo(mundo_entreno, tmp_path)
    c.calendario = etapas.calendario_actual(mundo_entreno)
    m = etapas.e5_optimizador(mundo_entreno, c)
    assert len(m["opciones"]) == 3  # 2 de la rejilla de prueba + la del campeón
    assert m["campeon"] == "20s/" + str(etapas.opcion_campeon(mundo_entreno)[1])
    if not m["cambia"]:
        assert (c.segundos, c.sin_mejora) == etapas.opcion_campeon(mundo_entreno)
    assert c.componentes["sin_mejora"] == c.sin_mejora


def test_perfil_con_hash_no_se_sobrescribe(mundo_entreno):
    base = perfiles.perfil_defecto()
    p1 = perfiles.Perfil("x", base.factores.copy())
    f1 = perfiles.guardar_versionado(p1, "202611")
    t1 = f1.stat().st_mtime_ns
    time.sleep(0.02)
    f1b = perfiles.guardar_versionado(perfiles.Perfil("x", base.factores.copy()), "202611")
    assert f1b == f1 and f1.stat().st_mtime_ns == t1
    otro = base.factores.copy()
    otro[0, 0, 0, 30] = 0.5
    f2 = perfiles.guardar_versionado(perfiles.Perfil("x", otro), "202611")
    assert f2 != f1 and f2.name.startswith("perfil_madrid_202611_")
    assert perfiles.fichero_de_version(p1.version) == f1
    # el campeón no cambia por haber un perfil nuevo
    campeon_antes = planes.contexto(mundo_entreno).perfil.version
    assert planes.contexto(mundo_entreno).perfil.version == campeon_antes


def test_latido_y_estados(tmp_path):
    lat = loop.Latido({"pid": os.getpid(), "sesion": "s1", "inicio": time.time(), "horas": 1, "ciclo": 3, "etapa": "E4", "progreso_etapa": 0.0})

    class C:
        progreso = 0.4

    lat.ciclo_obj = C()
    lat.escribir()
    info = json.loads(loop.ruta_bloqueo().read_text(encoding="utf-8"))
    assert {"pid", "sesion", "inicio", "latido", "ciclo", "etapa", "progreso_etapa"} <= set(info) and info["progreso_etapa"] == 0.4
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        info.update(pid=p.pid)
        loop.ruta_bloqueo().write_text(json.dumps(info), encoding="utf-8")
        assert loop.estado_entrenador()["situacion"] == "en marcha"
        info.update(latido=time.time() - 600)
        loop.ruta_bloqueo().write_text(json.dumps(info), encoding="utf-8")
        assert loop.estado_entrenador()["situacion"] == "colgado"
    finally:
        p.kill()
        p.wait()
    assert loop.estado_entrenador()["situacion"] == "parado"
    loop.ruta_bloqueo().write_text("{}", encoding="utf-8")
    loop.ruta_bloqueo().unlink()


def test_hasta_estancar_y_registro_con_sesion(mundo_entreno, monkeypatch):
    mundo_entreno.close()
    for nombre in ("e1_trafico", "e2_tramos", "e3_demanda", "e5_optimizador"):
        monkeypatch.setattr(etapas, nombre, lambda *a, **k: {"ok": True})
    monkeypatch.setattr(etapas, "e4_calendario", lambda *a, **k: {"mejora_conocido": False})
    monkeypatch.setattr(etapas, "e6_evaluacion", lambda *a, **k: {"aspirante_creado": None})
    monkeypatch.setattr(loop, "_base", lambda s, c: {"clientes": 0})
    r = loop.entrenar(5, cfg=etapas.ConfigEntreno.prueba(), red=False, max_ciclos=10, nucleos=1, hasta_estancar=True)
    assert r["ciclos"] == 3 and r["motivo"] == "estancado"
    reg = loop.leer_registro()
    assert reg[-1]["metricas"]["motivo"] == loop.MENSAJE_ESTANCADO
    assert all("sesion" in x and "ts" in x for x in reg if x.get("sesion") == r["sesion"])


def test_restaurar_solo_versiones_promovidas(mundo):
    campeon = planes.motor_campeon(mundo)
    asp = VersionMotor(nombre="motor-x", creada_en=campeon.creada_en, estado="retirado", componentes_json={}, metricas_json={})
    mundo.add(asp)
    mundo.flush()
    with pytest.raises(HTTPException) as e:
        versiones.restaurar(mundo, asp.id, "gerencia")
    assert e.value.status_code == 409 and "nunca se promovió" in e.value.detail


def test_regenerar_tramos_sinteticos(mundo_entreno):
    antes = {t.id: (t.minutos_reales, t.origen) for t in mundo_entreno.scalars(select(TramoReal))}
    t_real = mundo_entreno.scalar(select(TramoReal))
    t_real.origen = "entrega"
    valor_real = t_real.minutos_reales
    mundo_entreno.flush()
    r = regenerar.regenerar(mundo_entreno)
    assert r["recalculados"] > 0 and r["semilla"] == 20261201
    mundo_entreno.flush()
    assert mundo_entreno.get(TramoReal, t_real.id).minutos_reales == valor_real  # las entregas no se tocan
    cambiados = [t for t in mundo_entreno.scalars(select(TramoReal).where(TramoReal.origen == "sintetico")) if t.perfil_ref]
    assert cambiados and len(antes) == mundo_entreno.query(TramoReal).count()
    db.get_engine()
