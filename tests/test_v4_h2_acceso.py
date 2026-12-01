"""H2 · Acceso al panel oculto y seguro (v4, sección 4)."""

from __future__ import annotations

import base64
import time

import pytest
from sqlalchemy import select

from tresbarricas import acceso, auth, config, seguridad_web
from tresbarricas.models import IntentoLogin, RegistroActividad, Usuario
from tresbarricas.seguridad import totp

from .conftest import do_login, url_panel


@pytest.fixture(autouse=True)
def _sin_retardo(monkeypatch):
    monkeypatch.setattr(seguridad_web, "RETARDO_FALLO_S", 0.0)


def _404_publico(client, url):
    return client.get(url, follow_redirects=False)


def test_login_y_rutas_de_equipo_sin_sesion_dan_404_neutro(client):
    inexistente = _404_publico(client, "/no-existe-esta-pagina")
    assert inexistente.status_code == 404
    for url in ["/login", "/inicio", "/admin", "/panel", "/administrator", "/wp-admin", "/wp-login.php", "/acceso",
                "/motor", "/pedidos/P26-000001", "/ajustes/usuarios"]:
        r = _404_publico(client, url)
        assert r.status_code == 404, url
        assert abs(len(r.content) - len(inexistente.content)) < 120, url
        assert "Página no encontrada" in r.text
    assert client.post("/login", data={"usuario": "admin", "password": "demo1234"}).status_code == 404
    assert client.get("/api/buscar?q=ca", headers={"Accept": "application/json"}).status_code == 404


def test_ruta_secreta_200_y_formato(client):
    r = client.get(url_panel())
    assert r.status_code == 200 and "Entrar" in r.text
    assert acceso.ruta_secreta().startswith("acceso-") and len(acceso.ruta_secreta()) == len("acceso-") + 10
    for k, v in seguridad_web.CABECERAS_PANEL.items():
        assert r.headers[k] == v
    # la web pública no menciona el panel
    for url in ["/", "/robots.txt", "/sitemap.xml", "/contacto"]:
        t = client.get(url).text
        assert acceso.ruta_secreta() not in t and 'href="/login"' not in t


def test_regenerar_ruta_secreta(client):
    vieja = url_panel()
    nueva = "/" + acceso.regenerar()
    try:
        assert client.get(vieja).status_code == 404
        assert client.get(nueva).status_code == 200
    finally:
        pass


def test_bloqueo_al_sexto_intento(client, session):
    for _ in range(5):
        r = client.post(url_panel(), data={"usuario": "admin", "password": "mala"})
        assert r.status_code == 401 and "Usuario o contraseña no válidos" in r.text
    r = client.post(url_panel(), data={"usuario": "admin", "password": "demo1234"}, follow_redirects=False)
    assert r.status_code == 401 and "Usuario o contraseña no válidos" in r.text  # mismo mensaje
    assert "tb_sess" not in r.cookies
    intentos = session.scalars(select(IntentoLogin).where(IntentoLogin.usuario == "admin")).all()
    assert len(intentos) == 6 and intentos[-1].motivo == "bloqueado"
    acciones = {a.accion for a in session.scalars(select(RegistroActividad).where(RegistroActividad.usuario == "admin"))}
    assert {"login_fallido", "login_bloqueado"} <= acciones
    # otro usuario desde la misma IP sí entra
    assert do_login(client, "gerencia").status_code == 303


def test_totp_vectores_rfc6238():
    s = base64.b32encode(b"12345678901234567890").decode()
    assert totp.codigo(s, 59) == "287082"
    assert totp.codigo(s, 59, 8) == "94287082"
    assert totp.codigo(s, 1111111109, 8) == "07081804"
    assert totp.verificar(s, "287082", 59) and totp.verificar(s, "287082", 59 + 30)  # ventana ±1
    assert not totp.verificar(s, "287082", 59 + 90)
    assert totp.uri("ana", s).startswith("otpauth://totp/3-BARRICAS:ana?secret=")


def test_ofuscacion_firmada():
    s = totp.nuevo_secreto()
    o = totp.ofuscar(s, "ana", "clave")
    assert s not in o and totp.desofuscar(o, "ana", "clave") == s
    assert totp.desofuscar(o, "luis", "clave") is None  # firma ligada al usuario


def _activar_2fa(session, usuario: str) -> tuple[str, list[str]]:
    u = session.get(Usuario, usuario)
    secreto = totp.nuevo_secreto()
    codigos = totp.nuevos_codigos_recuperacion()
    u.totp_secreto = totp.ofuscar(secreto, usuario, config.settings.secreto_enlaces)
    u.totp_activo = True
    u.totp_recuperacion = [totp.hash_recuperacion(c) for c in codigos]
    session.commit()
    return secreto, codigos


def _pre(html: str) -> str:
    return html.split('name="pre" value="')[1].split('"')[0]


def test_segundo_paso_con_codigo_y_recuperacion_de_un_solo_uso(client, session):
    secreto, codigos = _activar_2fa(session, "admin")
    r = client.post(url_panel(), data={"usuario": "admin", "password": "demo1234"})
    assert "Segundo paso" in r.text and "tb_sess" not in client.cookies
    r = client.post(url_panel(), data={"paso": "codigo", "pre": _pre(r.text), "codigo": totp.codigo(secreto)}, follow_redirects=False)
    assert r.status_code == 303 and "tb_sess" in r.cookies
    # Recuperación: sirve una vez
    client.cookies.clear()
    r = client.post(url_panel(), data={"usuario": "admin", "password": "demo1234"})
    r2 = client.post(url_panel(), data={"paso": "codigo", "pre": _pre(r.text), "codigo": codigos[0]}, follow_redirects=False)
    assert r2.status_code == 303
    client.cookies.clear()
    r = client.post(url_panel(), data={"usuario": "admin", "password": "demo1234"})
    r3 = client.post(url_panel(), data={"paso": "codigo", "pre": _pre(r.text), "codigo": codigos[0]}, follow_redirects=False)
    assert r3.status_code == 401
    session.expire_all()
    assert len(session.get(Usuario, "admin").totp_recuperacion) == 7


