"""F1 · Acceso interno y de portal."""

from sqlalchemy import select

from tresbarricas import db
from tresbarricas.models import RegistroActividad

from .conftest import do_login


def test_login_interno_correcto(client):
    r = do_login(client, "admin")
    assert r.status_code == 303
    assert r.headers["location"] == "/inicio"
    assert client.get("/inicio").status_code == 200


def test_login_interno_incorrecto(client):
    r = client.post("/login", data={"usuario": "admin", "password": "mala"})
    assert r.status_code == 401
    assert "incorrectos" in r.text
    assert "tb_sesion" not in client.cookies


def test_login_interno_rechaza_clientes(client):
    r = client.post("/login", data={"usuario": "c007", "password": "demo1234"})
    assert r.status_code == 401


def test_login_portal_correcto(client):
    r = do_login(client, "c007")
    assert r.status_code == 303
    assert r.headers["location"] == "/portal"


def test_login_portal_incorrecto(client):
    r = client.post("/portal/login", data={"usuario": "c007", "password": "mala"})
    assert r.status_code == 401
    r = client.post("/portal/login", data={"usuario": "admin", "password": "demo1234"})
    assert r.status_code == 401


def test_conductor_va_a_su_app(client):
    r = do_login(client, "conductor1")
    assert r.headers["location"] == "/conductor"


def test_login_muestra_usuarios_demo(client):
    assert "demo1234" in client.get("/login").text
    assert "c007" in client.get("/portal/login").text


def test_sin_sesion_redirige_a_login(client):
    r = client.get("/inicio", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/login")


def test_rol_incorrecto_403(client):
    do_login(client, "conductor1")
    assert client.get("/inicio").status_code == 403


def test_login_y_logout_registrados(client):
    do_login(client, "gerencia")
    client.post("/logout")
    with db.session_scope() as s:
        acciones = [r.accion for r in s.scalars(select(RegistroActividad).where(RegistroActividad.usuario == "gerencia"))]
    assert "login" in acciones and "logout" in acciones
