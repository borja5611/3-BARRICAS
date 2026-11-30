"""Genera `tests/data/mini.osm.pbf`: mini-mapa de prueba junto a la Puerta del Sol (sección 6.6).

40 nodos y unas 50 vías de las clases de 6.1, con una calle de sentido único, una rotonda, una isla
desconectada, un ramal de sentido único sin salida y vías que deben excluirse (acceso privado, entrada
a garaje, peatonal y área). Se escribe un `.osm` XML y se convierte a PBF con `osmium.SimpleWriter`.

Uso: python tests/data/generar_mini_mapa.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from xml.sax.saxutils import quoteattr

AQUI = Path(__file__).resolve().parent
LAT0, LON0 = 40.4150, -3.7100
DLAT, DLON = 0.00225, 0.00295  # unos 250 m en cada eje
FILAS, COLUMNAS = 5, 6


def nid(r: int, c: int) -> int:
    return r * COLUMNAS + c + 1


def nodos() -> dict[int, tuple[float, float]]:
    out = {nid(r, c): (LAT0 + r * DLAT, LON0 + c * DLON) for r in range(FILAS) for c in range(COLUMNAS)}
    # Rotonda al este de la rejilla (31–34), conectada al nodo (2, 5)
    clat, clon = LAT0 + 2 * DLAT, LON0 + 6.4 * DLON
    out[31] = (clat, clon - 0.0006)
    out[32] = (clat - 0.0005, clon)
    out[33] = (clat, clon + 0.0006)
    out[34] = (clat + 0.0005, clon)
    out[35] = (LAT0 - 0.004, LON0 + 0.004)  # isla desconectada
    out[36] = (LAT0 - 0.004, LON0 + 0.006)
    out[37] = (LAT0 - 0.0015, LON0 - 0.0015)  # ramal de sentido único sin salida
    out[38] = (LAT0 + 4 * DLAT + 0.001, LON0 + 5 * DLON)  # entrada a garaje
    out[39] = (LAT0 + 4 * DLAT + 0.001, LON0)  # acceso privado
    out[40] = (LAT0 - 0.001, LON0 + DLON)  # peatonal
    return out


def vias() -> list[tuple[int, list[int], dict[str, str]]]:
    vs: list[tuple[int, list[int], dict[str, str]]] = []
    wid = 100

    def add(refs: list[int], **tags: str) -> None:
        nonlocal wid
        wid += 1
        vs.append((wid, refs, {k.replace("__", ":"): v for k, v in tags.items()}))

    clases_fila = {
        0: dict(highway="primary", maxspeed="50", name="Calle Mayor Prueba"),
        1: dict(highway="residential", name="Calle Arenal Prueba"),
        2: dict(highway="secondary", name="Calle Atocha Prueba"),
        3: dict(highway="living_street", name="Calle Huertas Prueba"),
        4: dict(highway="trunk", maxspeed="ES:urban", name="Gran Vía Prueba"),
    }
    for r in range(FILAS):
        for c in range(COLUMNAS - 1):
            tags = dict(clases_fila[r])
            if r == 4 and c == 0:
                tags = dict(highway="motorway", ref="M-30P")  # autopista: un sentido implícito
            add([nid(r, c), nid(r, c + 1)], **tags)
    clases_col = {
        0: dict(highway="tertiary", name="Calle Toledo Prueba"),
        1: dict(highway="unclassified", name="Calle Segovia Prueba"),
        2: dict(highway="residential", maxspeed="30", name="Calle Leganitos Prueba"),
        3: dict(highway="residential", oneway="yes", name="Calle Preciados Prueba"),
        4: dict(highway="service", name="Pasaje Prueba"),
        5: dict(highway="tertiary", name="Calle Alcalá Prueba"),
    }
    for c in range(COLUMNAS):
        for r in range(FILAS - 1):
            tags = dict(clases_col[c])
            if c == 5 and r == 0:
                tags = dict(highway="tertiary_link", oneway="-1", name="Enlace Prueba")
            add([nid(r, c), nid(r + 1, c)], **tags)
    add([31, 32, 33, 34, 31], highway="primary", junction="roundabout", name="Glorieta Prueba")
    add([nid(2, 5), 31], highway="tertiary", name="Acceso Glorieta Prueba")
    add([35, 36], highway="residential", name="Calle Isla Prueba")
    add([nid(0, 0), 37], highway="residential", oneway="yes", name="Calle Sin Salida Prueba")
    add([nid(4, 5), 38], highway="service", service="driveway")
    add([nid(4, 0), 39], highway="residential", access="private")
    add([nid(0, 1), 40], highway="footway")
    add([nid(1, 1), nid(1, 2), nid(2, 2), nid(2, 1), nid(1, 1)], highway="pedestrian", area="yes")
    return vs


def escribir_xml(path: Path) -> None:
    lineas = ['<?xml version="1.0" encoding="UTF-8"?>', '<osm version="0.6" generator="3-barricas-tests">']
    for i, (lat, lon) in sorted(nodos().items()):
        lineas.append(f'  <node id="{i}" version="1" timestamp="2026-11-01T00:00:00Z" lat="{lat:.7f}" lon="{lon:.7f}"/>')
    for wid, refs, tags in vias():
        lineas.append(f'  <way id="{wid}" version="1" timestamp="2026-11-01T00:00:00Z">')
        lineas += [f'    <nd ref="{r}"/>' for r in refs]
        lineas += [f"    <tag k={quoteattr(k)} v={quoteattr(v)}/>" for k, v in tags.items()]
        lineas.append("  </way>")
    lineas.append("</osm>")
    path.write_text("\n".join(lineas) + "\n", encoding="utf-8")


def generar(destino: Path | None = None) -> Path:
    import osmium

    destino = destino or (AQUI / "mini.osm.pbf")
    xml = destino.with_suffix("").with_suffix(".osm")
    escribir_xml(xml)
    if destino.exists():
        destino.unlink()
    with osmium.SimpleWriter(str(destino)) as w:
        for obj in osmium.FileProcessor(str(xml)):
            w.add(obj)
    return destino


if __name__ == "__main__":
    print(generar(Path(sys.argv[1]) if len(sys.argv) > 1 else None))
