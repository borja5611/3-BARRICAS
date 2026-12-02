"""F6 · Portal B2B (9.3): precio con tarifa, repetir pedido, aislamiento entre clientes."""

from decimal import Decimal

from sqlalchemy import select

from tresbarricas.models import Cliente, IncidenciaPedido, Notificacion, Pedido


def _ultimo(session, cliente):
    return session.scalar(
        select(Pedido)
        .where(Pedido.cliente_codigo == cliente, Pedido.estado.notin_(["BORRADOR"]))
        .order_by(Pedido.creado_en.desc(), Pedido.id.desc())
    )


def test_precio_con_descuento_de_tarifa(login):
    c = login("c002")  # T2: 8 %
    html = c.get("/portal/catalogo").text
    assert "5,70 € / botella" in html  # 6,20 × 0,92
    assert "68,40 € la caja" in html  # 12 × 5,70
    c = login("c019")  # T0: sin descuento
    assert "6,20 € / botella" in c.get("/portal/catalogo").text
    c = login("c007")  # T1: 5 %
    assert "9,31 € / botella" in c.get("/portal/catalogo").text  # 9,80 × 0,95


def test_inicio_portal(login):
    c = login("c007")
    html = c.get("/portal").text
    assert "Hola, Restaurante Olavide Demo" in html
    assert "Repetir mi último pedido" in html
    assert "18:00" in html


def test_repetir_y_enviar_pedido(login, session):
    ultimo = _ultimo(session, "C007")
    esperado = {lp.articulo_codigo: lp.bultos for lp in ultimo.lineas}
    c = login("c007")
    r = c.post("/portal/repetir", follow_redirects=True)
    assert r.status_code == 200 and "Se entregará el" in r.text and "(pedido antes de las 18:00)" in r.text
    session.expire_all()
    borrador = session.scalar(select(Pedido).where(Pedido.cliente_codigo == "C007", Pedido.estado == "BORRADOR"))
    assert {lp.articulo_codigo: lp.bultos for lp in borrador.lineas} == esperado
    form = {f"b:{k}": str(v) for k, v in esperado.items()}
    form["accion"] = "enviar"
    r = c.post("/portal/carrito", data=form, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(f"/portal/pedidos/{borrador.numero}")
    session.expire_all()
    p = session.get(Pedido, borrador.id)
    assert p.canal == "portal"
    assert p.estado in {"CONFIRMADO", "PENDIENTE_CONFIRMACION"}
    if sum(esperado.values()) >= 3:
        assert p.estado == "PENDIENTE_CONFIRMACION"  # v4 (13): el portal nunca confirma solo
        assert p.fecha_entrega.isoformat() == "2026-12-02"  # CHA: lunes y miércoles
    assert c.get(f"/portal/pedidos/{p.numero}").status_code == 200


def test_anadir_al_carrito_y_precio(login, session):
    c = login("c002")
    c.post("/portal/carrito/anadir", data={"codigo": "05011", "bultos": "2"})
    c.post("/portal/carrito/anadir", data={"codigo": "05011", "bultos": "1"})
    b = session.scalar(select(Pedido).where(Pedido.cliente_codigo == "C002", Pedido.estado == "BORRADOR"))
    assert len(b.lineas) == 1 and b.lineas[0].bultos == 3
    assert b.lineas[0].precio_unidad == Decimal("5.70")
    assert b.importe_base == Decimal("205.20")  # 36 × 5,70
    html = c.get("/portal/carrito").text
    assert "3 cajas" in html


def test_aviso_minimo_en_carrito(login):
    c = login("c019")
    c.post("/portal/carrito/anadir", data={"codigo": "20201", "bultos": "1"})
    assert "por debajo del mínimo de 3 cajas" in c.get("/portal/carrito").text


def test_aislamiento_entre_clientes(login, session):
    pedido_c007 = _ultimo(session, "C007")
    c = login("c002")
    assert c.get(f"/portal/pedidos/{pedido_c007.numero}").status_code == 403
    assert c.get(f"/portal/pedidos/{pedido_c007.numero}/albaran.pdf").status_code == 403
    r = c.post("/portal/incidencia", data={"numero": pedido_c007.numero, "tipo": "falta", "nota": "x"})
    assert r.status_code == 403
    html = c.get("/portal").text
    assert "Olavide" not in html
    # Los internos no entran al portal ni los clientes a lo interno
    assert c.get("/inicio").status_code == 404  # v4: la cookie de cliente nunca abre el panel (404 neutro)
    c2 = login("admin")
    assert c2.get("/portal").status_code == 403


def test_incidencia_de_cliente(login, session):
    p = _ultimo(session, "C007")
    assert p.estado == "ENTREGADO"
    c = login("c007")
    r = c.post("/portal/incidencia", data={"numero": p.numero, "tipo": "rotura", "nota": "1 botella rota"})
    assert r.status_code == 200 and "Revisaremos tu incidencia y te propondremos un abono." in r.text
    inc = session.scalars(select(IncidenciaPedido).where(IncidenciaPedido.pedido_id == p.id)).one()
    assert inc.regla == "CLI" and inc.estado == "abierta"
    n = session.scalars(select(Notificacion).where(Notificacion.plantilla == "incidencia")).one()
    assert n.texto == f"3Barricas: hemos registrado tu incidencia sobre {p.numero}. Te contestamos hoy."


def test_datos_y_consentimiento(login, session):
    c = login("c007")
    assert "Acepto recibir avisos de servicio por WhatsApp" in c.get("/portal/datos").text
    c.post("/portal/datos", data={})
    session.expire_all()
    assert session.get(Cliente, "C007").acepta_avisos is False
    c.post("/portal/datos", data={"acepta_avisos": "1"})
    session.expire_all()
    assert session.get(Cliente, "C007").acepta_avisos is True


def test_pwa(client):
    assert client.get("/portal/manifest.webmanifest").json()["start_url"] == "/portal"
    assert "geolocation" not in client.get("/sw.js").text
