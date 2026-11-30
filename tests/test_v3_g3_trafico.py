"""G3 · Tráfico (7.1–7.3) y matriz dependiente de la hora (6.4), sobre el mini-mapa y sin red."""

from __future__ import annotations

import json
from datetime import date

import numpy as np
import pytest

from tresbarricas.geo import router as router_mod
from tresbarricas.geo import td_matrix
from tresbarricas.traffic import madrid_open_data as mod
from tresbarricas.traffic import perfil as perfiles

LUNES = date(2026, 11, 30)


def _id(g, osm):
    return int(np.nonzero(g.osm_id == osm)[0][0])


def test_franjas_y_tipos_de_dia():
    assert perfiles.N_FRANJAS == 96
    assert perfiles.franja_de_minuto(8 * 60) == 32 and perfiles.franja_de_minuto(11 * 60 + 14) == 44
    assert perfiles.hhmm_franja(38) == "09:30"
    assert perfiles.tipo_dia(LUNES) == "laborable"
    assert perfiles.tipo_dia(date(2026, 12, 5)) == "sabado"
    assert perfiles.tipo_dia(date(2026, 12, 6)) == "festivo"  # domingo y festivo
    assert perfiles.tipo_dia(date(2026, 12, 8)) == "festivo"


def test_perfil_defecto_literal(tmp_path, monkeypatch):
    p = perfiles.perfil_defecto()
    assert p.version == "trafico-defecto"
    lab = p.tabla("laborable")
    assert lab[0, 0, 32] == 0.45 and lab[0, 0, 37] == 0.45 and lab[0, 0, 38] == 0.65  # rápida A0 08–09:30 / 09:30–11
    assert lab[2, 3, 30] == 0.90 and lab[1, 1, 70] == 0.90  # local A3 07–08; principal A1 resto
    assert lab[0, 0, 23] == 0.90 and lab[0, 0, 24] == 0.85  # 05:45 resto; 06:00 primera banda
    assert np.allclose(p.tabla("sabado"), np.minimum(1, lab + 0.15))
    assert (p.tabla("festivo") == 1).all()
    p2 = perfiles.Perfil.from_json(json.loads(json.dumps(p.to_json())))
    assert np.allclose(p2.factores, p.factores)


def test_misma_ruta_mas_lenta_a_las_8_que_a_las_11_en_A0(mini_grafo, tmp_path):
    g = mini_grafo
    r = td_matrix.router_con_trafico(g, perfiles.perfil_defecto(), LUNES)
    r.cache_dir = tmp_path
    a, b = _id(g, 1), _id(g, 30)
    m8 = r.matriz([a, b], perfiles.franja_de_minuto(8 * 60))
    m11 = r.matriz([a, b], perfiles.franja_de_minuto(11 * 60))
    assert m8.segundos[0, 1] > m11.segundos[0, 1]
    libre = router_mod.Router(g, cache_dir=tmp_path).matriz([a, b], 32)
    assert m11.segundos[0, 1] > libre.segundos[0, 1]
    # El camino informa el factor de tráfico de cada tramo para colorear (verde/ámbar/rojo)
    c = r.camino(a, b, 32)
    assert all(0 < f <= 1 for f in c.factores)


def _vecino_mas_cercano(salida_min):
    def resolver(m, seg):
        n = m.n
        actual, t = 0, salida_min
        llegadas, salidas = {0: salida_min}, {0: salida_min}
        pendientes = set(range(1, n))
        while pendientes:
            j = min(pendientes, key=lambda x: seg[actual, x])
            t += seg[actual, j] / 60
            llegadas[j] = t
            t += 30  # 30 min de servicio para que cambien las franjas
            salidas[j] = t
            pendientes.remove(j)
            actual = j
        return td_matrix.SolucionTD(llegadas, salidas)

    return resolver


