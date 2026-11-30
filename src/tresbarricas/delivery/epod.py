"""Entrega digital (11.1–11.2): «Voy de camino», registro de entrega con firma y albarán digital PDF.

Sin geolocalización: las horas estimadas se calculan con el plan y con las entregas que marca el conductor.
"""

from __future__ import annotations

import base64
import binascii
import io
import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import HTTPException
from PIL import Image, ImageDraw
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, config, utils
from ..fonts import font
from ..logistics import datos, geo
from ..models import Entrega, EntregaHistorica, Parada, PlanReparto, Zona
from ..notify import outbox
from ..orders import pipeline
from ..web_public.content import EMPRESA

INCIDENCIAS = ["ninguna", "falta", "rotura", "rechazo", "ausente"]
SIN_ENTREGA = {"rechazo", "ausente"}
MAX_FIRMA_BYTES = 2 * 1024 * 1024
TEXTO_PIE = "Albarán digital · no es una factura"


def numero_albaran(entrega: Entrega) -> str:
    return f"A26-{entrega.id:06d}"


def base_url() -> str:
    return os.environ.get("BARRICAS_BASE_URL", "http://localhost:8000").rstrip("/")


def _parada_anterior(plan: PlanReparto, par: Parada) -> Parada | None:
    previas = [p for p in plan.paradas if p.vehiculo_codigo == par.vehiculo_codigo and (p.vuelta, p.orden) < (par.vuelta, par.orden)]
    return max(previas, key=lambda p: (p.vuelta, p.orden)) if previas else None


def eta(session: Session, par: Parada, ahora: datetime) -> tuple[str, str]:
    """Llegada estimada = máx(llegada prevista, ahora + viaje desde la parada anterior o el almacén)."""
    plan = par.plan
    margen = int(utils.param_float(session, "margen_aviso_min", 20))
    factor = utils.param_float(session, "factor_carretera", 1.35)
    anterior = _parada_anterior(plan, par)
    if anterior is not None and par.vuelta == anterior.vuelta:
        origen = geo.Punto("prev", anterior.cliente.lat, anterior.cliente.lon, session.get(Zona, anterior.cliente.zona_codigo).urbana)
    else:
        origen = geo.Punto("ALG", *datos.deposito(session))
    destino = geo.Punto(par.cliente_codigo, par.cliente.lat, par.cliente.lon, session.get(Zona, par.cliente.zona_codigo).urbana)
    ahora_min = ahora.hour * 60 + ahora.minute
    d = geo.distancia_m(origen, destino, factor)
    llegada = ahora_min + geo.tiempo_s(d, origen, destino, ahora_min) / 60
    if par.llegada_prevista and plan.fecha == ahora.date():
        llegada = max(llegada, utils.hhmm_to_min(par.llegada_prevista))
    elif par.llegada_prevista and plan.fecha > ahora.date():
        llegada = utils.hhmm_to_min(par.llegada_prevista)
    return utils.min_to_hhmm(llegada - margen), utils.min_to_hhmm(llegada + margen)


def voy_de_camino(session: Session, par: Parada, usuario: str) -> tuple[str, str]:
    if par.plan.estado not in {"aprobado", "en_curso"}:
        raise HTTPException(409, "El plan no está aprobado.")
    if par.estado != "pendiente":
        raise HTTPException(409, f"La parada ya está {par.estado.replace('_', ' ')}.")
    par.estado = "en_camino"
    if par.plan.estado == "aprobado":
        par.plan.estado = "en_curso"
    if par.pedido.estado == "PLANIFICADO":
        pipeline.transicion(par.pedido, "EN_RUTA")
    inicio, fin = eta(session, par, config.now())
    outbox.notificar(session, par.cliente_codigo, "en_camino", relacion=f"parada:{par.id}", usuario=usuario, inicio=inicio, fin=fin)
    audit.log(session, usuario, "voy_de_camino", f"parada:{par.id}", pedido=par.pedido.numero, franja=f"{inicio}-{fin}")
    return inicio, fin


def _decodificar_firma(firma: str | None) -> bytes | None:
    if not firma:
        return None
    m = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=\s]+)", firma.strip())
    if not m:
        raise HTTPException(422, "Firma no válida.")
    try:
        data = base64.b64decode(m.group(1), validate=False)
    except binascii.Error:
        raise HTTPException(422, "Firma no válida.") from None
    if len(data) > MAX_FIRMA_BYTES or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise HTTPException(422, "Firma no válida.")
    try:
        Image.open(io.BytesIO(data)).verify()
    except Exception:
        raise HTTPException(422, "Firma no válida.") from None
    return data


