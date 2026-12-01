"""v4 · H2: seguridad de la cuenta (contraseña y doble factor), usuarios (gerencia) y ruta secreta del panel.

`router_entrada` monta `/{ruta}` (GET y POST) y debe incluirse el **último**: cualquier segmento que no sea
la ruta secreta vigente responde con la misma página 404 que una URL inexistente.
"""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import acceso, audit, auth, config
from ..db import get_session
from ..models import Usuario
from ..seguridad import totp
from . import permisos
from .routes_auth import _poner_cookie, entrada_get, entrada_post
from .templating import render

router = APIRouter()
router_entrada = APIRouter()

MIN_CLAVE = 10
ROLES_ASIGNABLES = ["gerencia", "administracion", "almacen", "comercial", "conductor"]


def _sesion(request: Request) -> dict:
    return getattr(request.state, "sesion", None) or {}


def _quitar_pendiente(request: Request, resp, user: Usuario, paso: str):
    pend = [p for p in _sesion(request).get("p", []) if p != paso]
    return _poner_cookie(resp, user, pend)


# ---------------------------------------------------------------------------
# Seguridad de la cuenta
# ---------------------------------------------------------------------------


@router.get("/cuenta/seguridad")
def cuenta(request: Request, paso: str = "", user: Usuario = Depends(auth.require_seccion("/cuenta/seguridad")), session: Session = Depends(get_session)):
    qr = secreto = None
    if paso == "activar" and not user.totp_activo:
        secreto = totp.nuevo_secreto()
        user.totp_secreto = totp.ofuscar(secreto, user.usuario, config.settings.secreto_enlaces)
        session.commit()
        qr = totp.qr_data_uri(totp.uri(user.usuario, secreto))
    pend = _sesion(request).get("p", [])
    return render(request, "interno/cuenta_seguridad.html", paso=paso, qr=qr, secreto=secreto, pendientes=pend,
                  recomendado=config.settings.modo == "demo" and user.rol in ("gerencia", "administracion") and not user.totp_activo,
                  obligatorio=config.settings.modo == "produccion" and user.rol in ("gerencia", "administracion"),
                  quedan=len(user.totp_recuperacion or []), mensaje_ok=request.query_params.get("ok"),
                  mensaje_error=request.query_params.get("error"))


@router.post("/cuenta/seguridad/clave")
def cambiar_clave(request: Request, actual: str = Form(""), nueva: str = Form(""), repetir: str = Form(""),
                  user: Usuario = Depends(auth.require_seccion("/cuenta/seguridad")), session: Session = Depends(get_session)):
    if not auth.verify_password(actual, user.password_hash, user.password_salt):
        return RedirectResponse("/cuenta/seguridad?paso=clave&error=La contraseña actual no es correcta", status_code=303)
    if len(nueva) < MIN_CLAVE or nueva != repetir:
        return RedirectResponse(f"/cuenta/seguridad?paso=clave&error=La nueva contraseña debe tener al menos {MIN_CLAVE} caracteres y coincidir", status_code=303)
    user.password_hash, user.password_salt = auth.hash_password(nueva)
    user.debe_cambiar_clave = False
    audit.log(session, user.usuario, "cambio_clave", f"usuario:{user.usuario}")
    session.commit()
    return _quitar_pendiente(request, RedirectResponse("/cuenta/seguridad?ok=Contraseña cambiada", status_code=303), user, "clave")


