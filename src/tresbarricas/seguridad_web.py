"""Seguridad web del panel v4 (sección 4.2 y 4.3).

- Token CSRF firmado por sesión (HMAC del usuario y el instante de entrada con `secret_key`): los formularios
  del panel lo llevan en el campo oculto `csrf` (lo añade `ui.js`) o en la cabecera `X-CSRF-Token`.
  `CsrfMiddleware` lo exige en todo POST con sesión de equipo; si un formulario no lo lleva, se acepta solo si
  el navegador declara el mismo origen (`Origin`/`Referer`), que es lo que hacen los navegadores en un envío
  legítimo y nunca en uno cruzado. Sin cabeceras ni token (clientes que no son navegadores) se acepta: la
  cookie `SameSite=Lax` no viaja en peticiones POST de otro sitio.
- Límite de entrada: 5 fallos por IP y usuario en 15 min → bloqueo de 15 min, con 400 ms de retardo fijo
  en cada fallo y el mismo mensaje siempre.
- Cabeceras del panel: `X-Robots-Tag`, `Cache-Control: no-store`, `Referrer-Policy`, `X-Frame-Options`.
- Renovación de la cookie de equipo con la actividad (cada minuto como mucho).
"""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

from sqlalchemy import func, select

from . import auth, config

MAX_FALLOS = 5
VENTANA_MIN = 15
RETARDO_FALLO_S = 0.4
MENSAJE_FALLO = "Usuario o contraseña no válidos"


# ---------------------------------------------------------------------------
# CSRF
# ---------------------------------------------------------------------------


def _token_para(datos: dict) -> str:
    base = f"{datos.get('u')}|{datos.get('i')}".encode()
    return hmac.new(config.settings.secret_key.encode(), b"csrf:" + base, hashlib.sha256).hexdigest()[:40]


def token_csrf(request) -> str:
    datos = auth.leer_sesion_equipo(request.cookies.get(auth.COOKIE_EQUIPO))
    return _token_para(datos) if datos else ""


def token_valido(datos: dict, token: str) -> bool:
    return bool(token) and hmac.compare_digest(_token_para(datos), token)


_RE_MULTIPART = re.compile(rb'name="csrf"\r\n\r\n([^\r\n]{1,100})')


def _token_en_cuerpo(content_type: str, cuerpo: bytes) -> str:
    if "application/x-www-form-urlencoded" in content_type:
        try:
            return (parse_qs(cuerpo.decode("utf-8", "replace")).get("csrf") or [""])[0]
        except ValueError:
            return ""
    if "multipart/form-data" in content_type:
        m = _RE_MULTIPART.search(cuerpo)
        return m.group(1).decode("ascii", "replace") if m else ""
    return ""


def _mismo_origen(cabeceras: dict[str, str]) -> bool | None:
    """True/False si el navegador declara origen; None si no hay cabeceras de origen."""
    host = cabeceras.get("x-forwarded-host") or cabeceras.get("host", "")
    for clave in ("origin", "referer"):
        v = cabeceras.get(clave)
        if v and v != "null":
            return urlparse(v).netloc == host
    return None


EXENTAS = ("/api/llamadas/webhook", "/c/", "/portal", "/logout")


class CsrfMiddleware:
    """Middleware ASGI: comprueba el token en los POST con sesión de equipo y reenvía el cuerpo intacto."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        path = scope["path"]
        cab = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        cookies = _cookies(cab.get("cookie", ""))
        datos = auth.leer_sesion_equipo(cookies.get(auth.COOKIE_EQUIPO))
        if datos is None or path.startswith(EXENTAS):
            return await self.app(scope, receive, send)
        partes, mas = [], True
        while mas:
            msg = await receive()
            partes.append(msg.get("body", b""))
            mas = msg.get("more_body", False)
        cuerpo = b"".join(partes)
        token = cab.get("x-csrf-token") or _token_en_cuerpo(cab.get("content-type", ""), cuerpo)
        if token:
            ok = token_valido(datos, token)
        else:
            origen = _mismo_origen(cab)
            ok = origen is not False
        if not ok:
            html = ("<!doctype html><meta charset='utf-8'><title>Formulario caducado</title>"
                    "<p>El formulario ha caducado o no viene de esta aplicación. Vuelve atrás, recarga la página e inténtalo de nuevo.</p>").encode()
            await send({"type": "http.response.start", "status": 403, "headers": [(b"content-type", b"text/html; charset=utf-8"), (b"cache-control", b"no-store")]})
            await send({"type": "http.response.body", "body": html})
            return
        enviado = False

        async def recibir():
            nonlocal enviado
            if not enviado:
                enviado = True
                return {"type": "http.request", "body": cuerpo, "more_body": False}
            return await receive()

        return await self.app(scope, recibir, send)


def _cookies(texto: str) -> dict[str, str]:
    out = {}
    for trozo in texto.split(";"):
        if "=" in trozo:
            k, v = trozo.split("=", 1)
            out[k.strip()] = v.strip().strip('"')
    return out


# ---------------------------------------------------------------------------
# Límite de intentos de entrada
# ---------------------------------------------------------------------------


def ahora_real() -> datetime:
    return datetime.now()


def fallos_recientes(session, ip: str, usuario: str) -> int:
    from .models import IntentoLogin

    desde = ahora_real() - timedelta(minutes=VENTANA_MIN)
    return int(session.scalar(
        select(func.count()).select_from(IntentoLogin).where(
            IntentoLogin.ip == ip, IntentoLogin.usuario == usuario, IntentoLogin.ok.is_(False), IntentoLogin.ts >= desde
        )
    ) or 0)


def bloqueado(session, ip: str, usuario: str) -> bool:
    return fallos_recientes(session, ip, usuario) >= MAX_FALLOS


def registrar_intento(session, ip: str, usuario: str, ok: bool, motivo: str = "") -> None:
    from .models import IntentoLogin

    session.add(IntentoLogin(ts=ahora_real(), ip=ip[:64], usuario=(usuario or "")[:64], ok=ok, motivo=motivo[:32]))
    session.flush()


def retardo_fallo() -> None:
    time.sleep(RETARDO_FALLO_S)


def ip_de(request) -> str:
    return request.client.host if request.client else "desconocida"


# ---------------------------------------------------------------------------
# Cabeceras del panel y renovación de la sesión
# ---------------------------------------------------------------------------

CABECERAS_PANEL = {
    "X-Robots-Tag": "noindex, nofollow, noarchive",
    "Cache-Control": "no-store",
    "Referrer-Policy": "same-origin",
    "X-Frame-Options": "DENY",
}


def es_publica(path: str) -> bool:
    from .web import permisos

    if path in permisos.PUBLICAS_EXACTAS or path.startswith(("/static", "/img/", "/bodegas/", "/visor")):
        return path not in {"/login"}
    return False


def cookie_segura() -> bool:
    try:
        from . import red

        return red.base_publica().url.startswith("https://")
    except Exception:  # noqa: BLE001
        return False
