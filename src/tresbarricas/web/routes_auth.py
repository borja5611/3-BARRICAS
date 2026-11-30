"""Acceso interno (/login), acceso de clientes (/portal/login) y salida."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from .. import audit, auth
from ..db import get_session
from .templating import render

router = APIRouter()


def _login_response(user, destino: str) -> RedirectResponse:
    token, max_age = auth.make_session_cookie(user)
    resp = RedirectResponse(destino, status_code=303)
    resp.set_cookie(auth.COOKIE_NAME, token, max_age=max_age, httponly=True, samesite="lax")
    return resp


@router.get("/login")
def login_form(request: Request, next: str = ""):
    return render(request, "interno/login.html", next=next)


@router.post("/login")
def login(
    request: Request,
    usuario: str = Form(""),
    password: str = Form(""),
    next: str = Form(""),
    session: Session = Depends(get_session),
):
    user = auth.authenticate(session, usuario, password)
    if user is None or user.rol == "cliente":
        audit.log(session, usuario or "anonimo", "login_fallido", "acceso_interno")
        session.commit()
        error = (
            "Los clientes acceden por el portal."
            if user is not None
            else "Usuario o contraseña incorrectos."
        )
        return render(request, "interno/login.html", status_code=401, error=error, usuario=usuario, next=next)
    audit.log(session, user.usuario, "login", "acceso_interno")
    session.commit()
    destino = next if next.startswith("/") and not next.startswith("//") else auth.home_for(user.rol)
    return _login_response(user, destino)


@router.get("/portal/login")
def portal_login_form(request: Request):
    return render(request, "portal/login.html")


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
    session.commit()
    return _login_response(user, "/portal")


@router.post("/logout")
def logout(request: Request, session: Session = Depends(get_session)):
    username = auth.read_session_cookie(request.cookies.get(auth.COOKIE_NAME))
    user = session.get(auth.Usuario, username) if username else None
    destino = "/portal/login" if user is not None and user.rol == "cliente" else "/login"
    if user is not None:
        audit.log(session, user.usuario, "logout", "sesion")
        session.commit()
    resp = RedirectResponse(destino, status_code=303)
    resp.delete_cookie(auth.COOKIE_NAME)
    return resp