def test_matriz_por_hora_converge_en_3_pasadas_o_menos(mini_grafo, tmp_path):
    g = mini_grafo
    r = td_matrix.router_con_trafico(g, perfiles.perfil_defecto(), LUNES)
    r.cache_dir = tmp_path
    nodos = [_id(g, x) for x in (1, 6, 12, 18, 25, 30, 33)]
    res = td_matrix.resolver_td(r, nodos, 7 * 60 + 40, LUNES, _vecino_mas_cercano(7 * 60 + 40))
    assert 1 <= res.n_pasadas <= 3
    assert res.pasadas[0]["franjas"] == ["07:30"]
    assert len(res.pasadas) == 1 or len(res.pasadas[1]["franjas"]) > 1  # filas con franjas distintas


def _resumen_sintetico():
    filas = ['"id";"fecha";"tipo_elem";"intensidad";"ocupacion";"carga";"vmed";"error";"periodo_integracion"']
    for dia in ("2026-10-05", "2026-10-06"):  # lunes y martes
        for franja in range(96):
            hh, mm = divmod(franja * 15, 60)
            carga = 80 if 32 <= franja < 38 else 20
            vmed = 30 if 32 <= franja < 38 else 80
            filas.append(f'1001;"{dia} {hh:02d}:{mm:02d}:00";"URB";500;10;{carga};0;"N";15')
            filas.append(f'2002;"{dia} {hh:02d}:{mm:02d}:00";"M30";900;10;30;{vmed};"N";15')
    filas.append('1001;"2026-10-05 10:00:00";"URB";500;10;99;0;"E";15')  # con error: se descarta
    return "\n".join(filas)


def test_perfil_madrid_desde_csv_sintetico(mini_grafo):
    g = mini_grafo
    res = mod.resumir_csv_mensual(_resumen_sintetico())
    assert set(res["puntos"].tolist()) == {1001, 2002}
    f = mod.factores_puntos(res)
    # URB: 1 − 0,0065 × 80 = 0,48 a las 08:00; M30: 30 / p95(80) = 0,375
    k_urb = (0 * 3 + 0) * 96 + 32
    k_m30 = (1 * 3 + 0) * 96 + 32
    assert f["factor"][list(f["clave"]).index(k_urb)] == pytest.approx(0.48)
    assert f["factor"][list(f["clave"]).index(k_m30)] == pytest.approx(30 / 80)
    # Asociación: el URB junto a una calle local/principal; el M30 junto a la autopista de prueba
    lat_urb, lon_urb = float(g.lat[_id(g, 2)]) + 0.0001, float(g.lon[_id(g, 2)]) + 0.0005
    lat_m30 = (float(g.lat[_id(g, 25)]) + float(g.lat[_id(g, 26)])) / 2 + 0.0001
    lon_m30 = (float(g.lon[_id(g, 25)]) + float(g.lon[_id(g, 26)])) / 2
    puntos = mod.leer_puntos(
        '"tipo_elem";distrito;id;"cod_cent";"nombre";utm_x;utm_y;longitud;latitud\n'
        f'"URB";1;1001;"1";"P1";0;0;{lon_urb};{lat_urb}\n'
        f'"M30";1;2002;"2";"P2";0;0;{lon_m30};{lat_m30}\n'
        '"URB";1;3003;"3";"Lejos";0;0;-3.5;40.6\n'
    )
    asoc = mod.asociar_puntos(g, puntos)
    assert asoc[1001][0] in (1, 2) and asoc[2002] == (0, 0) and 3003 not in asoc
    p = mod.construir_perfil([res], asoc, "202610")
    assert p.version == "trafico-madrid-202610" and p.puntos == 2
    assert p.factor(0, 0, 32) == pytest.approx(0.375)
    assert p.factor(asoc[1001][0], 0, 32) == pytest.approx(0.48)
    assert p.celdas_con_datos() > 0
    # Donde no hay datos se mantiene el perfil por defecto
    assert p.factor(2, 3, 32) == perfiles.perfil_defecto().factor(2, 3, 32)
    assert "Ayuntamiento de Madrid" in p.atribucion