@router.post("/cuenta/seguridad/totp/activar")
def activar_totp(request: Request, codigo: str = Form(""), user: Usuario = Depends(auth.require_seccion("/cuenta/seguridad")), session: Session = Depends(get_session)):
    secreto = totp.desofuscar(user.totp_secreto or "", user.usuario, config.settings.secreto_enlaces)
    if user.totp_activo or not secreto:
        return RedirectResponse("/cuenta/seguridad?paso=activar", status_code=303)
    if not totp.verificar(secreto, codigo):
        qr = totp.qr_data_uri(totp.uri(user.usuario, secreto))
        return render(request, "interno/cuenta_seguridad.html", status_code=422, paso="activar", qr=qr, secreto=secreto,
                      pendientes=_sesion(request).get("p", []), mensaje_error="El código no coincide. Comprueba la hora del móvil y prueba otra vez.",
                      quedan=0, recomendado=False, obligatorio=False)
    codigos = totp.nuevos_codigos_recuperacion()
    user.totp_activo = True
    user.totp_recuperacion = [totp.hash_recuperacion(c) for c in codigos]
    audit.log(session, user.usuario, "totp_activado", f"usuario:{user.usuario}")
    session.commit()
    resp = render(request, "interno/cuenta_codigos.html", codigos=codigos)
    return _quitar_pendiente(request, resp, user, "2fa")


@router.post("/cuenta/seguridad/totp/desactivar")
def desactivar_totp(password: str = Form(""), codigo: str = Form(""), user: Usuario = Depends(auth.require_seccion("/cuenta/seguridad")), session: Session = Depends(get_session)):
    secreto = totp.desofuscar(user.totp_secreto or "", user.usuario, config.settings.secreto_enlaces)
    if not (auth.verify_password(password, user.password_hash, user.password_salt) and secreto and totp.verificar(secreto, codigo)):
        return RedirectResponse("/cuenta/seguridad?error=Contraseña o código no válidos", status_code=303)
    if config.settings.modo == "produccion" and user.rol in ("gerencia", "administracion"):
        return RedirectResponse("/cuenta/seguridad?error=En producción el doble factor es obligatorio para tu rol", status_code=303)
    user.totp_activo, user.totp_secreto, user.totp_recuperacion = False, None, None
    audit.log(session, user.usuario, "totp_desactivado", f"usuario:{user.usuario}")
    session.commit()
    return RedirectResponse("/cuenta/seguridad?ok=Doble factor desactivado", status_code=303)


@router.post("/cuenta/seguridad/totp/regenerar")
def regenerar_codigos(request: Request, codigo: str = Form(""), user: Usuario = Depends(auth.require_seccion("/cuenta/seguridad")), session: Session = Depends(get_session)):
    secreto = totp.desofuscar(user.totp_secreto or "", user.usuario, config.settings.secreto_enlaces)
    if not (user.totp_activo and secreto and totp.verificar(secreto, codigo)):
        return RedirectResponse("/cuenta/seguridad?error=Código no válido", status_code=303)
    codigos = totp.nuevos_codigos_recuperacion()
    user.totp_recuperacion = [totp.hash_recuperacion(c) for c in codigos]
    audit.log(session, user.usuario, "totp_codigos_regenerados", f"usuario:{user.usuario}")
    session.commit()
    return render(request, "interno/cuenta_codigos.html", codigos=codigos)


# ---------------------------------------------------------------------------
# Usuarios (solo gerencia, 4.6)
# ---------------------------------------------------------------------------

requiere_usuarios = auth.require_route("/ajustes/usuarios")


def _clave_temporal() -> str:
    return secrets.token_urlsafe(9)[:12]


@router.get("/ajustes/usuarios")
def usuarios(request: Request, user: Usuario = Depends(requiere_usuarios), session: Session = Depends(get_session)):
    lista = session.scalars(select(Usuario).where(Usuario.rol != "cliente").order_by(Usuario.rol, Usuario.usuario)).all()
    return render(request, "interno/ajustes_usuarios.html", usuarios=lista, roles=ROLES_ASIGNABLES, min_clave=MIN_CLAVE,
                  mensaje_ok=request.query_params.get("ok"), mensaje_error=request.query_params.get("error"),
                  temporal=request.query_params.get("temporal"), para=request.query_params.get("para"))


def _objetivo(session: Session, nombre: str) -> Usuario:
    u = session.get(Usuario, nombre)
    if u is None or u.rol == "cliente":
        raise HTTPException(404)
    return u