def test_activar_2fa_desde_la_pantalla(login, session):
    c = login("gerencia")
    r = c.get("/cuenta/seguridad?paso=activar")
    assert "data:image/png;base64," in r.text
    secreto = r.text.split("Escribe esta clave: <code>")[1].split("</code>")[0]
    r = c.post("/cuenta/seguridad/totp/activar", data={"codigo": totp.codigo(secreto)})
    assert r.status_code == 200 and "una sola vez" in r.text
    assert r.text.count("<li><code>") == 8
    session.expire_all()
    u = session.get(Usuario, "gerencia")
    assert u.totp_activo and len(u.totp_recuperacion) == 8 and secreto not in (u.totp_secreto or "")


def test_modo_produccion_obliga_a_gerencia(client, monkeypatch):
    monkeypatch.setenv("BARRICAS_MODO", "produccion")
    config.reload_settings()
    try:
        r = do_login(client, "gerencia")
        assert r.headers["location"] == "/cuenta/seguridad?paso=activar"
        r = client.get("/inicio", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/cuenta/seguridad")
        assert client.get("/cuenta/seguridad?paso=activar").status_code == 200
        # almacén no está obligado
        client.cookies.clear()
        assert do_login(client, "almacen").headers["location"] == "/inicio"
    finally:
        monkeypatch.undo()
        config.reload_settings()


def test_cookie_de_cliente_rechazada_en_el_panel(client):
    do_login(client, "c007")
    assert "tb_cli" in client.cookies and "tb_sess" not in client.cookies
    assert client.get("/inicio", follow_redirects=False).status_code == 404
    # una cookie de cliente con el nombre de la de equipo tampoco vale (otro secreto)
    tok = client.cookies.get("tb_cli")
    client.cookies.clear()
    client.cookies.set("tb_sess", tok)
    assert client.get("/inicio", follow_redirects=False).status_code == 404


def test_cookie_de_equipo_con_atributos(client):
    r = do_login(client, "almacen")
    sc = r.headers["set-cookie"].lower()
    assert "tb_sess=" in sc and "httponly" in sc and "samesite=lax" in sc and "max-age=43200" in sc


def test_inactividad_de_30_min_para_gerencia(monkeypatch):
    class U:
        usuario, rol = "gerencia", "gerencia"

    _, tok, _ = auth.make_session_cookie(U())
    assert auth.leer_sesion_equipo(tok) is not None
    real = time.time
    monkeypatch.setattr(auth.time, "time", lambda: real() + 31 * 60)
    assert auth.leer_sesion_equipo(tok) is None
    U.rol = "almacen"
    _, tok2, _ = auth.make_session_cookie(U())
    assert auth.leer_sesion_equipo(tok2) is not None  # almacén no cierra por inactividad


def test_csrf(login):
    c = login("gerencia")
    # token incorrecto → 403
    r = c.post("/ajustes/copias", data={"csrf": "falso"})
    assert r.status_code == 403
    # origen cruzado sin token → 403
    r = c.post("/ajustes/copias", headers={"Origin": "https://malicioso.example"})
    assert r.status_code == 403
    # token correcto (el de la página) → OK
    html = c.get("/ajustes/copias").text
    token = html.split('name="csrf-token" content="')[1].split('"')[0]
    assert c.post("/ajustes/copias", data={"csrf": token}, follow_redirects=False).status_code == 303


def test_usuarios_alta_baja_rol_y_restablecer(login, session):
    g = login("gerencia")
    r = g.post("/ajustes/usuarios", data={"usuario": "nuevo1", "nombre": "Persona Nueva", "rol": "comercial", "clave": ""})
    assert "Contraseña temporal para" in r.text
    temporal = r.text.split("Contraseña temporal para <strong>nuevo1</strong>: <code>")[1].split("</code>")[0]
    session.expire_all()
    u = session.get(Usuario, "nuevo1")
    assert u.activo and u.debe_cambiar_clave
    # entra y se le obliga a cambiar la clave
    c2 = login.__self__ if hasattr(login, "__self__") else None
    from fastapi.testclient import TestClient

    from tresbarricas.web.app import app

    with TestClient(app) as otro:
        r = do_login(otro, "nuevo1", temporal)
        assert r.headers["location"] == "/cuenta/seguridad?paso=clave"
        assert otro.get("/inicio", follow_redirects=False).status_code == 303
        otro.post("/cuenta/seguridad/clave", data={"actual": temporal, "nueva": "clave-larga-123", "repetir": "clave-larga-123"})
        assert otro.get("/inicio").status_code == 200
    g.post("/ajustes/usuarios/nuevo1/rol", data={"rol": "almacen"})
    g.post("/ajustes/usuarios/nuevo1/baja")
    session.expire_all()
    u = session.get(Usuario, "nuevo1")
    assert u.rol == "almacen" and not u.activo  # baja lógica: sigue existiendo
    # gerencia no puede darse de baja si es la única
    r = g.post("/ajustes/usuarios/gerencia/baja", follow_redirects=True)
    assert "única persona con tu rol" in r.text
    session.expire_all()
    assert session.get(Usuario, "gerencia").activo
    assert login("almacen").get("/ajustes/usuarios").status_code == 403
    del c2
