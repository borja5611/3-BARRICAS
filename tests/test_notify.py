"""F11 · Avisos (12): consentimiento, bandeja de salida y ninguna petición HTTP saliente."""

import ast
import json
import socket
from pathlib import Path

import pytest
from sqlalchemy import select

from tresbarricas import config
from tresbarricas.models import Cliente, Notificacion
from tresbarricas.notify import outbox, providers, templates

SRC = Path(__file__).resolve().parents[1] / "src" / "tresbarricas"


def test_sin_consentimiento_omitida(session):
    assert session.get(Cliente, "C005").acepta_avisos is False
    n = outbox.notificar(session, "C005", "incidencia", relacion="pedido:1", numero="P26-000001")
    assert n.estado == "omitida_sin_consentimiento"
    n2 = outbox.notificar(session, "C007", "incidencia", relacion="pedido:2", numero="P26-000002")
    assert n2.estado == "en_bandeja"
    # Cada aviso queda como JSON en data/outbox/{fecha}/{id}.json
    for x in (n, n2):
        f = config.settings.outbox_dir / x.creada_en.date().isoformat() / f"{x.id}.json"
        data = json.loads(f.read_text(encoding="utf-8"))
        assert data["estado"] == x.estado and data["simulado"] is True and data["categoria_meta"] == "utility"


def test_remitente_desconocido_omitido(session):
    n = outbox.notificar(session, None, "aclaracion", dudas="x")
    assert n.estado == "omitida_sin_consentimiento"


def test_plantillas_literales():
    assert templates.render("recibido", numero="P26-000009", cajas=4, fecha_larga="miércoles 2 de diciembre") == (
        "3Barricas: hemos recibido tu pedido P26-000009 (4 cajas). Te lo llevamos el miércoles 2 de diciembre."
    )
    assert templates.render("franja", fecha_corta="02/12", local="Bar X", inicio="09:10", fin="09:50") == (
        "3Barricas: mañana 02/12 llegamos a Bar X entre las 09:10 y las 09:50."
    )
    assert set(templates.PLANTILLAS) == {"recibido", "aclaracion", "franja", "en_camino", "entregado", "incidencia"}


def test_whatsapp_cloud_sin_implementar():
    with pytest.raises(NotImplementedError):
        providers.WhatsAppCloudProvider().send(None)
    assert isinstance(providers.get_provider(), providers.OutboxProvider)


def test_coste_estimado(session):
    assert outbox.coste_estimado(100) == pytest.approx(1.66)


def test_ningun_modulo_hace_peticiones_http_salientes():
    """Solo los proveedores opcionales `anthropic` importan un cliente de red, y lo hacen dentro de la función."""
    prohibidos = {"requests", "urllib.request", "http.client", "httpx", "httpx2", "aiohttp", "socket", "smtplib"}
    permitidos_anthropic = {
        SRC / "delivery" / "documents" / "providers.py",
        SRC / "orders" / "parser.py",
        SRC / "assistant" / "agent.py",
        SRC / "calls" / "clasificar.py",  # v3: clasificación opcional de llamadas con `anthropic`
    }
    # v3 (regla 0.9): las descargas permitidas (comandos `datos-*` y entrenador) pasan por un único
    # módulo, que importa el cliente HTTP dentro de sus funciones; la validación opcional con Google
    # Routes (6.5) hace lo mismo.
    descargas_v3 = {SRC / "descargas.py", SRC / "geo" / "providers.py"}
    # v4 (5.1 y 5.3): `red.py` consulta la IP local con `socket` (sin enviar paquetes) y comprueba el visor
    # publicado con `httpx` solo cuando la persona pulsa «Comprobar»; ambos, importados dentro de funciones.
    red_v4 = {SRC / "red.py"}
    for py in SRC.rglob("*.py"):
        arbol = ast.parse(py.read_text(encoding="utf-8"))
        for nodo in ast.walk(arbol):
            nombres = []
            if isinstance(nodo, ast.Import):
                nombres = [a.name for a in nodo.names]
            elif isinstance(nodo, ast.ImportFrom) and nodo.module:
                nombres = [nodo.module]
            for n in nombres:
                if py in descargas_v3 and n == "httpx":
                    assert nodo.col_offset > 0, py  # import perezoso
                    continue
                if py in red_v4 and n in {"httpx", "socket"}:
                    assert nodo.col_offset > 0, py  # import perezoso
                    continue
                assert n not in prohibidos and not n.startswith("urllib.request"), (py, n)
                if n == "anthropic":
                    assert py in permitidos_anthropic, py
                    # importado de forma perezosa dentro de una función, nunca al cargar el módulo
                    assert nodo.col_offset > 0, py


def test_flujo_completo_sin_red(login, session, monkeypatch, albaranes_demo):
    """Con los sockets bloqueados, el flujo de avisos funciona entero (todo va a la bandeja local)."""

    def bloqueado(*a, **k):
        raise AssertionError("Intento de conexión de red")

    monkeypatch.setattr(socket.socket, "connect", bloqueado)
    monkeypatch.setattr(socket, "create_connection", bloqueado)
    c = login("admin")
    c.post("/pedidos/bandeja/demo")
    c.post("/documentos/demo")
    assert c.get("/avisos").status_code == 200
    from tresbarricas.orders import intake
    from tresbarricas.models import MensajeEntrante

    m = session.scalars(select(MensajeEntrante).order_by(MensajeEntrante.id)).first()
    intake.crear_pedido(session, m, [("05010", 2), ("20101", 1)], "admin")
    session.commit()
    assert session.scalars(select(Notificacion).where(Notificacion.plantilla == "recibido")).all()


def test_pantalla_avisos(login, session):
    outbox.notificar(session, "C007", "incidencia", relacion="pedido:9", numero="P26-000009")
    outbox.notificar(session, "C005", "incidencia", relacion="pedido:8", numero="P26-000008")
    session.commit()
    c = login("almacen")
    r = c.get("/avisos")
    assert r.status_code == 200 and "Coste estimado" in r.text and "verificar tarifa vigente" in r.text
    r = c.get("/avisos?cliente=C007")
    assert "Conversación con Restaurante Olavide Demo" in r.text
    assert "omitida sin consentimiento" in c.get("/avisos?estado=omitida_sin_consentimiento").text
    n = session.scalars(select(Notificacion).where(Notificacion.cliente_codigo == "C007")).first()
    r = c.post(f"/avisos/{n.id}/enviado", follow_redirects=True)
    assert "No ha salido ningún mensaje" in r.text
    assert c.post(f"/avisos/{n.id}/enviado").status_code == 409
    assert login("comercial").get("/avisos").status_code == 403
