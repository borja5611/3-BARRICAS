"""Ejecución en ruta: entregas desde el móvil (v4, sección 8).

- Estados de `parada_v3`: pendiente | en_curso | entregada | parcial | no_entregada.
- Una marca es idempotente por (parada, `ts_cliente`): repetir la misma no cambia nada y una más antigua que
  la última aplicada se ignora (cola sin conexión que llega tarde o duplicada).
- Efectos (P01–P09 de la v2): entregada → ENTREGADO y aviso simulado «Su pedido ha sido entregado» en la
  bandeja de salida; parcial → ENTREGADO_CON_INCIDENCIA con incidencia; no_entregada → NO_ENTREGADO con
  incidencia y vuelta a CONFIRMADO para el siguiente día de reparto. Nunca se emite factura.
- «Deshacer» (estado pendiente) en los 2 minutos siguientes: el pedido vuelve a EN_RUTA y el tramo real que
  generó la marca queda como `anulado` (no se borra).
- Cada entrega con llegada real de dos paradas consecutivas genera un `tramo_real` con `origen='entrega'`:
  el primer dato real del motor (8.5).
"""

from __future__ import annotations

import base64
import json
import zlib
from datetime import datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, config
from ..models import IncidenciaPedido, Parada, ParadaV3, Pedido, PlanV3, TramoReal
from ..orders import pipeline
from ..traffic import perfil as perfiles
from . import planes

ESTADOS = ("pendiente", "en_curso", "entregada", "parcial", "no_entregada")
FINALES = ("entregada", "parcial", "no_entregada")
MOTIVOS = {
    "cerrado": "Cerrado", "no_hay_quien_reciba": "No hay quien reciba", "rechaza_mercancia": "Rechaza la mercancía",
    "falta_producto": "Falta producto", "direccion_incorrecta": "Dirección incorrecta", "otro": "Otro",
}
ORIGENES = ("token", "conductor", "oficina", "cierre_qr")
VENTANA_DESHACER = timedelta(minutes=2)


def hora_cliente(plan: PlanV3, ts: str | None) -> datetime:
    """Instante de la marca en la fecha del plan (la demo trabaja con un «hoy» fijo; se toma la hora local)."""
    if not ts:
        return datetime.combine(plan.fecha, config.now().time())
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(422, "Hora de la marca no válida.") from None
    if d.tzinfo is not None:
        d = d.astimezone().replace(tzinfo=None)
    return datetime.combine(plan.fecha, d.time().replace(microsecond=0))


