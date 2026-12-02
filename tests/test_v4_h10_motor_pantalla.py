"""H10 · /motor honesto y comprensible (v4, sección 12)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime

from tresbarricas.models import VersionMotor
from tresbarricas.routing_v3 import planes
from tresbarricas.trainer import loop

REFS = {"semanas": ["2026-11-02"], "filas": [
    {"nombre": "campeón", "rutas_dia": 10, "simulado": False, "km": 80.0, "minutos": 220.0, "ventanas": 0.0, "coste": 120.0},
    {"nombre": "aspirante", "rutas_dia": 10, "simulado": False, "km": 78.0, "minutos": 215.0, "ventanas": 0.0, "coste": 117.0,
     "dif_km": {"media": -2.0, "bajo": -3.0, "alto": -1.0, "n": 10}},
    {"nombre": "vecino más cercano", "rutas_dia": 10, "simulado": False, "km": 86.0, "minutos": 280.0, "ventanas": 3.0, "coste": 140.0,
     "dif_km": {"media": 6.0, "bajo": 4.0, "alto": 8.0, "n": 10}},
    {"nombre": "orden habitual", "rutas_dia": 10, "simulado": True, "km": 120.0, "minutos": 300.0, "ventanas": 9.0, "coste": 180.0}]}


def _registro(lineas):
    loop.ruta_registro().parent.mkdir(parents=True, exist_ok=True)
    loop.ruta_registro().write_text("\n".join(json.dumps(x) for x in lineas) + "\n", encoding="utf-8")


def _aspirante(mundo, significativo: bool, cambios: int = 2):
    campeon = planes.motor_campeon(mundo)
    m = {"intervalo_coste": {"media": 3.0, "bajo": 1.2 if significativo else -0.5, "alto": 4.0, "n": 20},
         "intervalo_coste_pct": [2.5, 1.0 if significativo else -0.4, 3.3], "intervalo_llegada": None,
         "campeon": {"ventanas_incumplidas": 1, "mae_llegada_min": 5.0}, "aspirante": {"ventanas_incumplidas": 1, "mae_llegada_min": 4.9},
         "referencias": REFS, "motivo": "prueba"}
    comp = {"calendario": "x.json", "clientes_a_llamar": [{"cliente": f"C0{k:02d}", "antes": [0], "despues": [1]} for k in range(cambios)],
            "perfil_trafico": (campeon.componentes_json or {}).get("perfil_trafico")}
    v = VersionMotor(nombre="motor-prueba", creada_en=datetime(2026, 12, 1), estado="aspirante", componentes_json=comp, metricas_json=m)
    mundo.add(v)
    mundo.commit()
    return v


def test_parado_muestra_el_comando_y_ambar(mundo_login):
    _registro([{"sesion": "s1", "ts": "2026-12-01T10:00:00", "ciclo": 1, "etapa": "E6", "metricas": {"aspirante_creado": None}}])
    t = mundo_login("gerencia").get("/motor").text
    assert "python tasks.py entrenar --hasta-estancar --horas 24" in t and "parado" in t
    assert "Funciona, pero sin mejoras significativas desde el 01/12/2026 10:00" in t


def test_verde_con_aspirante_significativo_y_recomendado(mundo_login, mundo):
    v = _aspirante(mundo, True)
    c = mundo_login("gerencia")
    t = c.get("/motor").text
    assert "Hay un aspirante con mejora significativa: −2,5 % de coste operativo (intervalo de −1,0 a −3,3 %)" in t
    assert "Recomendado" in t and t.count("✓") >= 5 and "vecino más cercano" in t and "orden habitual" in t
    r = c.post(f"/motor/{v.id}/promover", follow_redirects=True)
    assert "escribe PROMOVER" in r.text


def test_no_recomendado_si_falla_una_comprobacion(mundo_login, mundo):
    _aspirante(mundo, False, cambios=40)
    t = mundo_login("gerencia").get("/motor").text
    assert "No recomendado" in t and "✗" in t and "Clientes a cambiar de día: 40 (máximo 12)" in t


def test_rojo_si_esta_colgado(mundo_login):
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        loop.ruta_bloqueo().parent.mkdir(parents=True, exist_ok=True)
        loop.ruta_bloqueo().write_text(json.dumps({"pid": p.pid, "sesion": "s", "inicio": time.time() - 3600, "horas": 5, "ciclo": 4, "etapa": "E4",
                                                   "latido": time.time() - 900, "progreso_etapa": 0.3}), encoding="utf-8")
        t = mundo_login("gerencia").get("/motor").text
        assert "colgado" in t and "Algo falla" in t
    finally:
        p.kill()
        p.wait()
        loop.ruta_bloqueo().write_text("{}", encoding="utf-8")


def test_datos_reales_y_graficas_por_tiempo_con_sesiones(mundo_login):
    _registro([
        {"sesion": "s1", "ts": "2026-12-01T10:00:00", "ciclo": 1, "etapa": "E4", "metricas": {"coste_operativo_semanal_eur": 900, "aceptacion_pct": 5}},
        {"sesion": "s1", "ts": "2026-12-01T11:00:00", "ciclo": 2, "etapa": "E4", "metricas": {"coste_operativo_semanal_eur": 880, "aceptacion_pct": 4}},
        {"sesion": "s2", "ts": "2026-12-02T10:00:00", "ciclo": 1, "etapa": "E4", "metricas": {"coste_operativo_semanal_eur": 870, "aceptacion_pct": 3}},
    ])
    t = mundo_login("gerencia").get("/motor").text
    assert "Tramos reales: 0</strong> (entregas: 0, GPS: 0)" in t
    assert "Todavía no hay datos reales suficientes. El entrenamiento solo comprueba que el método funciona." in t
    assert "Sesión s2" in t and "stroke-dasharray" in t  # separación de sesiones
    assert "Cómo leer esta pantalla" in t


def test_restaurar_solo_en_versiones_promovidas(mundo_login, mundo):
    campeon = planes.motor_campeon(mundo)
    mundo.add(VersionMotor(nombre="motor-nunca", creada_en=datetime(2026, 11, 1), estado="retirado", componentes_json={}, metricas_json={}))
    mundo.add(VersionMotor(nombre="motor-antes", creada_en=datetime(2026, 10, 1), estado="retirado", componentes_json={}, metricas_json={},
                           promovida_por="gerencia", promovida_en=datetime(2026, 10, 2)))
    mundo.commit()
    t = mundo_login("gerencia").get("/motor").text
    fila_nunca = t.split("motor-nunca")[1].split("</tr>")[0]
    fila_antes = t.split("motor-antes")[1].split("</tr>")[0]
    assert "Restaurar" not in fila_nunca and "Restaurar" in fila_antes
    assert campeon is not None and os.environ.get("BARRICAS_DATA_DIR")