def _unico_de_su_rol(session: Session, u: Usuario) -> bool:
    n = session.scalar(select(func.count()).select_from(Usuario).where(Usuario.rol == u.rol, Usuario.activo.is_(True)))
    return (n or 0) <= 1


@router.post("/ajustes/usuarios")
def alta_usuario(usuario: str = Form(""), nombre: str = Form(""), rol: str = Form(""), clave: str = Form(""),
                 user: Usuario = Depends(requiere_usuarios), session: Session = Depends(get_session)):
    usuario = usuario.strip().lower()
    if not usuario.replace("_", "").replace(".", "").isalnum() or len(usuario) > 32 or rol not in ROLES_ASIGNABLES or not nombre.strip():
        return RedirectResponse("/ajustes/usuarios?error=Datos no válidos: usuario (letras y números), nombre y rol", status_code=303)
    if session.get(Usuario, usuario) is not None:
        return RedirectResponse("/ajustes/usuarios?error=Ese usuario ya existe", status_code=303)
    generada = not clave
    if generada:
        clave = _clave_temporal()
    elif len(clave) < MIN_CLAVE:
        return RedirectResponse(f"/ajustes/usuarios?error=La contraseña debe tener al menos {MIN_CLAVE} caracteres", status_code=303)
    h, s = auth.hash_password(clave)
    session.add(Usuario(usuario=usuario, nombre=nombre.strip()[:160], rol=rol, password_hash=h, password_salt=s, activo=True, debe_cambiar_clave=True))
    audit.log(session, user.usuario, "alta_usuario", f"usuario:{usuario}", rol=rol)
    session.commit()
    extra = f"&temporal={clave}&para={usuario}" if generada else ""
    return RedirectResponse(f"/ajustes/usuarios?ok=Usuario {usuario} creado{extra}", status_code=303)


@router.post("/ajustes/usuarios/{nombre}/{accion}")
def accion_usuario(nombre: str, accion: str, rol: str = Form(""), user: Usuario = Depends(requiere_usuarios), session: Session = Depends(get_session)):
    u = _objetivo(session, nombre)
    if accion == "baja":
        if u.usuario == user.usuario and _unico_de_su_rol(session, u):
            return RedirectResponse("/ajustes/usuarios?error=No puedes darte de baja: eres la única persona con tu rol", status_code=303)
        u.activo = False
        audit.log(session, user.usuario, "baja_usuario", f"usuario:{u.usuario}")
        msg = f"{u.usuario} dado de baja (no se borra)"
    elif accion == "reactivar":
        u.activo = True
        audit.log(session, user.usuario, "reactivar_usuario", f"usuario:{u.usuario}")
        msg = f"{u.usuario} reactivado"
    elif accion == "rol":
        if rol not in ROLES_ASIGNABLES:
            raise HTTPException(422, "Rol no válido.")
        if u.usuario == user.usuario and rol != u.rol and _unico_de_su_rol(session, u):
            return RedirectResponse("/ajustes/usuarios?error=No puedes quitarte el rol: eres la única persona con él", status_code=303)
        audit.log(session, user.usuario, "cambio_rol", f"usuario:{u.usuario}", antes=u.rol, despues=rol)
        u.rol = rol
        msg = f"Rol de {u.usuario}: {permisos.ROL_NOMBRE[rol]}"
    elif accion == "clave":
        temporal = _clave_temporal()
        u.password_hash, u.password_salt = auth.hash_password(temporal)
        u.debe_cambiar_clave = True
        audit.log(session, user.usuario, "restablecer_clave", f"usuario:{u.usuario}")
        session.commit()
        return RedirectResponse(f"/ajustes/usuarios?ok=Contraseña temporal creada&temporal={temporal}&para={u.usuario}", status_code=303)
    elif accion == "2fa":
        u.totp_activo, u.totp_secreto, u.totp_recuperacion = False, None, None
        audit.log(session, user.usuario, "totp_restablecido", f"usuario:{u.usuario}")
        msg = f"Doble factor de {u.usuario} restablecido"
    else:
        raise HTTPException(404)
    session.commit()
    return RedirectResponse(f"/ajustes/usuarios?ok={msg}", status_code=303)


