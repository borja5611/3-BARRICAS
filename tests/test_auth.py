"""F1 · Acceso interno y de portal (adaptado a la v4: entrada por la ruta secreta, /login desconectado)."""

from sqlalchemy import select

from tresbarricas import db
from tresbarricas.models import RegistroActividad

from .conftest import do_login, url_panel


def test_login_interno_correcto(client):
    r = do_login(client, "admin")
    assert r.status_code == 303
    assert r.headers["location"] == "/inicio"
    assert client.get("/inicio").status_code == 200


def test_login_interno_incorrecto(client):
    r = client.post(url_panel(), data={"usuario": "admin", "password": "mala"})
    assert r.status_code == 401
    assert "Usuario o contraseña no válidos" in r.text
    assert "tb_sess" not in client.cookies


def test_login_interno_rechaza_clientes(client):
    r = client.post(url_panel(), data={"usuario": "c007", "password": "demo1234"})
    assert r.status_code == 401
    assert "Usuario o contraseña no válidos" in r.text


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
    assert "demo1234" in client.get(url_panel()).text
    assert "c007" in client.get("/portal/login").text  # redirige a /clientes


def test_sin_sesion_404_neutro(client):
    r = client.get("/inicio", follow_redirects=False)
    assert r.status_code == 404


def test_rol_incorrecto_403(client):
    do_login(client, "conductor1")
    assert client.get("/inicio").status_code == 403


def test_login_y_logout_registrados(client):
    do_login(client, "gerencia")
    client.post("/logout")
    with db.session_scope() as s:
        acciones = [r.accion for r in s.scalars(select(RegistroActividad).where(RegistroActividad.usuario == "gerencia"))]
    assert "login" in acciones and "logout" in acciones