def _instante(ts: str | None) -> datetime | None:
    try:
        d = datetime.fromisoformat((ts or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return d.astimezone().replace(tzinfo=None) if d.tzinfo else d


def _pedidos(session: Session, plan: PlanV3, pv: ParadaV3) -> list[Pedido]:
    ids = []
    for p in planes.leer_out(plan).paradas:
        if p.cliente == pv.cliente_codigo:
            ids = list(p.pedidos)
    if not ids and pv.pedido_id:
        ids = [pv.pedido_id]
    return [x for x in (session.get(Pedido, i) for i in ids) if x is not None]


def _a_en_ruta(pedido: Pedido) -> None:
    if pedido.estado == "CONFIRMADO":
        pipeline.transicion(pedido, "PLANIFICADO")
    if pedido.estado == "PLANIFICADO":
        pipeline.transicion(pedido, "EN_RUTA")


def _parada_v2(session: Session, plan: PlanV3, pedido: Pedido) -> Parada | None:
    return session.scalar(select(Parada).where(Parada.pedido_id == pedido.id).order_by(Parada.id.desc()))


def _salida_anterior(session: Session, plan: PlanV3, pv: ParadaV3) -> tuple[str, datetime | None]:
    anterior = session.scalar(select(ParadaV3).where(ParadaV3.plan_id == plan.id, ParadaV3.orden < pv.orden).order_by(ParadaV3.orden.desc()))
    if anterior is not None:
        return anterior.cliente_codigo, (anterior.entregada_ts or anterior.salida_real)
    if plan.salida_real_ts:
        return "ALG", plan.salida_real_ts
    txt = (plan.kpis_json or {}).get("salida_real_algete")
    return "ALG", (datetime.fromisoformat(txt) if txt else None)


def _tramo_real(session: Session, plan: PlanV3, pv: ParadaV3) -> TramoReal | None:
    """Tramo anterior → esta parada con horas reales (solo si hay llegada real y salida real previa)."""
    if pv.llegada_real is None:
        return None
    desde, salida = _salida_anterior(session, plan, pv)
    if salida is None or pv.llegada_real <= salida:
        return None
    from .registro import _previsto

    previstos, km = _previsto(plan, desde, pv.cliente_codigo)
    t = TramoReal(fecha=plan.fecha, ruta_codigo=plan.ruta_codigo, desde=desde, hasta=pv.cliente_codigo, salida_real=salida,
                  llegada_real=pv.llegada_real, minutos_previstos=previstos, minutos_reales=round((pv.llegada_real - salida).total_seconds() / 60, 2),
                  km_previstos=km, franja=perfiles.franja_de_minuto(salida.hour * 60 + salida.minute), origen="entrega",
                  perfil_ref=str((plan.kpis_json or {}).get("plan", {}).get("perfil_trafico", "")))
    session.add(t)
    return t


def estado_json(pv: ParadaV3) -> dict:
    return {"parada": pv.id, "n": pv.orden, "estado": pv.estado, "cajas": pv.cajas_entregadas, "motivo": pv.motivo_no_entrega,
            "ts_cliente": pv.marca_ts_cliente, "origen": pv.origen_marca}


def marcar(session: Session, plan: PlanV3, pv: ParadaV3, estado: str, ts_cliente: str | None, usuario: str, origen: str = "token",
           cajas: int | None = None, motivo: str | None = None, texto: str = "", llegada_ts: str | None = None) -> dict:
    if estado not in ESTADOS:
        raise HTTPException(422, "Estado no válido.")
    if origen not in ORIGENES:
        raise HTTPException(422, "Origen no válido.")
    if pv.plan_id != plan.id:
        raise HTTPException(404)
    if plan.estado == "borrador":
        raise HTTPException(409, "El plan aún no está aprobado.")
    ts_cliente = (ts_cliente or "").strip()[:40] or None
    # Idempotencia: misma marca → nada; marca más antigua que la aplicada → se ignora
    if ts_cliente and pv.marca_ts_cliente:
        nuevo, aplicado = _instante(ts_cliente), _instante(pv.marca_ts_cliente)
        if ts_cliente == pv.marca_ts_cliente or (nuevo and aplicado and nuevo <= aplicado):
            return {**estado_json(pv), "repetida": True}
    if estado == "no_entregada" and motivo not in MOTIVOS:
        raise HTTPException(422, "Motivo no válido.")
    ahora = hora_cliente(plan, ts_cliente)
    previo = pv.estado
    if plan.estado == "aprobado":
        plan.estado = "en_curso"  # en ruta
        plan.salida_real_ts = plan.salida_real_ts or None
    if llegada_ts:
        pv.llegada_real = hora_cliente(plan, llegada_ts)
    pedidos = _pedidos(session, plan, pv)

    if estado == "pendiente":  # deshacer
        if previo in FINALES and pv.entregada_ts is not None and ahora - pv.entregada_ts > VENTANA_DESHACER + timedelta(seconds=30):
            raise HTTPException(409, "Ya no se puede deshacer: han pasado más de 2 minutos.")
        for ped in pedidos:
            if ped.estado in ("ENTREGADO", "ENTREGADO_CON_INCIDENCIA", "NO_ENTREGADO", "CONFIRMADO") and previo in FINALES:
                ped.estado = "EN_RUTA"  # deshacer explícito y auditado (fuera de P01–P09 a propósito)
                ped.fecha_entrega = plan.fecha
                for inc in session.scalars(select(IncidenciaPedido).where(IncidenciaPedido.pedido_id == ped.id, IncidenciaPedido.regla == "ENT",
                                                                          IncidenciaPedido.estado == "abierta")):
                    inc.estado = "anulada"
        for t in session.scalars(select(TramoReal).where(TramoReal.fecha == plan.fecha, TramoReal.hasta == pv.cliente_codigo, TramoReal.origen == "entrega")):
            t.origen = "anulado"
        pv.estado, pv.entregada_ts, pv.cajas_entregadas, pv.motivo_no_entrega = "pendiente", None, None, None
    elif estado == "en_curso":
        pv.estado = "en_curso"
        if pv.llegada_real is None:
            pv.llegada_real = ahora
        for ped in pedidos:
            _a_en_ruta(ped)
    else:
        if previo in FINALES:
            raise HTTPException(409, "La parada ya está marcada. Deshaz la marca anterior para cambiarla.")
        total = sum(p.total_cajas for p in pedidos) or pv.cajas
        n = total if cajas is None else max(0, min(int(cajas), total * 2))
        if estado == "entregada" and n < total:
            estado = "parcial"
        if estado == "parcial" and n <= 0:
            estado, motivo = "no_entregada", motivo or "otro"
        pv.estado = estado
        pv.entregada_ts = ahora
        pv.salida_real = ahora
        pv.cajas_entregadas = 0 if estado == "no_entregada" else n
        pv.motivo_no_entrega = motivo if estado != "entregada" else None
        for ped in pedidos:
            _a_en_ruta(ped)
            par = _parada_v2(session, plan, ped)
            if estado == "entregada":
                pipeline.transicion(ped, "ENTREGADO")
                from ..notify import outbox

                outbox.notificar(session, ped.cliente_codigo, "entregado", relacion=f"parada_v3:{pv.id}", usuario=usuario,
                                 numero=ped.numero, hora=ahora.strftime("%H:%M"), enlace_portal=f"/portal/pedidos/{ped.numero}")
                if par:
                    par.estado, par.llegada_real, par.salida_real = "entregada", pv.llegada_real or ahora, ahora
            elif estado == "parcial":
                pipeline.transicion(ped, "ENTREGADO_CON_INCIDENCIA")
                session.add(IncidenciaPedido(pedido_id=ped.id, regla="ENT", severidad="media", estado="abierta",
                                             mensaje=f"Entrega parcial: {n} de {total} cajas. {MOTIVOS.get(motivo or '', '')} {texto}".strip()[:500]))
                if par:
                    par.estado, par.salida_real = "entregada_con_incidencia", ahora
            else:
                pipeline.transicion(ped, "NO_ENTREGADO")
                session.add(IncidenciaPedido(pedido_id=ped.id, regla="ENT", severidad="alta", estado="abierta",
                                             mensaje=f"No entregado: {MOTIVOS[motivo]}. {texto}".strip()[:500]))
                pipeline.no_entregado_a_confirmado(session, ped, plan.fecha, usuario)
                if par:
                    par.estado, par.salida_real = "no_entregada", ahora
        if estado != "no_entregada":
            _tramo_real(session, plan, pv)
    pv.origen_marca = origen
    if ts_cliente:
        pv.marca_ts_cliente = ts_cliente
    session.flush()
    if all(p.estado in FINALES for p in plan.paradas):
        datos = dict(plan.kpis_json or {})
        datos["terminado_ts"] = ahora.isoformat(timespec="seconds")
        plan.kpis_json = datos
    audit.log(session, usuario, "marca_parada", f"parada_v3:{pv.id}", plan=plan.id, n=pv.orden, estado=pv.estado, origen=origen,
              cajas=pv.cajas_entregadas, motivo=pv.motivo_no_entrega, texto=(texto or "")[:140])
    return estado_json(pv)


# ---------------------------------------------------------------------------
# Cierre por QR (7.4 y 8.3)
# ---------------------------------------------------------------------------


def decodificar_cierre(texto: str) -> dict:
    texto = (texto or "").strip()
    if texto.startswith("3B-CIERRE:"):
        texto = texto[len("3B-CIERRE:"):]
    try:
        comp = base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))
        datos = json.loads(zlib.decompress(comp, -15).decode("utf-8"))
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "El código de cierre no se puede leer. Comprueba que está completo.") from None
    if not isinstance(datos, dict) or datos.get("v") != 1 or not isinstance(datos.get("e"), list):
        raise HTTPException(422, "El código de cierre no tiene el formato esperado.")
    return datos


