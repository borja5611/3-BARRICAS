"""Navegación en el coche (10): enlaces a Google Maps, Waze y Apple Maps, tramos para Google Maps, GPX y KML.

Android Auto y CarPlay muestran en la pantalla del coche las apps de navegación del móvil: la integración
consiste en abrir esas apps con el destino correcto. Sin GPS: nada de esto lee la ubicación del conductor.
"""

from __future__ import annotations

from xml.sax.saxutils import escape, quoteattr

from .schemas import PlanV3Out

MAX_INTERMEDIAS = 3  # límite de Google Maps en navegadores móviles


def _c(lat: float, lon: float) -> str:
    return f"{lat:.6f},{lon:.6f}"


def google_maps(lat: float, lon: float) -> str:
    return f"https://www.google.com/maps/dir/?api=1&destination={_c(lat, lon)}&travelmode=driving&dir_action=navigate"


def waze(lat: float, lon: float) -> str:
    return f"https://waze.com/ul?ll={_c(lat, lon)}&navigate=yes"


def apple_maps(lat: float, lon: float) -> str:
    return f"https://maps.apple.com/?daddr={_c(lat, lon)}&dirflg=d"


def enlaces(lat: float, lon: float) -> dict[str, str]:
    return {"google": google_maps(lat, lon), "waze": waze(lat, lon), "apple": apple_maps(lat, lon)}


def tramos_google(puntos: list[tuple[float, float]]) -> list[str]:
    """Ruta completa en varios enlaces con como máximo 3 paradas intermedias cada uno.

    Cada enlace va de un origen a un destino con hasta 3 `waypoints`; el siguiente empieza en el destino
    del anterior.
    """
    if len(puntos) < 2:
        return []
    out = []
    i = 0
    paso = MAX_INTERMEDIAS + 1
    while i < len(puntos) - 1:
        tramo = puntos[i : i + paso + 1]
        origen, destino, intermedias = tramo[0], tramo[-1], tramo[1:-1]
        url = f"https://www.google.com/maps/dir/?api=1&origin={_c(*origen)}&destination={_c(*destino)}"
        if intermedias:
            url += "&waypoints=" + "|".join(_c(*p) for p in intermedias)
        url += "&travelmode=driving"
        out.append(url)
        i += paso
    return out


def puntos_plan(out: PlanV3Out) -> list[tuple[float, float]]:
    pts = [tuple(out.algete)] if out.algete else []
    pts += [(p.lat, p.lon) for p in sorted(out.paradas, key=lambda x: x.orden)]
    if out.fin_tipo == "almacen" and out.algete:
        pts.append(tuple(out.algete))
    elif out.fin_tipo == "punto" and out.fin_punto:
        pts.append(tuple(out.fin_punto))
    return pts  # type: ignore[return-value]


def _traza(out: PlanV3Out) -> list[tuple[float, float]]:
    traza: list[tuple[float, float]] = []
    for t in out.tramos:
        for lon, lat in t.coords:
            if not traza or traza[-1] != (lat, lon):
                traza.append((lat, lon))
    return traza


def gpx(out: PlanV3Out) -> str:
    nombre = f"3-BARRICAS · ruta {out.ruta} · {out.fecha}"
    lineas = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<gpx version="1.1" creator="3-BARRICAS" xmlns="http://www.topografix.com/GPX/1/1">',
        f"  <metadata><name>{escape(nombre)}</name><desc>Geometría: © colaboradores de OpenStreetMap (ODbL)</desc></metadata>",
    ]
    if out.algete:
        lineas.append(f'  <wpt lat="{out.algete[0]:.6f}" lon="{out.algete[1]:.6f}"><name>Nave de Algete</name><desc>Salida {out.salida}</desc></wpt>')
    for p in sorted(out.paradas, key=lambda x: x.orden):
        lineas.append(
            f'  <wpt lat="{p.lat:.6f}" lon="{p.lon:.6f}"><name>{escape(f"{p.orden}. {p.nombre}")}</name>'
            f"<desc>{escape(f'Llegada {p.llegada} · ventana {p.ventana} · {p.cajas} cajas')}</desc></wpt>"
        )
    lineas.append(f"  <trk><name>{escape(nombre)}</name><trkseg>")
    lineas += [f'    <trkpt lat="{la:.6f}" lon="{lo:.6f}"/>' for la, lo in _traza(out)]
    lineas += ["  </trkseg></trk>", "</gpx>"]
    return "\n".join(lineas) + "\n"


def kml(out: PlanV3Out) -> str:
    nombre = f"3-BARRICAS · ruta {out.ruta} · {out.fecha}"
    lineas = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
        f"  <name>{escape(nombre)}</name><description>Geometría: © colaboradores de OpenStreetMap (ODbL)</description>",
    ]
    for p in sorted(out.paradas, key=lambda x: x.orden):
        lineas.append(
            f"  <Placemark><name>{escape(f'{p.orden}. {p.nombre}')}</name><description>{escape(f'Llegada {p.llegada} · ventana {p.ventana}')}</description>"
            f"<Point><coordinates>{p.lon:.6f},{p.lat:.6f},0</coordinates></Point></Placemark>"
        )
    coords = " ".join(f"{lo:.6f},{la:.6f},0" for la, lo in _traza(out))
    lineas.append(f"  <Placemark><name>{escape('Recorrido')}</name><LineString><coordinates>{coords}</coordinates></LineString></Placemark>")
    lineas.append("</Document></kml>")
    return "\n".join(lineas) + "\n"


__all__ = ["google_maps", "waze", "apple_maps", "enlaces", "tramos_google", "gpx", "kml", "puntos_plan", "quoteattr"]