# ---------------------------------------------------------------------------
# Ruta secreta: /{ruta} (montada la última)
# ---------------------------------------------------------------------------


def _es_secreta(ruta: str) -> bool:
    return secrets.compare_digest(ruta, acceso.ruta_secreta())


@router_entrada.get("/{ruta}")
def entrada(ruta: str, request: Request, next: str = ""):
    if not _es_secreta(ruta):
        raise HTTPException(404)
    return entrada_get(request, next)


@router_entrada.post("/{ruta}")
def entrada_enviar(ruta: str, request: Request, usuario: str = Form(""), password: str = Form(""), next: str = Form(""),
                   paso: str = Form(""), pre: str = Form(""), codigo: str = Form(""), session: Session = Depends(get_session)):
    if not _es_secreta(ruta):
        raise HTTPException(404)
    return entrada_post(request, session, usuario, password, next, paso, pre, codigo)


# ---------------------------------------------------------------------------
# Ajustes › Acceso y enlaces (gerencia, 5.3)
# ---------------------------------------------------------------------------

requiere_acceso = auth.require_route("/ajustes/acceso")


def datos_acceso(request: Request) -> dict:
    from .. import red

    bp = red.base_publica(request)
    t = red.tunel_activo()
    return {
        "base": bp,
        "tunel": t,
        "ip_lan": red.ip_lan(),
        "ruta_panel": acceso.url_panel(),
        "ruta_desde_entorno": acceso.desde_entorno(),
        "url_visor": acceso.url_visor(),
        "visor_desde_entorno": bool(__import__("os").environ.get("BARRICAS_URL_VISOR")),
    }


@router.get("/ajustes/acceso")
def ajustes_acceso(request: Request, comprobar: str = "", user: Usuario = Depends(requiere_acceso), session: Session = Depends(get_session)):
    from .. import red

    d = datos_acceso(request)
    visor_ok = red.comprobar_url(d["url_visor"] + "/") if (comprobar and d["url_visor"]) else None
    enlaces = []
    try:
        from ..routing_v3 import enlaces as enlaces_mod

        enlaces = enlaces_mod.activos(session)
    except ImportError:
        pass
    return render(request, "interno/ajustes_acceso.html", visor_ok=visor_ok, enlaces=enlaces, **d,
                  mensaje_ok=request.query_params.get("ok"), mensaje_error=request.query_params.get("error"))


@router.post("/ajustes/acceso/regenerar")
def ajustes_regenerar(user: Usuario = Depends(requiere_acceso), session: Session = Depends(get_session)):
    try:
        nueva = acceso.regenerar()
    except RuntimeError as exc:
        return RedirectResponse(f"/ajustes/acceso?error={exc}", status_code=303)
    audit.log(session, user.usuario, "ruta_admin_regenerada", "acceso")
    session.commit()
    return RedirectResponse(f"/ajustes/acceso?ok=Nueva dirección del panel: /{nueva}. La anterior ya no funciona.", status_code=303)


@router.post("/ajustes/acceso/visor")
def ajustes_visor(url_visor: str = Form(""), user: Usuario = Depends(requiere_acceso), session: Session = Depends(get_session)):
    url_visor = url_visor.strip().rstrip("/")
    if url_visor and not url_visor.startswith("https://"):
        return RedirectResponse("/ajustes/acceso?error=La URL del visor debe empezar por https://", status_code=303)
    acceso.guardar_url_visor(url_visor)
    audit.log(session, user.usuario, "url_visor", "acceso", url=url_visor)
    session.commit()
    return RedirectResponse("/ajustes/acceso?ok=URL del visor guardada", status_code=303)
