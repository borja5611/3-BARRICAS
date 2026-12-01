"""G11 · Captación (13), desconexión de las rutas v2 y documentación."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest
from sqlalchemy import select

from tresbarricas.config import DOCS_DIR, PROJECT_ROOT
from tresbarricas.models import AltaCliente, Cliente, Prospecto
from tresbarricas.prospects import extract

ESTABLECIMIENTOS = [
    # (id, tags) — cerca de clientes del mini-mundo
    (1, {"amenity": "restaurant", "name": "Casa Prueba", "cuisine": "spanish", "website": "https://ejemplo.invalid"}),
    (2, {"shop": "wine", "name": "Vinos Prueba"}),
    (3, {"amenity": "bar", "name": "Enoteca Prueba"}),
    (4, {"tourism": "hotel", "name": "Hotel Prueba"}),
    (5, {"amenity": "pub", "name": "Pub Prueba"}),
    (6, {"amenity": "cafe", "name": "Café Prueba", "cuisine": "coffee_shop"}),
    (7, {"amenity": "restaurant", "name": "Trattoria Prueba", "cuisine": "italian"}),
    # Excluidos
    (8, {"amenity": "fast_food", "name": "Hamburguesas Prueba"}),
    (9, {"amenity": "restaurant", "name": "Cadena Prueba", "brand": "Cadena"}),
    (10, {"amenity": "restaurant"}),
    (11, {"amenity": "bar", "name": "Cerrado Prueba", "disused:amenity": "bar"}),
]


def _pbf_prospectos(destino: Path, cerca: list[tuple[float, float]]) -> Path:
    import osmium

    xml = destino.with_suffix(".osm")
    lineas = ['<?xml version="1.0" encoding="UTF-8"?>', '<osm version="0.6">']
    for (nid, tags), (lat, lon) in zip(ESTABLECIMIENTOS, cerca, strict=False):
        lineas.append(f'<node id="{nid}" version="1" lat="{lat + 0.0008:.6f}" lon="{lon + 0.0008:.6f}">')
        lineas += [f'<tag k="{k}" v="{v}"/>' for k, v in tags.items()]
        lineas.append("</node>")
    lineas.append("</osm>")
    xml.write_text("\n".join(lineas), encoding="utf-8")
    with osmium.SimpleWriter(str(destino)) as w:
        for o in osmium.FileProcessor(str(xml)):
            w.add(o)
    return destino


def test_clasificacion_tabla_13_1():
    assert extract.clasificar({"amenity": "restaurant", "name": "A"}) == ("restaurante", 1.0)
    assert extract.clasificar({"amenity": "bar", "name": "Bodega El Rincón"}) == ("bar de vinos", 1.0)
    assert extract.clasificar({"amenity": "bar", "name": "X", "cuisine": "wine"}) == ("bar de vinos", 1.0)
    assert extract.clasificar({"tourism": "hotel", "name": "H"}) == ("hotel", 0.9)
    assert extract.clasificar({"amenity": "pub", "name": "P"}) == ("bar", 0.6)
    assert extract.clasificar({"amenity": "cafe", "name": "C"}) == ("cafetería", 0.3)
    assert extract.clasificar({"amenity": "fast_food", "name": "F"}) is None
    assert extract.clasificar({"amenity": "restaurant", "name": "B", "brand:wikidata": "Q1"}) is None
    e = extract.Establecimiento("n1", "x", "restaurante", 1.0, "italian;pizza", 40.4, -3.7)
    assert e.afinidad == 0.7
    assert extract.Establecimiento("n2", "x", "restaurante", 1.0, "tapas", 40.4, -3.7).afinidad == 1.0
    assert extract.Establecimiento("n3", "x", "restaurante", 1.0, "", 40.4, -3.7).afinidad == 0.5


def test_captar_puntua_por_desvio_y_pantalla(tmp_path, mundo, mundo_login):
    clientes = mundo.scalars(select(Cliente).where(Cliente.zona_codigo.in_(["SSR", "ALC", "CHA", "SAL"])).order_by(Cliente.codigo)).all()
    pbf = _pbf_prospectos(tmp_path / "prospectos.osm.pbf", [(c.lat, c.lon) for c in clientes])
    r = extract.captar(mundo, pbf, progreso=False)
    mundo.commit()
    assert r["candidatos"] == 7  # 11 en el fichero, 4 excluidos
    ps = mundo.scalars(select(Prospecto).order_by(Prospecto.puntuacion.desc())).all()
    assert len(ps) == r["prospectos"] >= 5
    for p in ps:
        assert p.desvio_min is not None and p.desvio_min >= 6  # al menos aparcar + 6 min de servicio
        assert p.ruta_sugerida in {"NORTE", "MADRID"} and p.dia_sugerido in range(5)
        bonus = 1.1 if (p.web or p.horario) else 1.0
        e = next(x for x in ESTABLECIMIENTOS if f"n{x[0]}" == p.osm_id)
        cl = extract.clasificar(e[1])
        af = extract.Establecimiento(p.osm_id, p.nombre, cl[0], cl[1], p.cocina, p.lat, p.lon).afinidad
        assert p.puntuacion == pytest.approx(100 * cl[1] * af / (1 + p.desvio_min / 6) * bonus, rel=0.02)
    casa = mundo.get(Prospecto, "n1")
    assert casa.web and casa.puntuacion > mundo.get(Prospecto, "n6").puntuacion  # restaurante español con web > cafetería
    # Pantalla
    c = mundo_login("comercial")
    t = c.get("/captacion").text
    assert "Datos de OpenStreetMap (ODbL). No verificado: puede estar cerrado o ser ya cliente. Contactar solo por canales profesionales públicos." in t
    assert "https://www.google.com/maps/search/?api=1&amp;query=" in t or "https://www.google.com/maps/search/?api=1&query=" in t
    filas = list(csv.reader(io.StringIO(c.get("/captacion.csv").text.lstrip("﻿")), delimiter=";"))
    assert filas[0][:3] == ["osm_id", "nombre", "tipo"] and len(filas) == len(ps) + 1
    assert c.post("/captacion/n7", data={"estado": "contactado", "nota": "Llamar el lunes"}, follow_redirects=True).status_code == 200
    mundo.expire_all()
    assert mundo.get(Prospecto, "n7").estado == "contactado"
    r = c.post("/captacion/n1", data={"estado": "cliente", "nota": ""}, follow_redirects=True)
    assert "Alta de cliente creada" in r.text
    alta = mundo.scalar(select(AltaCliente).where(AltaCliente.nombre_local == "Casa Prueba"))
    assert alta is not None and alta.tipo == "restaurante" and "n1" in alta.mensaje
    assert mundo_login("almacen").get("/captacion").status_code == 403


def test_rutas_antiguas_redirigen(login):
    c = login("almacen")
    r = c.get("/rutas/plan?fecha=2026-12-02", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/rutas/manana?fecha=2026-12-02"
    assert c.get("/rutas/escenarios", follow_redirects=False).headers["location"] == "/motor"
    assert c.get("/rutas/modelo", follow_redirects=False).headers["location"] == "/motor"
    assert c.post("/rutas/plan/calcular", follow_redirects=False).status_code == 303
    # El código de la v2 se conserva en /v2/rutas/… y sale de la navegación
    assert c.get("/v2/rutas/plan").status_code == 200
    nav = c.get("/inicio").text
    # v4: el planificador sustituye a «Organizar el día» en el menú
    assert 'href="/rutas/planificar"' in nav and 'href="/v2/rutas/plan"' not in nav and 'href="/rutas/plan"' not in nav


def test_documentacion_v3():
    guion = (DOCS_DIR / "GUION_DEMO_v3.md").read_text(encoding="utf-8")
    for paso in ["/rutas/pantalla", "/rutas/mapa", "/rutas/comparar", "Google Maps", "L02", "L05", "/motor", "/captacion"]:
        assert paso in guion, paso
    assert guion.count("min)") >= 7
    futuro = (DOCS_DIR / "FUTURO_COCHE.md").read_text(encoding="utf-8")
    assert "Car App Library" in futuro and "Driving Task" in futuro
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    for cmd in ["datos-mapa", "demo-v3", "entrenar --horas 72", "organizar", "Programador de tareas"]:
        assert cmd in readme, cmd
