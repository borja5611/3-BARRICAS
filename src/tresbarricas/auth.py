"""Autenticación: contraseñas con scrypt, sesión en cookie firmada y control de roles."""

from __future__ import annotations

import hashlib
import hmac
import os
import time
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from . import config
from .db import get_session
from .models import Usuario
from .web import permisos

# v4 (4.3 y 4.5): cookies separadas para equipo y clientes, con secretos distintos.
COOKIE_EQUIPO = "tb_sess"
COOKIE_CLIENTE = "tb_cli"
COOKIE_NAME = COOKIE_EQUIPO
MAX_AGE_INTERNO = 12 * 3600  # 12 h, renovadas con la actividad
MAX_AGE_PORTAL = 30 * 24 * 3600
INACTIVIDAD_MAX = 30 * 60  # cierre por inactividad para gerencia y administración
ROLES_CON_INACTIVIDAD = {"gerencia", "administracion"}

ROLES_INTERNOS = ["gerencia", "administracion", "almacen", "comercial", "conductor"]
OFICINA = list(permisos.OFICINA)
TODOS = list(permisos.TODOS)

# Contrato de permisos: se deriva de la tabla única `web/permisos.py` (v4, 3.2).
ROUTE_ROLES: dict[str, list[str]] = permisos.route_roles()

# Escritura en pantallas compartidas con roles de solo lectura.
WRITE_ROLES: dict[str, list[str]] = {
    "/v2/rutas/plan": ["almacen"],
    "/documentos": ["administracion"],
    "/documentos/subir": ["administracion"],
    "/muestreo": ["administracion"],
    "/llamadas": ["administracion"],
    "/llamadas/retencion": ["administracion"],
    "/rutas/manana": ["almacen"],
    "/rutas/planificar": ["almacen"],
}

# Navegación plana (compatibilidad v2/v3): las secciones del menú en orden.
NAV = [(s.nombre, s.url) for s in permisos.PERMISOS if s.grupo]

ROL_NOMBRE = permisos.ROL_NOMBRE


def nav_for(rol: str) -> list[tuple[str, str]]:
    return [(label, path) for label, path in NAV if rol in ROUTE_ROLES.get(path, [])]


def home_for(rol: str) -> str:
    if rol == "cliente":
        return "/portal"
    if rol == "conductor":
        return "/conductor"
    return "/inicio"


# ---------------------------------------------------------------------------
# Contraseñas (hashlib.scrypt con sal por usuario)
# ---------------------------------------------------------------------------

_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}


def hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, **_SCRYPT)
    return digest.hex(), salt.hex()


def verify_password(password: str, pw_hash: str, salt_hex: str) -> bool:
    calc, _ = hash_password(password, salt_hex)
    return hmac.compare_digest(calc, pw_hash)


def authenticate(session: Session, usuario: str, password: str) -> Usuario | None:
    user = session.get(Usuario, (usuario or "").strip().lower())
    if user is None or not _activo(user) or not verify_password(password or "", user.password_hash, user.password_salt):
        return None
    return user


# ---------------------------------------------------------------------------
# Sesión
# ---------------------------------------------------------------------------


def _ser_equipo() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(config.settings.secret_key, salt="tb-sess-v4")


def _ser_cliente() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(config.settings.secreto_clientes, salt="tb-cli-v4")


def make_session_cookie(user: Usuario, pendientes: list[str] | tuple[str, ...] = ()) -> tuple[str, str, int]:
    """(nombre de cookie, token, max_age). Equipo: `tb_sess`; clientes: `tb_cli`."""
    if user.rol == "cliente":
        return COOKIE_CLIENTE, _ser_cliente().dumps({"u": user.usuario, "k": "cliente"}), MAX_AGE_PORTAL
    ahora = int(time.time())
    datos = {"u": user.usuario, "r": user.rol, "i": ahora, "a": ahora, "p": list(pendientes)}
    return COOKIE_EQUIPO, _ser_equipo().dumps(datos), MAX_AGE_INTERNO


def renovar_token(datos: dict) -> str:
    return _ser_equipo().dumps({**datos, "a": int(time.time())})


