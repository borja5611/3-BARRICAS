"""H6 · Ejecución en ruta: entregas desde el móvil (v4, sección 8)."""

from __future__ import annotations

import base64
import io
import json
import os
import time
import zlib
from datetime import date, datetime, timedelta

from PIL import Image
from sqlalchemy import select

from tresbarricas import config, retencion
from tresbarricas.models import IncidenciaPedido, Notificacion, ParadaV3, Pedido, TramoReal
from tresbarricas.routing_v3 import enlaces, planes

DIA = date(2026, 12, 1)


def _aprobado(mundo):
    p = planes.calcular(mundo, DIA, "NORTE", "almacen", segundos=1.0)
    planes.aprobar(mundo, p, "almacen")
    mundo.commit()
    return p, enlaces.token_vigente(mundo, p)


def _paradas(mundo, plan):
    return sorted(mundo.scalars(select(ParadaV3).where(ParadaV3.plan_id == plan.id)), key=lambda x: x.orden)


def _post(c, tok, pid, **datos):
    return c.post(f"/c/{tok}/parada/{pid}/estado", json=datos)


def test_entrega_idempotente_y_efectos(mundo_client, mundo):
    plan, tok = _aprobado(mundo)
    p1 = _paradas(mundo, plan)[0]
    ts = "2026-12-01T08:10:00"
    r = _post(mundo_client, tok, p1.id, estado="entregada", ts_cliente=ts)
    assert r.status_code == 200 and r.json()["estado"] == "entregada"
    assert r.headers["access-control-allow-origin"] == "*"
    r2 = _post(mundo_client, tok, p1.id, estado="entregada", ts_cliente=ts)
    assert r2.status_code == 200 and r2.json()["repetida"] is True
    mundo.expire_all()
    pv = mundo.get(ParadaV3, p1.id)
    assert pv.estado == "entregada" and pv.origen_marca == "token" and pv.cajas_entregadas == pv.cajas
    ped = mundo.get(Pedido, pv.pedido_id)
    assert ped.estado == "ENTREGADO"
    avisos = mundo.scalars(select(Notificacion).where(Notificacion.cliente_codigo == pv.cliente_codigo)).all()
    assert any("entregado" in (a.plantilla or "") for a in avisos)
    assert mundo.get(type(plan), plan.id).estado == "en_curso"


def test_estados_y_motivos_validos(mundo_client, mundo):
    plan, tok = _aprobado(mundo)
    p = _paradas(mundo, plan)[1]
    assert _post(mundo_client, tok, p.id, estado="robada", ts_cliente="2026-12-01T09:00:00").status_code == 422
    assert _post(mundo_client, tok, p.id, estado="no_entregada", motivo="me_aburro", ts_cliente="2026-12-01T09:00:00").status_code == 422
    r = _post(mundo_client, tok, p.id, estado="no_entregada", motivo="cerrado", texto="Persiana bajada", ts_cliente="2026-12-01T09:01:00")
    assert r.status_code == 200 and r.json()["motivo"] == "cerrado"
    mundo.expire_all()
    ped = mundo.get(Pedido, mundo.get(ParadaV3, p.id).pedido_id)
    assert ped.estado == "CONFIRMADO" and ped.fecha_entrega > DIA  # vuelve a confirmado para su siguiente día
    inc = mundo.scalars(select(IncidenciaPedido).where(IncidenciaPedido.pedido_id == ped.id)).all()
    assert inc and "Cerrado" in inc[-1].mensaje
    # parcial
    p3 = _paradas(mundo, plan)[2]
    r = _post(mundo_client, tok, p3.id, estado="entregada", cajas=max(0, p3.cajas - 1), ts_cliente="2026-12-01T09:10:00")
    assert r.json()["estado"] in ("parcial", "no_entregada")
    # parada de otro plan o token malo
    assert _post(mundo_client, tok + "x", p.id, estado="entregada").status_code == 404


def test_deshacer_en_dos_minutos(mundo_client, mundo):
    plan, tok = _aprobado(mundo)
    p = _paradas(mundo, plan)[0]
    _post(mundo_client, tok, p.id, estado="entregada", ts_cliente="2026-12-01T08:10:00")
    r = _post(mundo_client, tok, p.id, estado="pendiente", ts_cliente="2026-12-01T08:11:00")
    assert r.status_code == 200 and r.json()["estado"] == "pendiente"
    mundo.expire_all()
    assert mundo.get(Pedido, mundo.get(ParadaV3, p.id).pedido_id).estado == "EN_RUTA"
    # pasada la ventana ya no se puede
    _post(mundo_client, tok, p.id, estado="entregada", ts_cliente="2026-12-01T08:20:00")
    r = _post(mundo_client, tok, p.id, estado="pendiente", ts_cliente="2026-12-01T08:40:00")
    assert r.status_code == 409


