"""G2 · Grafo viario (6.1–6.3) sobre el mini-mapa de prueba."""

from __future__ import annotations

import json

import numpy as np
import pytest

from tresbarricas.geo import build_graph, router, snap


def _id(g, osm):
    return int(np.nonzero(g.osm_id == osm)[0][0])


def _hay(g, a, b) -> bool:
    try:
        g.arista(_id(g, a), _id(g, b))
        return True
    except KeyError:
        return False


def test_sentido_unico_respetado(mini_grafo):
    g = mini_grafo
    # Calle Preciados (columna 3, oneway=yes): 4→10→16→22→28, nunca al revés
    for a, b in [(4, 10), (10, 16), (16, 22), (22, 28)]:
        assert _hay(g, a, b) and not _hay(g, b, a), (a, b)
    # oneway=-1: la vía va 6→12 pero se circula 12→6
    assert _hay(g, 12, 6) and not _hay(g, 6, 12)
    # Autopista: un sentido implícito
    assert _hay(g, 25, 26) and not _hay(g, 26, 25)
    # Doble sentido normal
    assert _hay(g, 1, 2) and _hay(g, 2, 1)


def test_rotonda_en_un_sentido(mini_grafo):
    g = mini_grafo
    # La rotonda 31-32-33-34-31 queda en dos tramos de un solo sentido
    e1 = g.arista(_id(g, 31), _id(g, 33))
    e2 = g.arista(_id(g, 33), _id(g, 31))
    la1, lo1 = g.geometria_arista(e1)
    la2, lo2 = g.geometria_arista(e2)
    # 31→33 pasa por el sur (nodo 32, latitud menor); 33→31 por el norte (nodo 34)
    assert la1.min() < la1[0] and la2.max() > la2[0]
    assert len(la1) == 3 and len(la2) == 3


def test_mayor_componente_fuerte(mini_grafo):
    g = mini_grafo
    ids = set(int(x) for x in g.osm_id)
    assert {35, 36}.isdisjoint(ids)  # isla desconectada
    assert 37 not in ids  # ramal de sentido único sin salida
    assert {38, 39, 40}.isdisjoint(ids)  # garaje, privado, peatonal
    assert len(ids) == 32
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    m = coo_matrix((np.ones(len(g.origen)), (g.origen, g.destino)), shape=(g.n, g.n))
    n, _ = connected_components(m, directed=True, connection="strong")
    assert n == 1


def test_velocidades_y_anillo(mini_grafo):
    g = mini_grafo
    e = g.arista(_id(g, 1), _id(g, 2))  # primary maxspeed=50
    assert g.kmh[e] == pytest.approx(45.0)
    e = g.arista(_id(g, 26), _id(g, 27))  # trunk ES:urban
    assert g.kmh[e] == pytest.approx(45.0)
    e = g.arista(_id(g, 3), _id(g, 9))  # residential maxspeed=30
    assert g.kmh[e] == pytest.approx(27.0)
    e = g.arista(_id(g, 19), _id(g, 20))  # living_street sin maxspeed
    assert g.kmh[e] == pytest.approx(12 * 0.9)
    assert set(g.anillo.tolist()) == {0}  # todo junto a Sol
    assert build_graph.velocidad_libre("motorway", None) == pytest.approx(90.0)
    assert build_graph.velocidad_libre("residential", "ES:zone30") == pytest.approx(27.0)


def test_ficheros_y_atribucion(mini_grafo_dir):
    meta = json.loads((mini_grafo_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["atribucion"] == "Mapa: © colaboradores de OpenStreetMap, ODbL. Extracto de Geofabrik"
    for f in ["nodos.npz", "aristas.npz", "nombres.json", "meta.json", "base_simplificada.geojson"]:
        assert (mini_grafo_dir / f).is_file(), f
    base = json.loads((mini_grafo_dir / "base_simplificada.geojson").read_text(encoding="utf-8"))
    assert base["features"] and all(f["properties"]["g"] in (0, 1) for f in base["features"])


def test_ajuste_nunca_a_via_rapida(mini_grafo):
    g = mini_grafo
    # Punto encima del nodo 26 (solo vías rápidas y la calle Segovia; 26 tiene vía local, vale)
    # Nodo 28: Gran Vía (rápida) + Preciados (local): válido. Probamos uno junto a 25-26 por el sur.
    a = snap.ajustar(g, float(g.lat[_id(g, 25)]) + 0.0001, float(g.lon[_id(g, 25)]) + 0.0012)
    assert g.grupo[(g.origen == a.nodo) | (g.destino == a.nodo)].min() <= 2
    mask_no_rapida = np.zeros(g.n, bool)
    sel = g.grupo != 0
    mask_no_rapida[g.origen[sel]] = True
    mask_no_rapida[g.destino[sel]] = True
    assert mask_no_rapida[a.nodo]
    lejos = snap.ajustar(g, 40.40, -3.70)
    assert lejos.revisar and lejos.distancia_m > 150


def test_matriz_y_camino(mini_grafo, tmp_path):
    g = mini_grafo
    r = router.Router(g, cache_dir=tmp_path)
    nodos = [_id(g, 1), _id(g, 30), _id(g, 33)]
    m = r.matriz(nodos, 32)
    assert m.segundos.shape == (3, 3)
    assert (np.diag(m.segundos) == 0).all() and (m.segundos[~np.eye(3, dtype=bool)] > 0).all()
    # Asimetría por el sentido único: 4→10 directo, 10→4 da la vuelta
    m2 = r.matriz([_id(g, 4), _id(g, 10)], 32)
    assert m2.metros[0, 1] == pytest.approx(250, abs=1)
    assert m2.metros[1, 0] > 500
    # Caché en disco
    assert list(tmp_path.glob("*.npz"))
    m3 = r.matriz(nodos, 32)
    assert np.allclose(m3.segundos, m.segundos)
    c = r.camino(_id(g, 1), _id(g, 30), 32)
    f = c.geojson(desde="1", hasta="30")
    assert f["geometry"]["type"] == "LineString" and len(f["geometry"]["coordinates"]) >= 2
    assert c.metros == pytest.approx(m.metros[0, 1])
    # Douglas-Peucker a 5 m: una recta de 5 puntos queda en 2
    xs = np.array([0, 100, 200, 300, 400.0])
    ys = np.array([0, 1, -1, 2, 0.0])
    assert list(build_graph.douglas_peucker(xs, ys, 5)) == [0, 4]


def test_grafo_real_si_se_ha_descargado():
    from tresbarricas.config import PROJECT_ROOT

    meta_path = PROJECT_ROOT / "data" / "osm" / "grafo" / "meta.json"
    if not meta_path.exists():
        pytest.skip("PBF real no descargado (python tasks.py datos-mapa)")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["nodos_osm"] > 300_000  # nodos de OSM del grafo (cruces + puntos de forma)
    assert meta["nodos"] > 100_000 and meta["aristas"] > 200_000
    assert meta["tiempo_construccion_s"] < 15 * 60
