"""Comandos de la v3 (`python tasks.py <comando>`). Cada comando importa su módulo al ejecutarse."""

from __future__ import annotations

import argparse
import sys


def _datos_mapa(args) -> None:
    from .geo import download

    download.datos_mapa(forzar=args.forzar)


def _datos_trafico(args) -> None:
    from .traffic import madrid_open_data

    madrid_open_data.datos_trafico(meses=args.meses)


def _datos_zbe(args) -> None:
    from .geo import zbe

    zbe.datos_zbe()


def _datos_voz(args) -> None:
    from .calls import transcribe

    transcribe.datos_voz()


def _datos_leaflet(args) -> None:
    from . import descargas

    print("Leaflet en", descargas.leaflet())


def _mundo_v3(args) -> None:
    from . import world_v3

    world_v3.main_cli(reset=True)


def _demo_v3(args) -> None:
    from . import world_v3

    world_v3.demo_v3()


def _organizar(args) -> None:
    from .routing_v3 import organizer

    organizer.main_cli(fecha=args.fecha)


def _entrenar(args) -> None:
    from . import config, db
    from .trainer import loop

    db.configure(config.settings.db_url)
    loop.entrenar(horas=args.horas, reanudar=args.reanudar, nucleos=args.nucleos, red=not args.sin_red,
                  hasta_estancar=args.hasta_estancar, noche=args.noche)


def _captar(args) -> None:
    from .prospects import extract

    extract.main_cli()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python tasks.py", description="Comandos de 3-BARRICAS v3")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("datos-mapa", help="Descarga el PBF de Geofabrik y construye el grafo")
    s.add_argument("--forzar", action="store_true", help="Vuelve a descargar aunque el fichero exista")
    s.set_defaults(fn=_datos_mapa)
    s = sub.add_parser("datos-trafico", help="Descarga históricos de tráfico del Ayuntamiento de Madrid")
    s.add_argument("--meses", type=int, default=12)
    s.set_defaults(fn=_datos_trafico)
    sub.add_parser("datos-zbe", help="Descarga el perímetro de las ZBEDEP").set_defaults(fn=_datos_zbe)
    sub.add_parser("datos-voz", help="Descarga el modelo Whisper").set_defaults(fn=_datos_voz)
    sub.add_parser("datos-leaflet", help="Descarga única de Leaflet 1.9.4").set_defaults(fn=_datos_leaflet)
    sub.add_parser("mundo-v3", help="Crea la base v3 con el mundo sintético").set_defaults(fn=_mundo_v3)
    sub.add_parser("demo-v3", help="Mundo v3 + plan de mañana + audios de demo").set_defaults(fn=_demo_v3)
    s = sub.add_parser("organizar", help="Organiza el día siguiente (sección 15)")
    s.add_argument("--fecha", default="")
    s.set_defaults(fn=_organizar)
    s = sub.add_parser("entrenar", help="Entrenador de larga duración (sección 11)")
    s.add_argument("--horas", type=float, required=True)
    s.add_argument("--reanudar", action="store_true")
    s.add_argument("--nucleos", type=int, default=0)
    s.add_argument("--sin-red", action="store_true", help="No descarga meses nuevos de tráfico en E1")
    s.add_argument("--hasta-estancar", action="store_true", help="Para tras 3 ciclos seguidos sin aspirante ni mejora del calendario")
    s.add_argument("--noche", action="store_true", help="Entrena de 22:00 a 07:00 y luego para")
    s.set_defaults(fn=_entrenar)
    sub.add_parser("captar", help="Extrae y puntúa establecimientos de OSM").set_defaults(fn=_captar)
    args = p.parse_args(argv)
    try:
        args.fn(args)
    except ModuleNotFoundError as exc:
        if exc.name and exc.name.startswith("tresbarricas"):
            print(f"Comando aún no disponible: {exc.name}")
            return 1
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
