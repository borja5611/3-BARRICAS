"""F10 · App del conductor y albarán digital (11.1–11.2)."""

import base64
import io
from datetime import date
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import func, select

from tresbarricas.delivery import epod
from tresbarricas.logistics import plan_dia
from tresbarricas.models import Cliente, Entrega, EntregaHistorica, Notificacion, Pedido
from tresbarricas.orders import pipeline
from tresbarricas.web.templating import STATIC_DIR


def _firma_png() -> str:
    img = Image.new("RGBA", (300, 100), (255, 255, 255, 0))
    from PIL import ImageDraw

    ImageDraw.Draw(img).line([(10, 50), (100, 20), (200, 80), (290, 30)], fill=(0, 0, 0, 255), width=4)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


@pytest.fixture()
def plan_aprobado(session):
    c = session.get(Cliente, "C007")
    p = pipeline.crear_pedido(session, c, [("05010", 2), ("20101", 1)], "telefono", "admin", confirmar_ahora=True)
    plan = plan_dia.calcular(session, date(2026, 12, 2), "almacen")
    plan_dia.aprobar(session, plan, "almacen")
    session.commit()
    par = next(x for x in plan.paradas if x.pedido_id == p.id)
    return plan, par, p


def _login_conductor(login, par):
    return login("conductor1" if par.vehiculo_codigo == "FA" else "conductor2")


def test_sin_geolocalizacion_en_static():
    vendor = Path(STATIC_DIR) / "vendor"
    for f in Path(STATIC_DIR).rglob("*"):
        if vendor in f.parents:
            continue  # Leaflet (terceros) trae `map.locate`, que nunca se llama (ver test siguiente)
        if f.name == "gps_conductor.js":
            # v4 (9.1): el GPS del reparto existe, pero solo aquí y tras la pantalla informativa obligatoria
            texto = f.read_text(encoding="utf-8")
            assert "Entendido, activar" in texto and "evaluar" in texto
            continue
        if f.is_file() and f.suffix in {".js", ".html", ".css", ".svg"}:
            assert "geolocation" not in f.read_text(encoding="utf-8").lower(), f
    tpl = Path(STATIC_DIR).parent / "templates"
    for f in tpl.rglob("*.html"):
        assert "geolocation" not in f.read_text(encoding="utf-8").lower(), f


def test_nuestro_codigo_no_usa_locate_de_leaflet():
    tpl = Path(STATIC_DIR).parent / "templates"
    ficheros = [f for f in Path(STATIC_DIR).rglob("*.js") if "vendor" not in f.parts] + list(tpl.rglob("*.html"))
    for f in ficheros:
        texto = f.read_text(encoding="utf-8")
        assert ".locate(" not in texto and "locationfound" not in texto.lower(), f


def test_hoja_del_dia(login, plan_aprobado):
    plan, par, p = plan_aprobado
    c = _login_conductor(login, par)
    r = c.get("/conductor")
    assert r.status_code == 200
    assert "Esta app no registra tu ubicación." in r.text
    assert par.cliente.nombre in r.text and "Voy de camino" in r.text
    assert c.get("/conductor/manifest.webmanifest").json()["start_url"] == "/conductor"


def test_voy_de_camino_y_entrega_con_firma(login, plan_aprobado, session):
    plan, par, p = plan_aprobado
    c = _login_conductor(login, par)
    r = c.post(f"/conductor/parada/{par.id}/camino", headers={"Accept": "application/json"})
    assert r.status_code == 200 and r.json()["ok"]
    session.expire_all()
    assert session.get(Pedido, p.id).estado == "EN_RUTA"
    aviso = session.scalars(select(Notificacion).where(Notificacion.plantilla == "en_camino")).one()
    assert aviso.texto.startswith("3Barricas: vamos de camino. Llegada estimada entre ")
    assert c.get(f"/conductor/parada/{par.id}").status_code == 200
    form = {"cajas:05010": "2", "cajas:20101": "1", "receptor": "Ana Demo", "firma": _firma_png(), "incidencia": "ninguna", "observaciones": ""}
    r = c.post(f"/conductor/parada/{par.id}/entregar", data=form, headers={"Accept": "application/json"})
    assert r.status_code == 200, r.text
    albaran = r.json()["albaran"]
    session.expire_all()
    ent = session.scalars(select(Entrega).where(Entrega.parada_id == par.id)).one()
    assert albaran == f"A26-{ent.id:06d}"
    assert ent.receptor_nombre == "Ana Demo" and ent.cajas_entregadas == 3 and Path(ent.firma_png).exists()
    assert session.get(Pedido, p.id).estado == "ENTREGADO"
    pdf = epod.ruta_pdf(ent)
    assert pdf.exists() and pdf.read_bytes()[:5] == b"%PDF-"
    n = session.scalars(select(Notificacion).where(Notificacion.plantilla == "entregado")).one()
    assert f"pedido {p.numero} entregado a las" in n.texto and f"/portal/pedidos/{p.numero}" in n.texto
    # Se añade al historial
    assert session.scalar(select(func.count()).select_from(EntregaHistorica).where(EntregaHistorica.fecha == date(2026, 12, 2))) == 1
    # El cliente ve el albarán digital en su portal
    cp = login("c007")
    assert "Descargar albarán digital" in cp.get(f"/portal/pedidos/{p.numero}").text
    r = cp.get(f"/portal/pedidos/{p.numero}/albaran.pdf")
    assert r.status_code == 200 and r.content[:5] == b"%PDF-"


