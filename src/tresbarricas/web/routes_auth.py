"""Acceso de equipo por la ruta secreta (v4, H2), acceso de clientes y salida.

- `/login` deja de servir a equipo: `login_form` y `login` se conservan pero ya no están montadas; la
  entrada vive en `/<ruta_secreta>` (ver `routes_acceso.py`, que monta `entrada_get`/`entrada_post` al final).
- Endurecida: límite de 5 fallos por IP y usuario en 15 min, 400 ms de retardo por fallo, mensaje único,
  doble factor (TOTP) en un segundo paso y auditoría de cada entrada, fallo, bloqueo y salida.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from .. import acceso, audit, auth, config, seguridad_web
from ..db import get_session
from ..seguridad import totp
from .templating import render

router = APIRouter()

PRE_MAX_AGE = 300  # el segundo paso caduca a los 5 min


def _poner_cookie(resp, user, pendientes=()):
    nombre, token, max_age = auth.make_session_cookie(user, pendientes)
    resp.set_cookie(nombre, token, max_age=max_age, httponly=True, samesite="lax", secure=seguridad_web.cookie_segura(), path="/")
    return resp


def _login_response(user, destino: str, pendientes=()) -> RedirectResponse:
    return _poner_cookie(RedirectResponse(destino, status_code=303), user, pendientes)


def _pre() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(config.settings.secret_key, salt="tb-2fa-paso")


def _destino_seguro(next_: str, user) -> str:
    if next_.startswith("/") and not next_.startswith("//") and next_ != acceso.url_panel():
        return next_
    return auth.home_for(user.rol)


def pendientes_de(user) -> list[str]:
    p = []
    if getattr(user, "debe_cambiar_clave", False):
        p.append("clave")
    if config.settings.modo == "produccion" and user.rol in ("gerencia", "administracion") and not getattr(user, "totp_activo", False):
        p.append("2fa")
    return p


def _form(request: Request, status_code: int = 200, **ctx):
    return render(request, "interno/login.html", status_code=status_code, accion=acceso.url_panel(), demo=config.settings.modo == "demo", **ctx)


def _fallo(request: Request, session: Session, usuario: str, motivo: str, next_: str = "", status_code: int = 401):
    ip = seguridad_web.ip_de(request)
    seguridad_web.registrar_intento(session, ip, usuario, False, motivo)
    audit.log(session, usuario or "anonimo", "login_fallido", "acceso_interno", motivo=motivo, ip=ip)
    if seguridad_web.fallos_recientes(session, ip, usuario) == seguridad_web.MAX_FALLOS:
        audit.log(session, usuario or "anonimo", "login_bloqueado", "acceso_interno", ip=ip, minutos=seguridad_web.VENTANA_MIN)
    session.commit()
    seguridad_web.retardo_fallo()
    return _form(request, status_code=status_code, error=seguridad_web.MENSAJE_FALLO, usuario=usuario, next=next_)


def _entrar(request: Request, session: Session, user, next_: str):
    ip = seguridad_web.ip_de(request)
    seguridad_web.registrar_intento(session, ip, user.usuario, True, "ok")
    user.ultimo_acceso = config.now()
    audit.log(session, user.usuario, "login", "acceso_interno", ip=ip)
    session.commit()
    pend = pendientes_de(user)
    destino = auth.PENDIENTE_DESTINO[pend[0]] if pend else _destino_seguro(next_, user)
    return _login_response(user, destino, pend)


def entrada_get(request: Request, next: str = ""):
    return _form(request, next=next)


def entrada_post(request: Request, session: Session, usuario: str, password: str, next_: str, paso: str, pre: str, codigo: str):
    ip = seguridad_web.ip_de(request)
    if paso == "codigo":
        try:
            nombre = _pre().loads(pre, max_age=PRE_MAX_AGE)
        except (BadSignature, SignatureExpired):
            return _form(request, status_code=401, error="El paso de verificación ha caducado. Vuelve a entrar.")
        user = session.get(auth.Usuario, nombre)
        if user is None or not getattr(user, "totp_activo", False) or seguridad_web.bloqueado(session, ip, nombre):
            return _fallo(request, session, nombre, "bloqueado" if user is not None else "desconocido", next_)
        secreto = totp.desofuscar(user.totp_secreto or "", user.usuario, config.settings.secreto_enlaces)
        ok = bool(secreto) and totp.verificar(secreto, codigo)
        if not ok and len((codigo or "").strip()) >= 10:
            resto = totp.usar_recuperacion(user.totp_recuperacion, codigo)
            if resto is not None:
                user.totp_recuperacion = resto
                audit.log(session, user.usuario, "totp_recuperacion_usada", "acceso_interno", quedan=len(resto))
                ok = True
        if not ok:
            seguridad_web.registrar_intento(session, ip, nombre, False, "totp")
            audit.log(session, nombre, "login_fallido", "acceso_interno", motivo="totp", ip=ip)
            session.commit()
            seguridad_web.retardo_fallo()
            return render(request, "interno/login_codigo.html", status_code=401, accion=acceso.url_panel(), pre=pre, next=next_,
                          error="Código no válido. Prueba con el siguiente código o con uno de recuperación.")
        return _entrar(request, session, user, next_)
    usuario = (usuario or "").strip().lower()
    if seguridad_web.bloqueado(session, ip, usuario):
        return _fallo(request, session, usuario, "bloqueado", next_)
    user = auth.authenticate(session, usuario, password)
    if user is None or user.rol == "cliente":
        return _fallo(request, session, usuario, "clave" if user is None else "cliente", next_)
    if getattr(user, "totp_activo", False):
        return render(request, "interno/login_codigo.html", accion=acceso.url_panel(), pre=_pre().dumps(user.usuario), next=next_)
    return _entrar(request, session, user, next_)


# ---------------------------------------------------------------------------
# Código conservado de la v3: ya no se monta en /login (v4, 4.2)
# ---------------------------------------------------------------------------


def login_form(request: Request, next: str = ""):  # pragma: no cover - desconectada
    return entrada_get(request, next)


def login(request: Request, usuario: str = Form(""), password: str = Form(""), next: str = Form(""),
          session: Session = Depends(get_session)):  # pragma: no cover - desconectada
    return entrada_post(request, session, usuario, password, next, "", "", "")


# ---------------------------------------------------------------------------
# Acceso de clientes (hasta H11) y salida
# ---------------------------------------------------------------------------


@router.get("/portal/login")
def portal_login_form(request: Request):
    """v4 (13): la entrada del cliente es /clientes (la plantilla antigua se conserva)."""
    return RedirectResponse("/clientes", status_code=301)


@router.post("/portal/login")
def portal_login(
    request: Request,
    usuario: str = Form(""),
    password: str = Form(""),
    session: Session = Depends(get_session),
):
    user = auth.authenticate(session, usuario, password)
    if user is None or user.rol != "cliente":
        audit.log(session, usuario or "anonimo", "login_fallido", "acceso_portal")
        session.commit()
        return render(
            request,
            "portal/login.html",
            status_code=401,
            error="Usuario o contraseña incorrectos.",
            usuario=usuario,
        )
    audit.log(session, user.usuario, "login", "acceso_portal")
    user.ultimo_acceso = config.now()
    session.commit()
    return _login_response(user, "/portal")


@router.post("/logout")
def logout(request: Request, session: Session = Depends(get_session)):
    d = auth.leer_sesion_equipo(request.cookies.get(auth.COOKIE_EQUIPO))
    c = auth.leer_sesion_cliente(request.cookies.get(auth.COOKIE_CLIENTE))
    nombre = (d or {}).get("u") or (c or {}).get("u")
    if nombre:
        audit.log(session, nombre, "logout", "sesion")
        session.commit()
    destino = acceso.url_panel() if d else ("/clientes" if c else "/")
    resp = RedirectResponse(destino, status_code=303)
    if d:
        resp.delete_cookie(auth.COOKIE_EQUIPO, path="/")
    if c and not d:
        resp.delete_cookie(auth.COOKIE_CLIENTE, path="/")
    return resp
