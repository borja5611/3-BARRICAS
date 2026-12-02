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


LEEME_VISOR = """Visor de la ruta del conductor · 3-BARRICAS
===========================================

Esta carpeta es una web estática SIN datos: ni clientes, ni claves, ni llamadas a la app. Los datos de
cada ruta viajan dentro del QR, en el fragmento #d= de la URL, que el navegador no envía al servidor.

Publicación en GitHub Pages (una sola vez)
1. En GitHub, crea un repositorio PÚBLICO nuevo y separado llamado 3-barricas-visor (vacío).
2. Sube el CONTENIDO de esta carpeta (dist/visor/) a la raíz de ese repositorio, en la rama principal.
   Con git, desde esta carpeta:
     git init
     git add .
     git commit -m "Visor de ruta"
     git branch -M main
     git remote add origin https://github.com/<usuario>/3-barricas-visor.git
     git push -u origin main
3. En el repositorio: Settings > Pages > Build and deployment > Source: «Deploy from a branch»,
   Branch: main, carpeta / (root). Guarda.
4. En uno o dos minutos la web queda en https://<usuario>.github.io/3-barricas-visor/
5. En el panel: Ajustes > Acceso y enlaces > «URL del visor publicado», pega esa dirección y guarda
   (o define BARRICAS_URL_VISOR). Desde ese momento el QR del conductor es uno solo y abre el visor.

Para actualizar el visor: vuelve a ejecutar «python tasks.py visor-exportar» y sube los cambios.
Alternativas equivalentes: Cloudflare Pages o Netlify, arrastrando esta carpeta.
"""


def _visor_exportar(args) -> None:
    import shutil

    from .config import PROJECT_ROOT

    origen = PROJECT_ROOT / "visor"
    destino = PROJECT_ROOT / "dist" / "visor"
    destino.mkdir(parents=True, exist_ok=True)
    shutil.copytree(origen, destino, dirs_exist_ok=True)
    (destino / "LEEME.txt").write_text(LEEME_VISOR, encoding="utf-8")
    n = sum(1 for f in destino.rglob("*") if f.is_file())
    print(f"Visor exportado en {destino} ({n} ficheros). Pasos de publicación en {destino / 'LEEME.txt'}")


def _retencion(args) -> None:
    from . import retencion

    retencion.ejecutar()


def _regenerar(args) -> None:
    from .trainer import regenerar

    regenerar.main()


def _demo_v4(args) -> None:
    from . import demo_v4

    demo_v4.main(servir=not args.sin_servir)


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
    sub.add_parser("visor-exportar", help="Copia el visor estático a dist/visor/ con los pasos de publicación").set_defaults(fn=_visor_exportar)
    sub.add_parser("retencion", help="Lista y, tras confirmar con SI, elimina fotos (2 años) y posiciones GPS (30 días) vencidas").set_defaults(fn=_retencion)
    sub.add_parser("regenerar-tramos-sinteticos", help="Copia de seguridad y recálculo de los tramos sintéticos sobre el perfil de Madrid").set_defaults(fn=_regenerar)
    s = sub.add_parser("demo-v4", help="Demo v4 sin borrar nada: planes, enlace, entregas y GPS simulado; arranca servir")
    s.add_argument("--sin-servir", action="store_true")
    s.set_defaults(fn=_demo_v4)
    args = p.parse_args(argv)
    args.fn(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