def test_entrega_con_falta(login, plan_aprobado, session):
    plan, par, p = plan_aprobado
    c = _login_conductor(login, par)
    form = {"cajas:05010": "1", "cajas:20101": "1", "receptor": "Ana Demo", "firma": _firma_png(), "incidencia": "falta"}
    r = c.post(f"/conductor/parada/{par.id}/entregar", data=form, follow_redirects=True)
    assert "Entrega registrada" in r.text
    session.expire_all()
    assert session.get(Pedido, p.id).estado == "ENTREGADO_CON_INCIDENCIA"
    ent = session.scalars(select(Entrega).where(Entrega.parada_id == par.id)).one()
    assert epod.detalle_entregado(ent) == {"05010": 1, "20101": 1}


def test_ausente_vuelve_a_confirmado(login, plan_aprobado, session):
    plan, par, p = plan_aprobado
    c = _login_conductor(login, par)
    r = c.post(f"/conductor/parada/{par.id}/entregar", data={"incidencia": "ausente", "receptor": "", "firma": ""})
    assert r.status_code in (200, 303)
    session.expire_all()
    ped = session.get(Pedido, p.id)
    assert ped.estado == "CONFIRMADO" and ped.fecha_entrega == date(2026, 12, 7)


def test_entrega_sin_firma_422(login, plan_aprobado):
    plan, par, p = plan_aprobado
    c = _login_conductor(login, par)
    r = c.post(f"/conductor/parada/{par.id}/entregar", data={"receptor": "X", "firma": "", "incidencia": "ninguna"}, headers={"Accept": "application/json"})
    assert r.status_code == 422
    r = c.post(f"/conductor/parada/{par.id}/entregar", data={"receptor": "X", "firma": "data:image/png;base64,AAAA", "incidencia": "ninguna"}, headers={"Accept": "application/json"})
    assert r.status_code == 422


def test_otro_conductor_403(login, plan_aprobado):
    plan, par, p = plan_aprobado
    otro = login("conductor2" if par.vehiculo_codigo == "FA" else "conductor1")
    assert otro.get(f"/conductor/parada/{par.id}").status_code == 403
    assert otro.post(f"/conductor/parada/{par.id}/camino").status_code == 403
    assert otro.get("/inicio").status_code == 403


def test_doble_registro_409(login, plan_aprobado):
    plan, par, p = plan_aprobado
    c = _login_conductor(login, par)
    form = {"cajas:05010": "2", "cajas:20101": "1", "receptor": "Ana", "firma": _firma_png(), "incidencia": "ninguna"}
    assert c.post(f"/conductor/parada/{par.id}/entregar", data=form, headers={"Accept": "application/json"}).status_code == 200
    assert c.post(f"/conductor/parada/{par.id}/entregar", data=form, headers={"Accept": "application/json"}).status_code == 409


def test_exportacion_incluye_albaranes_digitales(login, plan_aprobado):
    plan, par, p = plan_aprobado
    c = _login_conductor(login, par)
    form = {"cajas:05010": "2", "cajas:20101": "1", "receptor": "Ana", "firma": _firma_png(), "incidencia": "ninguna"}
    c.post(f"/conductor/parada/{par.id}/entregar", data=form)
    a = login("admin")
    j = a.get("/exportacion/entregas.json?desde=2026-11-01&hasta=2026-12-31").json()
    assert any(x.get("pedido") == p.numero for x in j["albaranes"])
