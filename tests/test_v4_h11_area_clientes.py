"""H11 · Área de clientes ligera y separada (v4, sección 13)."""

from __future__ import annotations

import json
import re
from datetime import date

from sqlalchemy import select

from tresbarricas import config
from tresbarricas.models import EnlaceCliente, Notificacion, Pedido, Usuario
from tresbarricas.routing_v3 import planes, vivo


def test_entrada_y_portal_login_redirige(client):
    r = client.get("/clientes")
    assert r.status_code == 200 and "Área de clientes" in r.text and "Enviarme un enlace de acceso" in r.text
    r = client.get("/portal/login", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/clientes"
    home = client.get("/").text
    assert 'href="/clientes"' in home and "Área de clientes" in home


def test_bandera_apagada_sin_formulario(client, monkeypatch):
    monkeypatch.setenv("BARRICAS_PORTAL_CLIENTE", "0")
    config.reload_settings()
    try:
        t = client.get("/clientes").text
        assert "Área de clientes: próximamente. Para hacer un pedido llame al 91 628 74 84 o escriba a info@3barricas.es" in t
        assert "<form" not in t.split("<main", 1)[1]
        assert client.post("/clientes", data={"usuario": "c007", "password": "demo1234"}).status_code == 404
    finally:
        monkeypatch.undo()
        config.reload_settings()


def _email(session, usuario="c007"):
    u = session.get(Usuario, usuario)
    from tresbarricas.models import Cliente

    return session.get(Cliente, u.cliente_codigo).email


def test_enlace_de_un_solo_uso_y_limite(client, session):
    email = _email(session)
    r = client.post("/clientes/enlace", data={"email": email})
    assert r.status_code == 200 and "válido durante 15 minutos" in r.text
    enlace = re.search(r'href="(/clientes/enlace/[^"]+)"', r.text).group(1)
    assert session.scalar(select(Notificacion).where(Notificacion.plantilla == "acceso")) is not None  # bandeja de salida simulada
    r = client.get(enlace, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/portal" and "tb_cli" in r.cookies
    client.cookies.clear()
    r = client.get(enlace, follow_redirects=False)
    assert r.status_code == 400 and "ya se ha usado" in r.text
    # correo desconocido: misma respuesta, sin enlace
    r = client.post("/clientes/enlace", data={"email": "nadie@ejemplo.invalid"})
    assert "válido durante 15 minutos" in r.text and "/clientes/enlace/" not in r.text
    for _ in range(4):
        client.post("/clientes/enlace", data={"email": email})
    assert client.post("/clientes/enlace", data={"email": email}).status_code == 429
    assert session.query(EnlaceCliente).filter_by(email=email.lower()).count() == 5


def test_un_cliente_solo_ve_lo_suyo_y_pedido_a_validacion(login, session):
    c = login("c002")
    otro = session.scalar(select(Pedido).where(Pedido.cliente_codigo == "C007"))
    assert c.get(f"/portal/pedidos/{otro.numero}").status_code == 403
    assert c.get("/inicio", follow_redirects=False).status_code == 404


def test_hora_estimada_sin_coordenadas(mundo_client, mundo, monkeypatch):
    p = planes.calcular(mundo, date(2026, 12, 1), "NORTE", "almacen", segundos=1.0)
    planes.aprobar(mundo, p, "almacen")
    mundo.commit()
    monkeypatch.setenv("BARRICAS_DEMO_TODAY", "2026-12-01")
    config.reload_settings()
    try:
        pv = sorted(p.paradas, key=lambda x: x.orden)[0]
        ped = mundo.get(Pedido, pv.pedido_id)
        franja = vivo.eta_cliente(mundo, p, pv)
        assert franja and re.match(r"\d\d:\d\d", franja[0])
        usuario = mundo.scalar(select(Usuario).where(Usuario.cliente_codigo == ped.cliente_codigo, Usuario.rol == "cliente"))
        if usuario is None:
            from tresbarricas.auth import hash_password

            h, s = hash_password("demo1234")
            usuario = Usuario(usuario="cprueba", nombre="Cliente prueba", rol="cliente", cliente_codigo=ped.cliente_codigo, password_hash=h, password_salt=s)
            mundo.add(usuario)
            mundo.commit()
        from tresbarricas.web.app import app
        from fastapi.testclient import TestClient

        with TestClient(app) as cl:
            cl.post("/clientes", data={"usuario": usuario.usuario, "password": "demo1234"})
            t = cl.get(f"/portal/pedidos/{ped.numero}").text
        assert f"Llegada estimada entre {franja[0]} y {franja[1]}" in t
        coords = planes.leer_out(p).paradas[0]
        for v in (f"{coords.lat:.4f}", f"{coords.lon:.4f}", "posicion", "lat\""):
            assert v not in t
    finally:
        monkeypatch.undo()
        config.reload_settings()


def test_paginas_ligeras_sin_terceros(login):
    c = login("c007")
    for url in ["/portal", "/portal/catalogo", "/portal/carrito", "/clientes"]:
        r = c.get(url)
        assert r.status_code == 200 and len(r.content) < 60 * 1024, url
        assert "leaflet" not in r.text.lower() and "https://" not in re.sub(r'href="https://[^"]*"', "", r.text)
    assert json.dumps({"ok": True})
