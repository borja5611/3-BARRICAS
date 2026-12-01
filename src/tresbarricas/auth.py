"""Autenticación: contraseñas con scrypt, sesión en cookie firmada y control de roles."""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from . import config
from .db import get_session
from .models import Usuario
from .web import permisos

COOKIE_NAME = "tb_sesion"
MAX_AGE_INTERNO = 8 * 3600
MAX_AGE_PORTAL = 30 * 24 * 3600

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
    if user is None or not verify_password(password or "", user.password_hash, user.password_salt):
        return None
    return user


# ---------------------------------------------------------------------------
# Sesión
# ---------------------------------------------------------------------------


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(config.settings.secret_key, salt="tb-sesion")


def make_session_cookie(user: Usuario) -> tuple[str, int]:
    kind = "portal" if user.rol == "cliente" else "interno"
    token = _serializer().dumps({"u": user.usuario, "k": kind})
    return token, MAX_AGE_PORTAL if kind == "portal" else MAX_AGE_INTERNO


def read_session_cookie(token: str | None) -> str | None:
    if not token:
        return None
    s = _serializer()
    try:
        data = s.loads(token, max_age=MAX_AGE_PORTAL)
    except (BadSignature, SignatureExpired):
        return None
    if data.get("k") == "interno":
        try:
            s.loads(token, max_age=MAX_AGE_INTERNO)
        except (BadSignature, SignatureExpired):
            return None
    return data.get("u")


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


def current_user(request: Request, session: Session = Depends(get_session)) -> Usuario | None:
    username = read_session_cookie(request.cookies.get(COOKIE_NAME))
    if not username:
        return None
    return session.get(Usuario, username)


def require_roles(*roles: str):
    """Dependencia: exige sesión y uno de los roles indicados (si no, 403)."""

    allowed = set(roles)

    def dependency(request: Request, user: Usuario | None = Depends(current_user)) -> Usuario:
        if user is None:
            raise LoginRequired(portal=request.url.path.startswith("/portal"))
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
