"""URL pública del servidor y túnel (v4, sección 5).

`base_publica(request)` resuelve, en este orden:
1. `BARRICAS_BASE_URL` si no es `localhost`, `127.*` ni `0.0.0.0` → origen `entorno`.
2. `data/tunel.json` con el proceso de `cloudflared` vivo → origen `tunel`.
3. Cabeceras `X-Forwarded-Proto` / `X-Forwarded-Host` → origen `proxy`.
4. IP de la red local (UDP a 10.255.255.255:1 y `getsockname`, sin enviar nada) → origen `lan`, válida
   para el móvil solo en la misma wifi.
5. Solo localhost → no válida para el móvil.

El túnel (`python tasks.py tunel`) solo se detecta y se lanza si `cloudflared` está instalado; nunca se
instala desde el código.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import bloqueo, config

LOCALES = ("localhost", "127.", "0.0.0.0", "[::1]")
AVISO_LAN = "Solo funciona en la misma wifi que el ordenador."
AVISO_LOCAL = "Solo funciona en este ordenador: el móvil no puede abrirla."
RE_TUNEL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


@dataclass(frozen=True)
class BasePublica:
    url: str
    origen: str  # entorno | tunel | proxy | lan | local
    valida_para_movil: bool
    aviso: str = ""

    @property
    def https(self) -> bool:
        return self.url.startswith("https://")


def es_local(url: str) -> bool:
    host = re.sub(r"^https?://", "", url or "").split("/")[0].split(":")[0]
    return not host or host.startswith(LOCALES) or host in {"localhost", "0.0.0.0"}


def ip_lan() -> str | None:
    import socket  # perezoso: no se envía ningún paquete, solo se consulta la interfaz de salida

    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
    if not ip or ip.startswith(("127.", "169.254.")) or ip == "0.0.0.0":
        return None
    return ip


def ruta_tunel() -> Path:
    return config.settings.data_dir / "tunel.json"


def tunel_activo() -> dict | None:
    f = ruta_tunel()
    if not f.exists():
        return None
    try:
        datos = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if datos.get("url") and bloqueo.pid_vivo(int(datos.get("pid", 0))):
        return datos
    return None


def base_publica(request=None, puerto: int = 8000) -> BasePublica:
    env = (os.environ.get("BARRICAS_BASE_URL") or "").strip().rstrip("/")
    if env and not es_local(env):
        return BasePublica(env, "entorno", True, "" if env.startswith("https://") else "Sin https: el GPS del navegador no funcionará.")
    t = tunel_activo()
    if t:
        return BasePublica(t["url"].rstrip("/"), "tunel", True)
    if request is not None:
        proto = request.headers.get("x-forwarded-proto")
        host = request.headers.get("x-forwarded-host")
        if proto and host and not es_local(f"{proto}://{host}"):
            return BasePublica(f"{proto}://{host}".rstrip("/"), "proxy", True)
    lan = ip_lan()
    if lan:
        return BasePublica(f"http://{lan}:{puerto}", "lan", True, AVISO_LAN)
    return BasePublica(f"http://localhost:{puerto}", "local", False, AVISO_LOCAL)


def comprobar_url(url: str, timeout: float = 5.0) -> bool:
    """¿Responde la URL? Solo se usa al pulsar «Comprobar» en Ajustes › Acceso y enlaces."""
    if not url.startswith("https://"):
        return False
    try:
        import httpx  # perezoso: petición iniciada por la persona, sin datos

        return httpx.get(url, timeout=timeout, follow_redirects=True).status_code < 400
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------------------
# Comandos: servir y túnel
# ---------------------------------------------------------------------------

FRASE_FIREWALL = "Si el móvil no conecta por wifi, acepta el aviso del Firewall de Windows para Python en redes privadas"
AVISO_TUNEL = ("Mientras el túnel esté abierto, el enlace del conductor funciona desde cualquier sitio. "
               "El panel sigue protegido por la ruta secreta y la contraseña")


def cuadro_servir(puerto: int = 8000) -> str:
    from . import acceso

    lan = ip_lan()
    bp = base_publica(puerto=puerto)
    ruta = acceso.url_panel()
    visor = acceso.url_visor()
    lineas = [
        "3-BARRICAS en marcha",
        f"  URL local:     http://localhost:{puerto}/",
        f"  URL de red:    {'http://' + lan + ':' + str(puerto) + '/' if lan else 'sin red local'}",
        f"  Panel:         http://localhost:{puerto}{ruta}" + (f"   ·   {bp.url}{ruta}" if bp.origen in {'tunel', 'entorno'} else ""),
        f"  Visor:         {visor + '/' if visor else 'http://localhost:' + str(puerto) + '/visor/ (sin publicar)'}",
        f"  URL pública:   {bp.url} ({bp.origen})" + (f" · {bp.aviso}" if bp.aviso else ""),
        "",
        FRASE_FIREWALL,
    ]
    ancho = max(len(x) for x in lineas) + 2
    return "\n".join(["+" + "-" * ancho + "+"] + [f"| {x.ljust(ancho - 1)}|" for x in lineas] + ["+" + "-" * ancho + "+"])


def servir(puerto: int = 8000) -> None:
    print(cuadro_servir(puerto), flush=True)
    subprocess.run([sys.executable, "-m", "uvicorn", "tresbarricas.web.app:app", "--host", "0.0.0.0", "--port", str(puerto),
                    "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1"], check=False)


def tunel(puerto: int = 8000) -> int:
    exe = shutil.which("cloudflared")
    if not exe:
        print("No se encuentra cloudflared. Instálalo con: winget install Cloudflare.cloudflared", flush=True)
        return 1
    print(AVISO_TUNEL, flush=True)
    proc = subprocess.Popen([exe, "tunnel", "--url", f"http://localhost:{puerto}"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace")
    f = ruta_tunel()
    url = None
    try:
        assert proc.stdout is not None
        for linea in proc.stdout:
            if url is None:
                m = RE_TUNEL.search(linea)
                if m:
                    url = m.group(0)
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_text(json.dumps({"url": url, "pid": proc.pid, "inicio": time.time()}), encoding="utf-8")
                    print(f"Túnel abierto: {url}", flush=True)
                    from . import acceso

                    print(f"Panel: {url}{acceso.url_panel()}", flush=True)
        return proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        return 130
    finally:
        if f.exists():
            try:
                datos = json.loads(f.read_text(encoding="utf-8"))
                if datos.get("pid") == proc.pid:
                    f.write_text(json.dumps({**datos, "cerrado": time.time(), "pid": 0}), encoding="utf-8")
            except (OSError, ValueError):
                pass
