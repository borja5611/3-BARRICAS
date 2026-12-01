"""Comandos de la v4 (`python tasks.py <comando>`)."""

from __future__ import annotations

import argparse
import sys


def _acceso(args) -> None:
    from . import acceso, audit, config, db

    if args.regenerar:
        try:
            nueva = acceso.regenerar()
        except RuntimeError as exc:
            print(exc)
            raise SystemExit(1) from None
        db.configure(config.settings.db_url)
        try:
            with db.session_scope() as s:
                audit.log(s, "sistema", "ruta_admin_regenerada", "acceso", nueva="/" + nueva)
        except Exception as exc:  # noqa: BLE001 - la ruta ya ha cambiado aunque no se pueda auditar
            print(f"(No se ha podido anotar en el registro de actividad: {exc})")
        print("Ruta del panel regenerada: la anterior ya no funciona.")
    print(texto_accesos())


def texto_accesos(puerto: int = 8000) -> str:
    """Cuadro con las direcciones del panel; también se guarda en data/acceso.txt."""
    from . import acceso, config

    ruta = acceso.url_panel()
    lineas = [f"Panel (local):      http://localhost:{puerto}{ruta}"]
    try:
        from . import red

        lan = red.ip_lan()
        if lan:
            lineas.append(f"Panel (misma wifi): http://{lan}:{puerto}{ruta}")
        bp = red.base_publica()
        if bp.origen in {"entorno", "tunel", "proxy"}:
            lineas.append(f"Panel (público):    {bp.url}{ruta}   [{bp.origen}]")
        else:
            lineas.append("Panel (público):    sin URL pública (abre el túnel con: python tasks.py tunel)")
        visor = acceso.url_visor()
        lineas.append(f"Visor del conductor: {visor or 'sin publicar (python tasks.py visor-exportar)'}")
    except ImportError:
        pass
    texto = "\n".join(lineas)
    try:
        f = config.settings.data_dir / "acceso.txt"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(texto + "\n", encoding="utf-8")
    except OSError:
        pass
    return texto


def _servir(args) -> None:
    from . import red

    red.servir(args.puerto)


def _tunel(args) -> None:
    from . import red

    raise SystemExit(red.tunel(args.puerto))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python tasks.py", description="Comandos de 3-BARRICAS v4")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("acceso", help="Muestra (o regenera) la dirección secreta del panel")
    s.add_argument("--regenerar", action="store_true")
    s.set_defaults(fn=_acceso)
    s = sub.add_parser("servir", help="Servidor accesible desde la red (0.0.0.0:8000)")
    s.add_argument("--puerto", type=int, default=8000)
    s.set_defaults(fn=_servir)
    s = sub.add_parser("tunel", help="Túnel https con cloudflared (si está instalado)")
    s.add_argument("--puerto", type=int, default=8000)
    s.set_defaults(fn=_tunel)
    args = p.parse_args(argv)
    args.fn(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