def leer_sesion_equipo(token: str | None) -> dict | None:
    """Datos de la sesión de equipo si es válida: firma, 12 h desde la última actividad y, para G y A,
    menos de 30 min de inactividad."""
    if not token:
        return None
    try:
        datos = _ser_equipo().loads(token, max_age=MAX_AGE_INTERNO)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(datos, dict) or "u" not in datos:
        return None
    if datos.get("r") in ROLES_CON_INACTIVIDAD and time.time() - float(datos.get("a", 0)) > INACTIVIDAD_MAX:
        return None
    return datos


def leer_sesion_cliente(token: str | None) -> dict | None:
    if not token:
        return None
    try:
        datos = _ser_cliente().loads(token, max_age=MAX_AGE_PORTAL)
    except (BadSignature, SignatureExpired):
        return None
    return datos if isinstance(datos, dict) and datos.get("k") == "cliente" else None


def read_session_cookie(token: str | None) -> str | None:
    """Compatibilidad: usuario de una cookie de equipo válida."""
    d = leer_sesion_equipo(token)
    return d.get("u") if d else None


@dataclass
class LoginRequired(Exception):
    portal: bool = False


class SinPermiso(Exception):
    """Hay sesión de equipo pero el rol no permite la sección: página 403 dentro del armazón (3.3)."""

    def __init__(self, user: Usuario, roles: list[str] | tuple[str, ...], path: str):
        super().__init__(path)
        self.user = user
        self.roles = list(roles)
        self.path = path


class CompletarCuenta(Exception):
    """La sesión tiene pasos pendientes (cambiar la contraseña temporal o activar el doble factor)."""

    def __init__(self, destino: str):
        super().__init__(destino)
        self.destino = destino


def _activo(u: Usuario | None) -> bool:
    return u is not None and getattr(u, "activo", True) is not False


def current_user(request: Request, session: Session = Depends(get_session)) -> Usuario | None:
    """Usuario de la sesión: la cookie de equipo solo abre roles de equipo y la de cliente solo al cliente."""
    d = leer_sesion_equipo(request.cookies.get(COOKIE_EQUIPO))
    if d:
        u = session.get(Usuario, d["u"])
        if _activo(u) and u.rol != "cliente":
            request.state.sesion = d
            return u
    d = leer_sesion_cliente(request.cookies.get(COOKIE_CLIENTE))
    if d:
        u = session.get(Usuario, d["u"])
        if _activo(u) and u.rol == "cliente":
            return u
    return None


PENDIENTE_DESTINO = {"clave": "/cuenta/seguridad?paso=clave", "2fa": "/cuenta/seguridad?paso=activar"}


def require_roles(*roles: str):
    """Dependencia: exige sesión y uno de los roles indicados.

    Sin sesión del tipo adecuado → `LoginRequired` (404 neutro en el panel, área de clientes en el portal);
    con sesión de equipo y rol sin permiso → `SinPermiso` (pantalla 403 dentro del armazón).
    """

    allowed = set(roles)

    def dependency(request: Request, user: Usuario | None = Depends(current_user)) -> Usuario:
        es_portal = allowed == {"cliente"}
        if user is None or (user.rol == "cliente" and "cliente" not in allowed):
            raise LoginRequired(portal=es_portal)
        sesion = getattr(request.state, "sesion", None) or {}
        pendientes = [p for p in sesion.get("p", []) if p in PENDIENTE_DESTINO]
        if pendientes and not request.url.path.startswith("/cuenta/seguridad"):
            raise CompletarCuenta(PENDIENTE_DESTINO[pendientes[0]])
        if user.rol not in allowed:
            request.state.user = user
            raise SinPermiso(user, [r for r in permisos.TODOS if r in allowed], request.url.path)
        request.state.user = user
        return user

    return dependency


def require_route(path: str):
    return require_roles(*ROUTE_ROLES[path])


def require_seccion(path: str):
    """Roles de cualquier entrada de la tabla `permisos` (también las que no son páginas, como /api/...)."""
    sec = permisos.seccion(path)
    if sec is None:
        raise KeyError(path)
    return require_roles(*sec.roles)


require_route_api = require_seccion


def can_write(user: Usuario, path: str) -> bool:
    return user.rol in WRITE_ROLES.get(path, ROUTE_ROLES.get(path, []))


def ensure_write(user: Usuario, path: str) -> None:
    if not can_write(user, path):
        raise HTTPException(status_code=403, detail="Tu rol solo tiene acceso de lectura.")
