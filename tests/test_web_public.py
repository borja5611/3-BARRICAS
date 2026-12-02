"""F3 · Web pública (sección 8)."""

import json
import re

from sqlalchemy import select

from tresbarricas.models import AltaCliente, TareaComercial

RUTAS = [
    "/",
    "/bodegas",
    "/bodegas/pro",
    "/bodegas/protos",
    "/bodegas/moe",
    "/catalogo",
    "/catalogo?bodega=PIT&tipo=tinto",
    "/hazte-cliente",
    "/contacto",
    "/privacidad",
    "/aviso-legal",
    "/cookies",
    "/robots.txt",
    "/sitemap.xml",
]


def _aceptar_edad(client):
    r = client.post("/edad", data={"respuesta": "si", "volver": "/"}, follow_redirects=False)
    assert r.status_code == 303
    assert client.cookies.get("edad_ok") == "1"


def test_verificacion_de_edad(client):
    r = client.get("/catalogo")
    assert r.status_code == 200
    assert "¿Eres mayor de 18 años?" in r.text
    assert "PETIT PITTACUM" not in r.text  # sin acceso al catálogo
    client.post("/edad", data={"respuesta": "no", "volver": "/catalogo"})
    r = client.get("/catalogo")
    assert "reservado a mayores de 18" in r.text and "PETIT PITTACUM" not in r.text
    _aceptar_edad(client)
    r = client.get("/catalogo")
    assert "PETIT PITTACUM" in r.text and "¿Eres mayor de 18 años?" not in r.text


def test_todas_las_rutas_200_tras_aceptar_edad(client):
    _aceptar_edad(client)
    for ruta in RUTAS:
        r = client.get(ruta)
        assert r.status_code == 200, ruta


def test_sin_precios_en_html(client):
    _aceptar_edad(client)
    for ruta in ["/", "/bodegas", "/bodegas/pit", "/catalogo", "/catalogo?bodega=MOE"]:
        html = client.get(ruta).text
        assert "€" not in html, ruta
        assert "EUR" not in html, ruta
        for precio in ["6,20", "6.20", "39,00", "39.00", "9,80", "14,50"]:
            assert precio not in html, (ruta, precio)


def test_home_contenido(client):
    _aceptar_edad(client)
    html = client.get("/").text
    assert "3BARRICAS" in html
    assert "Grandes bodegas, servidas en tu local en toda la Comunidad de Madrid" in html
    assert "Distribuidor de vino y champagne para hostelería desde Algete" in html
    assert 'href="/clientes"' in html and "Hazte cliente" in html  # v4: área de clientes
    assert html.count('class="bodega-card"') == 12
    assert "Pides antes de las 18:00" in html
    assert "Chamberí" in html and "lunes y miércoles" in html
    assert "91 628 74 84" in html and "info@3barricas.es" in html
    assert "Bebe con moderación. Prohibida la venta a menores de 18 años." in html


def test_json_ld_valido(client):
    html = client.get("/").text
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    data = json.loads(m.group(1))
    assert data["@type"] == "WholesaleStore"
    assert data["address"]["streetAddress"] == "C/ Rafael Pillado Mourelle 6"
    assert data["address"]["postalCode"] == "28110"
    assert data["telephone"] == "+34916287484"


def test_seo_por_pagina(client):
    _aceptar_edad(client)
    titulos = set()
    for ruta in ["/", "/bodegas", "/bodegas/pro", "/catalogo", "/contacto", "/hazte-cliente"]:
        html = client.get(ruta).text
        t = re.search(r"<title>(.*?)</title>", html).group(1)
        assert re.search(r'<meta name="description" content="[^"]{20,}">', html), ruta
        titulos.add(t)
    assert len(titulos) == 6
    sm = client.get("/sitemap.xml").text
    assert "/bodegas/pro" in sm and "/catalogo" in sm
    assert "Sitemap:" in client.get("/robots.txt").text


def test_legales_borrador(client):
    for ruta in ["/privacidad", "/aviso-legal", "/cookies"]:
        assert "BORRADOR — revisar con asesoría" in client.get(ruta).text
    assert "Horario: a confirmar" in client.get("/contacto").text


def test_solo_cookies_tecnicas(client):
    r = client.get("/")
    assert "set-cookie" not in r.headers
    assert "google" not in r.text.lower() and "analytics" not in r.text.lower()


def test_imagen_producto_webp(client):
    r = client.get("/img/productos/05011.webp")
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    assert r.content[:4] == b"RIFF" and r.content[8:12] == b"WEBP"


def test_alta_crea_alta_y_tarea(client, session):
    _aceptar_edad(client)
    datos = {
        "nombre_local": "Bar Prueba Demo",
        "tipo": "bar",
        "contacto": "Ana Demo",
        "telefono": "+34600000123",
        "email": "prueba@demo.invalid",
        "direccion": "Calle Falsa 1",
        "municipio": "Madrid",
        "mensaje": "Quiero tarifa",
        "acepta_privacidad": "1",
    }
    r = client.post("/hazte-cliente", data=datos)
    assert r.status_code == 200
    assert "Gracias. Te llamaremos en 1 día laborable." in r.text
    alta = session.scalars(select(AltaCliente)).one()
    assert alta.nombre_local == "Bar Prueba Demo" and alta.estado == "nueva" and alta.acepta_privacidad
    tarea = session.scalars(select(TareaComercial).where(TareaComercial.tipo == "alta")).one()
    assert "Bar Prueba Demo" in tarea.motivo


def test_alta_exige_privacidad(client, session):
    datos = {
        "nombre_local": "Bar X",
        "tipo": "bar",
        "contacto": "X",
        "telefono": "1",
        "email": "x@demo.invalid",
        "direccion": "C",
        "municipio": "M",
    }
    r = client.post("/hazte-cliente", data=datos)
    assert r.status_code == 422
    assert "privacidad" in r.text
    assert session.scalars(select(AltaCliente)).first() is None