def registrar_entrega(
    session: Session,
    par: Parada,
    usuario: str,
    receptor: str,
    firma: str | None,
    entregado: dict[str, int],
    incidencia: str = "ninguna",
    observaciones: str = "",
    foto: bytes | None = None,
) -> Entrega:
    if par.plan.estado not in {"aprobado", "en_curso"}:
        raise HTTPException(409, "El plan no está aprobado.")
    if par.estado not in {"pendiente", "en_camino"}:
        raise HTTPException(409, f"La parada ya está {par.estado.replace('_', ' ')}.")
    if incidencia not in INCIDENCIAS:
        raise HTTPException(422, "Incidencia no válida.")
    firma_png = _decodificar_firma(firma)
    sin_entrega = incidencia in SIN_ENTREGA
    if not sin_entrega and (firma_png is None or not receptor.strip()):
        raise HTTPException(422, "Faltan el nombre de quien recibe y la firma.")
    pedido = par.pedido
    detalle = {}
    for lp in pedido.lineas:
        n = int(entregado.get(lp.articulo_codigo, lp.bultos))
        if n < 0 or n > lp.bultos:
            raise HTTPException(422, f"Cantidad entregada no válida para {lp.articulo.denominacion}.")
        detalle[lp.articulo_codigo] = 0 if sin_entrega else n
    cajas = sum(detalle.values())
    ahora = config.now()
    if pedido.estado == "PLANIFICADO":
        pipeline.transicion(pedido, "EN_RUTA")
    if par.plan.estado == "aprobado":
        par.plan.estado = "en_curso"
    carpeta = config.settings.uploads_dir / "firmas"
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta_firma = carpeta / f"parada_{par.id}.png"
    if firma_png:
        ruta_firma.write_bytes(firma_png)
    ruta_foto = None
    if foto:
        fdir = config.settings.uploads_dir / "fotos_entrega"
        fdir.mkdir(parents=True, exist_ok=True)
        ruta_foto = fdir / f"parada_{par.id}.img"
        ruta_foto.write_bytes(foto)
    obs = observaciones.strip()
    obs_full = (obs + " " if obs else "") + "[detalle:" + json.dumps(detalle, separators=(",", ":")) + "]"
    entrega = Entrega(
        parada_id=par.id,
        receptor_nombre=receptor.strip() or "(sin receptor)",
        firma_png=str(ruta_firma) if firma_png else "",
        foto=str(ruta_foto) if ruta_foto else None,
        cajas_entregadas=cajas,
        observaciones=obs_full,
        incidencia=incidencia,
        registrada_por=usuario,
        registrada_en=ahora,
    )
    session.add(entrega)
    session.flush()
    modelo_min = datos.parada(session, pedido.cliente, max(1, pedido.total_cajas), par.plan.fecha, pedido.id).servicio_min
    par.salida_real = ahora
    par.llegada_real = ahora - timedelta(minutes=modelo_min)
    if sin_entrega:
        par.estado = "no_entregada"
        pipeline.transicion(pedido, "NO_ENTREGADO")
        pipeline.no_entregado_a_confirmado(session, pedido, par.plan.fecha, usuario)
    else:
        con_incidencia = incidencia != "ninguna" or cajas < pedido.total_cajas
        par.estado = "entregada_con_incidencia" if con_incidencia else "entregada"
        pipeline.transicion(pedido, "ENTREGADO_CON_INCIDENCIA" if con_incidencia else "ENTREGADO")
        generar_pdf(session, entrega)
        outbox.notificar(
            session,
            pedido.cliente_codigo,
            "entregado",
            relacion=f"parada:{par.id}",
            usuario=usuario,
            numero=pedido.numero,
            hora=ahora.strftime("%H:%M"),
            enlace_portal=f"{base_url()}/portal/pedidos/{pedido.numero}",
        )
    # Al historial (el modelo de tiempos se reentrena con su botón)
    anterior = _parada_anterior(par.plan, par)
    pt_prev = geo.Punto("p", anterior.cliente.lat, anterior.cliente.lon) if anterior else geo.Punto("ALG", *datos.deposito(session))
    km = geo.distancia_m(pt_prev, geo.Punto("c", par.cliente.lat, par.cliente.lon), utils.param_float(session, "factor_carretera", 1.35)) / 1000
    session.add(
        EntregaHistorica(
            fecha=par.plan.fecha,
            cliente_codigo=par.cliente_codigo,
            vehiculo_codigo=par.vehiculo_codigo or "",
            cajas=cajas,
            llegada=par.llegada_real.strftime("%H:%M"),
            minutos_servicio=round(modelo_min, 2),
            km_tramo=round(km, 2),
            incidencia=None if incidencia == "ninguna" else incidencia,
        )
    )
    if all(p.estado not in {"pendiente", "en_camino"} for p in par.plan.paradas if p.vehiculo_codigo):
        par.plan.estado = "cerrado"
    audit.log(session, usuario, "registrar_entrega", f"parada:{par.id}", pedido=pedido.numero, incidencia=incidencia, cajas=cajas, albaran=numero_albaran(entrega))
    return entrega