def test_cola_sin_conexion_llega_desordenada(mundo_client, mundo):
    """El móvil reintenta: llegan duplicadas y una marca vieja después de una nueva."""
    plan, tok = _aprobado(mundo)
    p = _paradas(mundo, plan)[0]
    nueva = "2026-12-01T08:15:00"
    vieja = "2026-12-01T08:05:00"
    assert _post(mundo_client, tok, p.id, estado="en_curso", ts_cliente=vieja).json()["estado"] == "en_curso"
    assert _post(mundo_client, tok, p.id, estado="entregada", ts_cliente=nueva).json()["estado"] == "entregada"
    r = _post(mundo_client, tok, p.id, estado="en_curso", ts_cliente=vieja)
    assert r.json()["repetida"] is True and r.json()["estado"] == "entregada"
    for _ in range(3):
        assert _post(mundo_client, tok, p.id, estado="entregada", ts_cliente=nueva).json()["repetida"] is True


def _codigo_cierre(d: dict) -> str:
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    comp = c.compress(json.dumps(d, separators=(",", ":")).encode()) + c.flush()
    return "3B-CIERRE:" + base64.urlsafe_b64encode(comp).decode().rstrip("=")


def test_cierre_por_qr(mundo_login, mundo):
    plan, _ = _aprobado(mundo)
    ps = _paradas(mundo, plan)
    cod = _codigo_cierre({"v": 1, "i": plan.id, "f": DIA.isoformat(), "r": "NORTE",
                          "e": [[ps[0].orden, "entregada", "08:30", ps[0].cajas, "", ""], [ps[1].orden, "no_entregada", "08:50", 0, "no_hay_quien_reciba", "Nadie"]]})
    c = mundo_login("almacen")
    assert c.get("/rutas/cierre").status_code == 200
    r = c.post("/rutas/cierre", data={"codigo": cod})
    assert r.status_code == 200 and "2 marcas registradas" in r.text
    r = c.post("/rutas/cierre", data={"codigo": cod})
    assert "0 marcas registradas, 2 ya estaban" in r.text
    mundo.expire_all()
    assert mundo.get(ParadaV3, ps[0].id).origen_marca == "cierre_qr" and mundo.get(ParadaV3, ps[1].id).estado == "no_entregada"
    assert c.post("/rutas/cierre", data={"codigo": "3B-CIERRE:basura"}).status_code == 422
    assert mundo_login("comercial").get("/rutas/cierre").status_code == 403


def test_tramo_real_de_entregas(mundo_client, mundo):
    plan, tok = _aprobado(mundo)
    p1, p2 = _paradas(mundo, plan)[:2]
    antes = mundo.scalar(select(TramoReal.id).order_by(TramoReal.id.desc())) or 0
    _post(mundo_client, tok, p1.id, estado="en_curso", ts_cliente="2026-12-01T08:00:00")
    _post(mundo_client, tok, p1.id, estado="entregada", ts_cliente="2026-12-01T08:12:00")
    _post(mundo_client, tok, p2.id, estado="en_curso", ts_cliente="2026-12-01T08:25:00")
    _post(mundo_client, tok, p2.id, estado="entregada", ts_cliente="2026-12-01T08:33:00")
    mundo.expire_all()
    nuevos = mundo.scalars(select(TramoReal).where(TramoReal.id > antes, TramoReal.origen == "entrega")).all()
    tr = [t for t in nuevos if t.desde == p1.cliente_codigo and t.hasta == p2.cliente_codigo]
    assert tr and abs(tr[0].minutos_reales - 13.0) < 0.01 and tr[0].minutos_previstos > 0
    # los sintéticos de la historia siguen marcados como tales
    assert mundo.scalar(select(TramoReal).where(TramoReal.origen == "sintetico")) is not None


def test_foto_de_entrega(mundo_client, mundo):
    plan, tok = _aprobado(mundo)
    p = _paradas(mundo, plan)[0]
    buf = io.BytesIO()
    Image.new("RGB", (3000, 2000), (200, 180, 160)).save(buf, "JPEG")
    r = mundo_client.post(f"/c/{tok}/parada/{p.id}/foto", files={"foto": ("a.jpg", buf.getvalue(), "image/jpeg")})
    assert r.status_code == 200
    mundo.expire_all()
    ruta = mundo.get(ParadaV3, p.id).foto_entrega
    assert ruta
    with Image.open(ruta) as im:
        assert im.size[0] <= 1600
    grande = b"x" * (2 * 1024 * 1024)
    assert mundo_client.post(f"/c/{tok}/parada/{p.id}/foto", files={"foto": ("b.jpg", grande, "image/jpeg")}).status_code == 413


def test_retencion_pide_confirmacion(fresh_db):
    carpeta = config.settings.uploads_dir / "entregas"
    carpeta.mkdir(parents=True, exist_ok=True)
    vieja = carpeta / "parada_v3_vieja.jpg"
    vieja.write_bytes(b"x")
    hace3 = time.time() - 3 * 365 * 86400
    os.utime(vieja, (hace3, hace3))
    nueva = carpeta / "parada_v3_nueva.jpg"
    nueva.write_bytes(b"y")
    assert vieja in retencion.fotos_vencidas() and nueva not in retencion.fotos_vencidas()
    r = retencion.ejecutar(confirmar=lambda _: "no", configurar=False)
    assert r.get("cancelado") and vieja.exists()
    r = retencion.ejecutar(confirmar=lambda _: "SI", ahora=datetime.now() + timedelta(days=1), configurar=False)
    assert r["fotos"] >= 1 and not vieja.exists() and nueva.exists()
