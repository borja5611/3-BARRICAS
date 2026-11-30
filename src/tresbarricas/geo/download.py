"""`python tasks.py datos-mapa`: descarga el extracto de Geofabrik, verifica su MD5 y construye el grafo."""

from __future__ import annotations

import json
from pathlib import Path

from .. import config, descargas
from . import build_graph

URL_PBF = "https://download.geofabrik.de/europe/spain/madrid-latest.osm.pbf"
URL_MD5 = URL_PBF + ".md5"


def ruta_pbf() -> Path:
    return config.settings.osm_dir / "madrid-latest.osm.pbf"


def datos_mapa(forzar: bool = False) -> dict:
    destino = ruta_pbf()
    md5_publicado = descargas.obtener_texto(URL_MD5).split()[0].strip().lower()
    if forzar or not destino.exists() or descargas.md5_fichero(destino) != md5_publicado:
        print(f"Descargando {URL_PBF}", flush=True)
        descargas.descargar(URL_PBF, destino)
    calculado = descargas.md5_fichero(destino)
    if calculado != md5_publicado:
        raise descargas.DescargaError(f"El MD5 no coincide (publicado {md5_publicado}, calculado {calculado}). Vuelve a ejecutar el comando.")
    print(f"MD5 verificado: {calculado}", flush=True)
    meta = build_graph.construir(destino, config.settings.osm_dir / "grafo")
    meta["md5"] = calculado
    (config.settings.osm_dir / "grafo" / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta
