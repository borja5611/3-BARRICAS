"""F14 · Guion de la demo (17.2) automatizado con httpx (TestClient)."""

import base64
import io
import re

from PIL import Image, ImageDraw
from sqlalchemy import select

from tresbarricas.logistics import plan_dia
from tresbarricas.models import AltaCliente, Documento, MensajeEntrante, Notificacion, Pedido


def _firma() -> str:
    img = Image.new("RGBA", (300, 100), (255, 255, 255, 0))
    ImageDraw.Draw(img).line([(10, 60), (120, 20), (220, 80), (290, 30)], fill=(0, 0, 0, 255), width=4)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _lineas(*pares):
    form = {}
    for i, (cod, b) in enumerate(pares):
        form[f"art_{i}"] = cod
        form[f"bultos_{i}"] = str(b)
    return form


def test_guion_demo(client, login, session, albaranes_demo):
    # 1. Web pública
    client.cookies.clear()
    assert "¿Eres mayor de 18 años?" in client.get("/").text
    client.post("/edad", data={"respuesta": "si", "volver": "/"})
    assert client.get("/").text.count('class="bodega-card"') == 12
    assert "PROTOS ROBLE" in client.get("/bodegas/pro").text
    cat = client.get("/catalogo?bodega=PIT&tipo=tinto").text
    assert "PITTACUM" in cat and "€" not in cat
    r = client.post(
        "/hazte-cliente",
        data={"nombre_local": "Bar Guion Demo", "tipo": "bar", "contacto": "Eva", "telefono": "+34600000555", "email": "eva@demo.invalid",
              "direccion": "Calle Demo 1", "municipio": "Madrid", "acepta_privacidad": "1"},
    )
    assert "Gracias. Te llamaremos en 1 día laborable." in r.text

    # 2. Portal como c007: repetir último pedido y enviar
    c = login("c007")
    inicio = c.get("/portal").text
    assert "miércoles 2 de diciembre" in inicio and "18:00" in inicio
    carrito = c.post("/portal/repetir", follow_redirects=True).text
    assert "Se entregará el miércoles 2 de diciembre (pedido antes de las 18:00)" in carrito
    campos = dict(re.findall(r'name="(b:\d{5})" type="number" min="0" max="999" value="(\d+)"', carrito))
    r = c.post("/portal/carrito", data={**campos, "accion": "enviar"}, follow_redirects=False)
    numero_portal = r.headers["location"].split("/")[-1].split("?")[0]
    session.expire_all()
    p_portal = session.scalar(select(Pedido).where(Pedido.numero == numero_portal))
    assert p_portal.canal == "portal" and p_portal.fecha_entrega.isoformat() == "2026-12-02"

    # 3. Interno como admin: bandeja
    a = login("admin")
    assert "Cargados 12 mensajes" in a.post("/pedidos/bandeja/demo", follow_redirects=True).text
    ms = session.scalars(select(MensajeEntrante).order_by(MensajeEntrante.id)).all()
    m = {f"M{i + 1:02d}": x for i, x in enumerate(ms)}
    a.post(f"/pedidos/bandeja/{m['M01'].id}/crear", data={**_lineas(("05010", 2), ("20101", 1)), "fecha": "2026-12-02", "confirmar": "1"})
    a.post(f"/pedidos/bandeja/{m['M09'].id}/crear", data={**_lineas(("10199", 4), ("20401", 2)), "fecha": "2026-12-03", "confirmar": "1"})
    assert "Petición de aclaración" in a.post(f"/pedidos/bandeja/{m['M06'].id}/aclaracion", follow_redirects=True).text
    session.expire_all()
    p_m01 = session.get(Pedido, session.get(MensajeEntrante, m["M01"].id).pedido_id)
    assert p_m01.estado == "CONFIRMADO"
    vista_m10 = a.get(f"/pedidos/bandeja/{m['M10'].id}").text
    assert "P07" in vista_m10 and "Unir con" in vista_m10
    destino = re.search(r'name="pedido_id" value="(\d+)"', vista_m10).group(1)
    r = a.post(f"/pedidos/bandeja/{m['M10'].id}/unir", data={**_lineas(("10211", 1)), "pedido_id": destino}, follow_redirects=True)
    assert "Mensaje unido al pedido" in r.text
    r = a.post(f"/pedidos/bandeja/{m['M04'].id}/descartar", data={"crear_alta": "1"}, follow_redirects=True)
    assert "solicitud de alta" in r.text
    assert "+34600000099" in a.get("/altas").text
    assert len(session.scalars(select(AltaCliente)).all()) == 2

    # 4. Como almacén: escenarios y plan
    al = login("almacen")
    r = al.post("/v2/rutas/escenarios/calcular", follow_redirects=True)
    assert "Reparto a demanda (actual)" in r.text and "Días fijos por zona" in r.text
    r = al.post("/v2/rutas/plan/calcular", data={"fecha": "2026-12-02"}, follow_redirects=True)
    assert "Plan calculado" in r.text
    plan = plan_dia.plan_de(session, p_portal.fecha_entrega)
    session.refresh(plan)
    movible = next((x for x in plan.paradas if x.vehiculo_codigo and x.cliente.zona_codigo != "CEN"), None)
    if movible is not None:
        destino_v = "FB" if movible.vehiculo_codigo == "FA" else "FA"
        r = al.post(f"/v2/rutas/plan/{plan.id}/mover", data={"parada_id": str(movible.id), "destino": f"{destino_v}:1"}, follow_redirects=True)
        assert "Parada movida" in r.text or "superaría" in r.text
    r = al.post(f"/v2/rutas/plan/{plan.id}/aprobar", follow_redirects=True)
    assert "avisos de franja en la bandeja de salida" in r.text
    assert "llegamos a Restaurante Olavide Demo" in al.get("/avisos?plantilla=franja").text

    # 5. Conductor: voy de camino y entrega con firma del pedido de Olavide
    session.expire_all()
    plan = plan_dia.plan_de(session, p_portal.fecha_entrega)
    par = next(x for x in plan.paradas if x.cliente_codigo == "C007" and x.vehiculo_codigo)
    cond = login("conductor1" if par.vehiculo_codigo == "FA" else "conductor2")
    hoja = cond.get("/conductor").text
    assert "Esta app no registra tu ubicación." in hoja and "Restaurante Olavide Demo" in hoja
    assert "Aviso enviado" in cond.post(f"/conductor/parada/{par.id}/camino", follow_redirects=True).text
    form = {f"cajas:{lp.articulo_codigo}": str(lp.bultos) for lp in par.pedido.lineas}
    form.update({"receptor": "Encargado Olavide", "firma": _firma(), "incidencia": "ninguna"})
    r = cond.post(f"/conductor/parada/{par.id}/entregar", data=form, follow_redirects=True)
    assert "Entrega registrada" in r.text
    session.expire_all()
    assert session.scalars(select(Notificacion).where(Notificacion.plantilla == "entregado", Notificacion.cliente_codigo == "C007")).first()
    numero_entregado = session.get(Pedido, par.pedido_id).numero
    cp = login("c007")
    assert "Descargar albarán digital" in cp.get(f"/portal/pedidos/{numero_entregado}").text
    assert cp.get(f"/portal/pedidos/{numero_entregado}/albaran.pdf").content[:5] == b"%PDF-"

    # 6. Albaranes en papel: cargar 20 y corregir ALB-0011
    a = login("admin")
    assert "12 validados sin intervención y 8 a revisión" in a.post("/documentos/demo", follow_redirects=True).text
    doc11 = next(d for d in session.scalars(select(Documento)) if d.fichero.endswith("ALB-0011.png"))
    html = a.get(f"/documentos/{doc11.id}").text
    campos = dict(re.findall(r'name="(f:[^"]+)" value="([^"]*)"', html))
    campos.update({"f:lineas[3].cod": "10210", "firma_visible": "1", "f:firma.presente": "1"})
    assert "Corregido por persona" in a.post(f"/documentos/{doc11.id}/corregir", data=campos, follow_redirects=True).text

    # 7. Gerencia: Cliente 360 y asistente
    g = login("gerencia")
    assert "En riesgo: 47 días sin pedir" in g.get("/clientes/C004").text
    assert "Caída de compra −55 %" in g.get("/clientes/C011").text
    assert "Ha dejado de comprar Protos" in g.get("/clientes/C017").text
    r = g.post("/asistente", data={"pregunta": "¿Qué clientes estamos perdiendo?"})
    assert "C004" in r.text and "Datos usados" in r.text
    r = g.post("/asistente", data={"pregunta": "¿Cuánto combustible ahorramos con días fijos por zona?"})
    assert "Con días fijos por zona se ahorrarían" in r.text and "Datos usados" in r.text