def detalle_entregado(entrega: Entrega) -> dict[str, int]:
    m = re.search(r"\[detalle:(\{.*?\})\]", entrega.observaciones or "")
    return json.loads(m.group(1)) if m else {}


def observaciones_visibles(entrega: Entrega) -> str:
    return re.sub(r"\s*\[detalle:\{.*?\}\]", "", entrega.observaciones or "").strip()


def ruta_pdf(entrega: Entrega) -> Path:
    return config.settings.uploads_dir / "albaranes_digitales" / f"{numero_albaran(entrega)}.pdf"


def generar_pdf(session: Session, entrega: Entrega) -> Path:
    """Una página A4 (150 ppp) generada con Pillow."""
    par = entrega.parada
    pedido = par.pedido
    cli = pedido.cliente
    img = Image.new("RGB", (1240, 1754), "white")
    d = ImageDraw.Draw(img)
    d.text((80, 80), EMPRESA["razon_social"], fill="#6b1e2e", font=font(40, bold=True))
    d.text((80, 135), EMPRESA["direccion"], fill="#1d1d1f", font=font(22))
    d.text((80, 165), f"Tel. {EMPRESA['telefono']} · {EMPRESA['email']}", fill="#1d1d1f", font=font(22))
    d.text((1160, 80), "ALBARÁN DIGITAL", fill="#1d1d1f", font=font(30, bold=True), anchor="ra")
    d.text((1160, 125), f"Nº {numero_albaran(entrega)}", fill="#1d1d1f", font=font(28), anchor="ra")
    d.text((1160, 165), entrega.registrada_en.strftime("%d/%m/%Y %H:%M"), fill="#1d1d1f", font=font(24), anchor="ra")
    d.rectangle([80, 220, 1160, 330], outline="#1d1d1f", width=2)
    d.text((105, 240), f"Cliente: {cli.codigo} · {cli.nombre}", fill="#1d1d1f", font=font(26))
    d.text((105, 285), f"Pedido {pedido.numero} · forma de pago {cli.forma_pago} · furgoneta {par.vehiculo_codigo}", fill="#1d1d1f", font=font(22))
    y = 380
    d.rectangle([80, y - 10, 1160, y + 40], fill="#f3e8ea")
    for x, t in [(100, "Código"), (260, "Artículo"), (860, "Pedidas"), (1030, "Entregadas")]:
        d.text((x, y), t, fill="#1d1d1f", font=font(24, bold=True))
    y += 70
    detalle = detalle_entregado(entrega)
    for lp in pedido.lineas:
        d.text((100, y), lp.articulo_codigo, fill="#1d1d1f", font=font(24))
        d.text((260, y), lp.articulo.denominacion[:40], fill="#1d1d1f", font=font(22))
        d.text((930, y), str(lp.bultos), fill="#1d1d1f", font=font(24), anchor="ra")
        d.text((1120, y), str(detalle.get(lp.articulo_codigo, lp.bultos)), fill="#1d1d1f", font=font(24), anchor="ra")
        y += 50
    y += 20
    d.text((100, y), f"Total cajas pedidas: {pedido.total_cajas} · entregadas: {entrega.cajas_entregadas}", fill="#1d1d1f", font=font(24, bold=True))
    y += 50
    d.text((100, y), f"Incidencia: {entrega.incidencia}", fill="#b42318" if entrega.incidencia != "ninguna" else "#1d1d1f", font=font(24))
    obs = observaciones_visibles(entrega)
    if obs:
        y += 40
        d.text((100, y), f"Observaciones: {obs[:90]}", fill="#1d1d1f", font=font(22))
    d.text((80, 1360), f"Recibe: {entrega.receptor_nombre}", fill="#1d1d1f", font=font(26))
    d.rectangle([80, 1400, 620, 1600], outline="#1d1d1f", width=2)
    if entrega.firma_png and Path(entrega.firma_png).exists():
        firma = Image.open(entrega.firma_png).convert("RGBA")
        firma.thumbnail((520, 180))
        fondo = Image.new("RGB", firma.size, "white")
        fondo.paste(firma, mask=firma.split()[3])
        img.paste(fondo, (90, 1410))
    d.text((620, 1700), TEXTO_PIE, fill="#6e6e73", font=font(24), anchor="mm")
    path = ruta_pdf(entrega)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PDF", resolution=150.0)
    return path


def entregas_de_hoy(session: Session) -> list[Entrega]:
    hoy = config.today()
    return list(
        session.scalars(
            select(Entrega).where(Entrega.registrada_en >= datetime.combine(hoy, datetime.min.time())).order_by(Entrega.id)
        )
    )
