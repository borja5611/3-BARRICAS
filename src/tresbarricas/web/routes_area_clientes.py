"""Área de clientes ligera y separada (v4, H11, sección 13).

- Entrada en `/clientes` (discreta en el pie de la web y botón «Área de clientes» en la portada). El portal
  `/portal` se conserva y `/portal/login` lleva aquí.
- `BARRICAS_PORTAL_CLIENTE=0` → «Área de clientes: próximamente…» sin formulario.
- Usuario y contraseña, o «Enviarme un enlace de acceso»: enlace firmado de un solo uso (15 min, sal
  `cliente-v4`). En demo no se envía correo: se muestra en pantalla y se guarda en la bandeja de salida.
  Como mucho 5 solicitudes por correo y hora. Para no revelar qué correos existen, la respuesta es la misma.
- Sin Leaflet ni JS de terceros; páginas de menos de 60 KB.
"""

from __future__ import annotations

import hashlib
import time

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, auth, config
from ..db import get_session
from ..models import Cliente, EnlaceCliente, Notificacion, Usuario
from .templating import render

router = APIRouter()
SAL = "cliente-v4"
CADUCIDAD_S = 15 * 60
MAX_POR_HORA = 5
PROXIMAMENTE = "Área de clientes: próximamente. Para hacer un pedido llame al 91 628 74 84 o escriba a info@3barricas.es"
RESPUESTA_ENLACE = "Si ese correo es de un cliente, le hemos enviado un enlace de acceso válido durante 15 minutos."


def _ser() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(config.settings.secreto_clientes, salt=SAL)


def _huella(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def _cliente_logueado(request: Request, session: Session) -> Usuario | None:
    d = auth.leer_sesion_cliente(request.cookies.get(auth.COOKIE_CLIENTE))
    if not d:
        return None
    u = session.get(Usuario, d["u"])
    return u if u is not None and u.rol == "cliente" and getattr(u, "activo", True) else None


def _form(request: Request, status_code: int = 200, **ctx):
    if not config.settings.portal_cliente:
        return render(request, "portal/area_clientes.html", status_code=status_code, proximamente=PROXIMAMENTE)
    return render(request, "portal/area_clientes.html", status_code=status_code, demo=config.settings.modo == "demo", **ctx)


def entrada(request: Request, session: Session | None = None):
    """GET /clientes sin sesión de equipo (la ruta está en routes_customers para resolver el choque de 3.6)."""
    if session is not None and config.settings.portal_cliente and _cliente_logueado(request, session) is not None:
        return RedirectResponse("/portal", status_code=303)
    return _form(request)


@router.post("/clientes")
def entrar(request: Request, usuario: str = Form(""), password: str = Form(""), session: Session = Depends(get_session)):
    if not config.settings.portal_cliente:
        raise HTTPException(404)
    from .routes_auth import _login_response

    user = auth.authenticate(session, usuario, password)
    if user is None or user.rol != "cliente":
        audit.log(session, usuario or "anonimo", "login_fallido", "area_clientes")
        session.commit()
        return _form(request, status_code=401, error="Usuario o contraseña incorrectos.", usuario=usuario)
    audit.log(session, user.usuario, "login", "area_clientes")
    user.ultimo_acceso = config.now()
    session.commit()
    return _login_response(user, "/portal")


@router.post("/clientes/enlace")
def pedir_enlace(request: Request, email: str = Form(""), session: Session = Depends(get_session)):
    if not config.settings.portal_cliente:
        raise HTTPException(404)
    email = (email or "").strip().lower()[:160]
    hace_una_hora = time.time() - 3600
    recientes = session.scalar(select(func.count()).select_from(EnlaceCliente).where(EnlaceCliente.email == email, EnlaceCliente.creado_ts >= hace_una_hora)) or 0
    if recientes >= MAX_POR_HORA:
        return _form(request, status_code=429, error="Has pedido demasiados enlaces. Espera un poco o entra con tu usuario y contraseña.")
    cliente = session.scalar(select(Cliente).where(func.lower(Cliente.email) == email)) if email else None
    user = session.scalar(select(Usuario).where(Usuario.cliente_codigo == cliente.codigo, Usuario.rol == "cliente")) if cliente else None
    token = _ser().dumps({"u": user.usuario if user else "", "e": email, "n": time.time_ns()})
    session.add(EnlaceCliente(email=email, usuario=user.usuario if user else None, token_hash=_huella(token), creado_ts=time.time()))
    enlace = None
    if user is not None:
        enlace = f"/clientes/enlace/{token}"
        texto = f"3Barricas: entra en tu área de clientes con este enlace (válido 15 min, un solo uso): {enlace}"
        session.add(Notificacion(cliente_codigo=cliente.codigo, canal="email", plantilla="acceso", categoria_meta="utility", texto=texto,
                                 creada_en=config.now(), estado="enviada_simulada", relacion=f"usuario:{user.usuario}"))
        audit.log(session, "sistema", "enlace_acceso_cliente", f"cliente:{cliente.codigo}")
    session.commit()
    # En demo se muestra el enlace (no se envía correo real). En producción, el mismo mensaje sin enlace.
    return _form(request, mensaje_ok=RESPUESTA_ENLACE, enlace_demo=enlace if config.settings.modo == "demo" else None)


@router.get("/clientes/enlace/{token}")
def usar_enlace(token: str, request: Request, session: Session = Depends(get_session)):
    from .routes_auth import _login_response

    try:
        datos = _ser().loads(token, max_age=CADUCIDAD_S)
    except (BadSignature, SignatureExpired):
        return _form(request, status_code=400, error="El enlace ha caducado o no es válido. Pide uno nuevo.")
    e = session.scalar(select(EnlaceCliente).where(EnlaceCliente.token_hash == _huella(token)))
    if e is None or e.usado_ts is not None or not datos.get("u"):
        return _form(request, status_code=400, error="Este enlace ya se ha usado o no es válido. Pide uno nuevo.")
    user = session.get(Usuario, datos["u"])
    if user is None or user.rol != "cliente":
        return _form(request, status_code=400, error="Este enlace no es válido.")
    e.usado_ts = time.time()
    audit.log(session, user.usuario, "login", "area_clientes_enlace")
    user.ultimo_acceso = config.now()
    session.commit()
    return _login_response(user, "/portal")