def aplicar_cierre(session: Session, texto: str, usuario: str) -> dict:
    d = decodificar_cierre(texto)
    plan = session.get(PlanV3, int(d.get("i") or 0)) if d.get("i") else None
    if plan is None:
        from datetime import date

        plan = planes.plan_de(session, date.fromisoformat(d["f"]), d["r"])
    if plan is None or plan.fecha.isoformat() != d.get("f") or plan.ruta_codigo != d.get("r"):
        raise HTTPException(404, "No se encuentra el plan de ese código de cierre.")
    por_n = {pv.orden: pv for pv in plan.paradas}
    hechas, repetidas, errores = 0, 0, []
    for fila in d["e"]:
        n, estado, hora = int(fila[0]), fila[1], (fila[2] or "")
        cajas = fila[3] if len(fila) > 3 else None
        motivo = (fila[4] or None) if len(fila) > 4 else None
        texto_inc = (fila[5] or "") if len(fila) > 5 else ""
        pv = por_n.get(n)
        if pv is None:
            errores.append(f"parada {n}: no existe")
            continue
        ts = datetime.combine(plan.fecha, time.fromisoformat(hora)).isoformat() if hora else None
        try:
            r = marcar(session, plan, pv, estado, ts, usuario, "cierre_qr", cajas, motivo, texto_inc)
            repetidas += int(bool(r.get("repetida")))
            hechas += int(not r.get("repetida"))
        except HTTPException as exc:
            errores.append(f"parada {n}: {exc.detail}")
    audit.log(session, usuario, "cierre_qr", f"plan_v3:{plan.id}", registradas=hechas, repetidas=repetidas, errores=len(errores))
    return {"plan": plan.id, "ruta": plan.ruta_codigo, "fecha": plan.fecha.isoformat(), "registradas": hechas, "repetidas": repetidas, "errores": errores}
