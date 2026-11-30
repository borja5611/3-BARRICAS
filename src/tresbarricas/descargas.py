"""Descargas permitidas (regla 0.9 de la v3).

Solo se usan desde los comandos `python tasks.py datos-*` y desde el entrenador. Los tests nunca
descargan nada. El cliente HTTP se importa dentro de cada función, nunca al cargar el módulo.

Orígenes permitidos: Geofabrik (mapa), portal de datos abiertos del Ayuntamiento de Madrid (tráfico y
ZBE), Hugging Face (modelo de voz) y el paquete oficial de Leaflet (una vez).
"""

from __future__ import annotations

import hashlib
import io
import shutil
import sys
import tarfile
import time
from pathlib import Path

from . import config

DOMINIOS_PERMITIDOS = (
    "download.geofabrik.de",
    "datos.madrid.es",
    "geoportal.madrid.es",
    "sigma.madrid.es",
    "huggingface.co",
    "cdn-lfs.huggingface.co",
    "registry.npmjs.org",
)
USER_AGENT = "3-BARRICAS-prototipo/0.3 (descarga de datos abiertos)"

LEAFLET_VERSION = "1.9.4"
LEAFLET_TGZ = f"https://registry.npmjs.org/leaflet/-/leaflet-{LEAFLET_VERSION}.tgz"
LEAFLET_META = f"https://registry.npmjs.org/leaflet/{LEAFLET_VERSION}"


class DescargaError(Exception):
    pass


def _comprobar_dominio(url: str) -> None:
    host = url.split("://", 1)[-1].split("/", 1)[0].split(":")[0].lower()
    if not any(host == d or host.endswith("." + d) for d in DOMINIOS_PERMITIDOS):
        raise DescargaError(f"Dominio no permitido para descargas: {host}")


def cliente():
    """Cliente HTTP con redirecciones (se importa aquí: el resto del producto no usa la red)."""
    import httpx

    return httpx.Client(follow_redirects=True, timeout=httpx.Timeout(60.0, connect=20.0), headers={"User-Agent": USER_AGENT})


def obtener_texto(url: str) -> str:
    _comprobar_dominio(url)
    with cliente() as c:
        r = c.get(url)
        r.raise_for_status()
        return r.text


def obtener_json(url: str, params: dict | None = None):
    _comprobar_dominio(url)
    with cliente() as c:
        r = c.get(url, params=params)
        r.raise_for_status()
        return r.json()


def obtener_bytes(url: str) -> bytes:
    _comprobar_dominio(url)
    with cliente() as c:
        r = c.get(url)
        r.raise_for_status()
        return r.content


def descargar(url: str, destino: Path, progreso: bool = True) -> Path:
    """Descarga en streaming a `destino` (vía fichero `.part`) mostrando el progreso."""
    _comprobar_dominio(url)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(destino.suffix + ".part")
    inicio = time.time()
    with cliente() as c, c.stream("GET", url) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length") or 0)
        hecho = 0
        ultimo = 0.0
        with tmp.open("wb") as fh:
            for trozo in r.iter_bytes(1 << 20):
                fh.write(trozo)
                hecho += len(trozo)
                if progreso and time.time() - ultimo > 1:
                    ultimo = time.time()
                    pct = f" ({hecho * 100 / total:.0f} %)" if total else ""
                    print(f"\r  {hecho / 1e6:,.1f} MB{pct}".replace(",", "."), end="", flush=True)
    if progreso:
        print(f"\r  {hecho / 1e6:,.1f} MB en {time.time() - inicio:.0f} s".replace(",", "."), flush=True)
    shutil.move(str(tmp), str(destino))
    return destino


def md5_fichero(path: Path) -> str:
    h = hashlib.md5()  # noqa: S324 - verificación de integridad publicada por Geofabrik
    with path.open("rb") as fh:
        for trozo in iter(lambda: fh.read(1 << 20), b""):
            h.update(trozo)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Leaflet (descarga única a static/vendor/leaflet)
# ---------------------------------------------------------------------------


def leaflet(destino: Path | None = None) -> Path:
    """Descarga Leaflet 1.9.4 del paquete oficial (npm) y verifica su `integrity` SHA-512."""
    import base64

    destino = destino or (config.PACKAGE_DIR / "web" / "static" / "vendor" / "leaflet")
    meta = obtener_json(LEAFLET_META)
    integridad = meta["dist"]["integrity"]
    datos = obtener_bytes(LEAFLET_TGZ)
    algoritmo, esperado = integridad.split("-", 1)
    calculado = base64.b64encode(hashlib.new(algoritmo, datos).digest()).decode()
    if calculado != esperado:
        raise DescargaError("La suma de comprobación del paquete de Leaflet no coincide.")
    destino.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(datos), mode="r:gz") as tar:
        for m in tar.getmembers():
            if not m.isfile():
                continue
            nombre = m.name.removeprefix("package/")
            if nombre in {"dist/leaflet.js", "dist/leaflet.css", "LICENSE"} or nombre.startswith("dist/images/"):
                rel = Path(nombre.removeprefix("dist/"))
                salida = destino / rel
                salida.parent.mkdir(parents=True, exist_ok=True)
                fh = tar.extractfile(m)
                assert fh is not None
                salida.write_bytes(fh.read())
    (destino / "VERSION.txt").write_text(
        f"Leaflet {LEAFLET_VERSION} · paquete oficial {LEAFLET_TGZ}\nIntegridad: {integridad}\nLicencia BSD-2-Clause (fichero LICENSE)\n",
        encoding="utf-8",
    )
    return destino


if __name__ == "__main__":  # pragma: no cover
    if sys.argv[1:] == ["leaflet"]:
        print("Leaflet en", leaflet())
