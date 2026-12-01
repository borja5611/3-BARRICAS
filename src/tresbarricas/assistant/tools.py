"""Las 12 herramientas del asistente (16.1). Solo lectura: ninguna escribe en la base de datos."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config, kpis as kpis_mod, utils
from ..customers import c360
from ..models import (
    AlbaranValidado,
    Cliente,
    Documento,
    Entrega,
    Incidencia,
    IncidenciaPedido,
    MensajeEntrante,
    Parada,
    Pedido,
)
from ..notify import outbox


def _fecha(v: Any, defecto: date) -> date:
    if not v:
        return defecto
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v))


def pedidos_pendientes(session: Session) -> dict:
    peds = session.scalars(select(Pedido).where(Pedido.estado == "PENDIENTE_CONFIRMACION").order_by(Pedido.id)).all()
    msgs = session.scalars(select(MensajeEntrante).where(MensajeEntrante.estado.in_(["nuevo", "interpretado"])).order_by(MensajeEntrante.id)).all()
    return {
        "pedidos_pendientes_de_confirmar": [{"numero": p.numero, "cliente": p.cliente_codigo, "cajas": p.total_cajas, "canal": p.canal} for p in peds],
        "mensajes_sin_convertir": [
            {"id": m.id, "remitente": m.remitente, "canal": m.canal, "cliente": (m.interpretacion_json or {}).get("cliente_detectado"), "texto": m.texto[:80]}
            for m in msgs
        ],
        "pantalla": "/pedidos/bandeja",
    }


def plan_reparto(session: Session, fecha: Any = None) -> dict:
    from ..logistics import datos, plan_dia

    f = _fecha(fecha, plan_dia.manana())
    plan = plan_dia.plan_de(session, f)
    if plan is None:
        return {
            "fecha": f.isoformat(),
            "plan": None,
            "pedidos_confirmados": len(datos.pedidos_confirmados(session, f)),
            "pantalla": f"/rutas/manana?fecha={f.isoformat()}",
        }
    res = plan_dia.resultado(session, plan) or {}
    por_furgoneta: dict[str, int] = {}
    for p in plan.paradas:
        if p.vehiculo_codigo:
            por_furgoneta[p.vehiculo_codigo] = por_furgoneta.get(p.vehiculo_codigo, 0) + 1
    return {
        "fecha": f.isoformat(),
        "plan": plan.estado,
        "paradas_por_furgoneta": por_furgoneta,
        "aplazados": [p.cliente_codigo for p in plan.paradas if not p.vehiculo_codigo],
        "km": (res.get("kpis") or {}).get("km"),
        "pantalla": f"/rutas/manana?fecha={f.isoformat()}",
    }


def comparar_escenarios(session: Session) -> dict:
    from ..logistics import scenarios

    lote = scenarios.ultimos(session)
    if lote:
        filas = [{"nombre": e.nombre, **{k: e.resultado_json["semana"].get(k) for k in ["km", "litros", "coste_combustible_eur", "co2_kg", "coste_total_eur", "aplazados", "pedidos_atendidos"]}} for e in lote]
        origen = "escenarios guardados"
    else:
        # Cálculo en memoria (no se guarda nada): sigue siendo solo lectura.
        factor = utils.param_float(session, "factor_demanda_escenario", 1.2)
        filas = []
        for cfg in scenarios.ESCENARIOS:
            r = scenarios.calcular_escenario(session, cfg, factor)
            filas.append({"nombre": f"{cfg['n']}. {cfg['nombre']}", **{k: r["semana"].get(k) for k in ["km", "litros", "coste_combustible_eur", "co2_kg", "coste_total_eur", "aplazados", "pedidos_atendidos"]}})
        origen = "calculado al vuelo con la semilla por defecto (no guardado)"
    return {"escenarios": filas, "origen": origen, "aviso": scenarios.TEXTO_NO_DECISION, "pantalla": "/v2/rutas/escenarios"}


def clientes_en_riesgo(session: Session) -> dict:
    out = []
    for cli, ss in c360.senales_todos(session).items():
        for s in ss:
            if s.prioridad in {"alta", "media"}:
                out.append({"cliente": cli, "senal": s.tipo, "prioridad": s.prioridad, "motivo": s.texto})
    nombres = {c.codigo: c.nombre for c in session.scalars(select(Cliente))}
    for x in out:
        x["nombre"] = nombres.get(x["cliente"], "")
    return {"clientes": out, "pantalla": "/clientes-360?solo=senales"}


def resumen_cliente(session: Session, codigo_cliente: str) -> dict:
    c = session.get(Cliente, (codigo_cliente or "").upper())
    if c is None:
        return {"error": f"No existe el cliente {codigo_cliente}", "pantalla": "/clientes-360"}
    hoy = config.today()
    peds = c360.pedidos_cliente(session, c.codigo, hoy)
    ult = sum(p.cajas for p in peds if p.fecha >= hoy - timedelta(days=56))
    prev = sum(p.cajas for p in peds if hoy - timedelta(days=112) <= p.fecha < hoy - timedelta(days=56))
    nb = c360.nombres_bodegas(session)
    incid = session.scalars(
        select(IncidenciaPedido).join(Pedido, Pedido.id == IncidenciaPedido.pedido_id).where(Pedido.cliente_codigo == c.codigo, IncidenciaPedido.regla == "CLI")
    ).all()
    return {
        "cliente": c.codigo,
        "nombre": c.nombre,
        "tipo": c.tipo,
        "zona": c.zona_codigo,
        "tarifa": c.tarifa,
        "cajas_ultimas_8_semanas": ult,
        "cajas_8_semanas_anteriores": prev,
        "bodegas": [{"bodega": nb.get(b, b), "cuota": round(v, 3)} for b, v in c360.reparto_bodegas(peds, hoy)[:6]],
        "senales": [s.texto for s in c360.senales(c, peds, hoy, nb)],
        "incidencias_cliente": len(incid),
        "pantalla": f"/clientes-360/{c.codigo}",
    }


def ventas_por_bodega(session: Session, desde: Any = None, hasta: Any = None) -> dict:
    hoy = config.today()
    d2 = _fecha(hasta, hoy)
    d1 = _fecha(desde, d2 - timedelta(days=30))
    return {"desde": d1.isoformat(), "hasta": d2.isoformat(), "bodegas": kpis_mod.ventas_por_bodega(session, d1, d2), "pantalla": "/indicadores"}


def incidencias_abiertas(session: Session, tipo: str | None = None) -> dict:
    out: dict[str, list] = {}
    if tipo in (None, "", "pedido"):
        out["pedido"] = [
            {"regla": i.regla, "mensaje": i.mensaje, "pedido_id": i.pedido_id, "mensaje_id": i.mensaje_id}
            for i in session.scalars(select(IncidenciaPedido).where(IncidenciaPedido.estado == "abierta").order_by(IncidenciaPedido.id))
        ]
    if tipo in (None, "", "albaran"):
        out["albaran"] = [
            {"documento": i.documento_id, "regla": i.regla, "categoria": i.categoria, "mensaje": i.mensaje}
            for i in session.scalars(select(Incidencia).where(Incidencia.estado == "abierta").order_by(Incidencia.id))
        ]
    if tipo in (None, "", "entrega"):
        out["entrega"] = [
            {"albaran": f"A26-{e.id:06d}", "incidencia": e.incidencia, "cliente": e.parada.cliente_codigo}
            for e in session.scalars(select(Entrega).where(Entrega.incidencia != "ninguna").order_by(Entrega.id))
        ]
    return {"incidencias": out, "pantalla": "/documentos?estado=PENDIENTE_REVISION"}


def propuestas_abono(session: Session, desde: Any = None, hasta: Any = None) -> dict:
    hoy = config.today()
    d2 = _fecha(hasta, hoy)
    d1 = _fecha(desde, d2 - timedelta(days=30))
    papel = []
    for av in session.scalars(select(AlbaranValidado).where(AlbaranValidado.propuesta_abono.is_(True))):
        doc = session.get(Documento, av.documento_id)
        if av.fecha and d1 <= av.fecha <= d2:
            papel.append({"albaran": av.numero, "cliente": av.cliente_codigo, "anotaciones": (doc.normalizado_json or {}).get("anotaciones", [])})
    for doc in session.scalars(select(Documento).where(Documento.estado == "PENDIENTE_REVISION")):
        anot = (doc.normalizado_json or {}).get("anotaciones") or []
        if anot:
            papel.append({"albaran": ((doc.normalizado_json or {}).get("cabecera") or {}).get("numero"), "cliente": ((doc.normalizado_json or {}).get("cabecera") or {}).get("cliente"), "anotaciones": anot, "pendiente_de_revision": True})
    digitales = [
        {"albaran": f"A26-{e.id:06d}", "cliente": e.parada.cliente_codigo, "incidencia": e.incidencia}
        for e in session.scalars(select(Entrega).where(Entrega.incidencia.in_(["falta", "rotura"])))
    ]
    clientes = [
        {"pedido_id": i.pedido_id, "mensaje": i.mensaje}
        for i in session.scalars(select(IncidenciaPedido).where(IncidenciaPedido.regla == "CLI", IncidenciaPedido.estado == "abierta"))
    ]
    return {"desde": d1.isoformat(), "hasta": d2.isoformat(), "albaranes_papel": papel, "entregas_digitales": digitales, "incidencias_de_clientes": clientes, "pantalla": "/documentos"}


def resumen_documento(session: Session, numero: str) -> dict:
    numero = (numero or "").upper()
    if numero.startswith("P26-"):
        p = session.scalar(select(Pedido).where(Pedido.numero == numero))
        if p is None:
            return {"error": f"No existe el pedido {numero}", "pantalla": "/pedidos"}
        par = session.scalar(select(Parada).where(Parada.pedido_id == p.id).order_by(Parada.id.desc()))
        return {
            "tipo": "pedido",
            "numero": p.numero,
            "cliente": p.cliente_codigo,
            "estado": p.estado,
            "canal": p.canal,
            "cajas": p.total_cajas,
            "fecha_entrega": p.fecha_entrega.isoformat() if p.fecha_entrega else None,
            "confirmado_por": p.confirmado_por,
            "franja_avisada": f"{par.franja_aviso_inicio}-{par.franja_aviso_fin}" if par and par.franja_aviso_inicio else None,
            "pantalla": f"/pedidos/{p.numero}",
        }
    for doc in session.scalars(select(Documento)):
        if ((doc.normalizado_json or {}).get("cabecera") or {}).get("numero") == numero:
            return {
                "tipo": "albaran_papel",
                "numero": numero,
                "documento_id": doc.id,
                "estado": doc.estado,
                "incidencias": [f"{i.regla}: {i.mensaje} ({i.estado})" for i in doc.incidencias],
                "correcciones": len(doc.correcciones),
                "cerrado_por": doc.cerrado_por,
                "pantalla": f"/documentos/{doc.id}",
            }
    if numero.startswith("A26-"):
        try:
            e = session.get(Entrega, int(numero[4:]))
        except ValueError:
            e = None
        if e is not None:
            return {
                "tipo": "albaran_digital",
                "numero": numero,
                "pedido": e.parada.pedido.numero,
                "cliente": e.parada.cliente_codigo,
                "incidencia": e.incidencia,
                "cajas_entregadas": e.cajas_entregadas,
                "registrada_en": e.registrada_en.isoformat(timespec="minutes"),
                "pantalla": f"/pedidos/{e.parada.pedido.numero}",
            }
    return {"error": f"No encuentro el documento {numero}", "pantalla": "/documentos"}


def kpis(session: Session, bloque: str | None = None) -> dict:
    return {"indicadores": [i.dict() for i in kpis_mod.por_bloque(session, bloque)], "nota": kpis_mod.TEXTO_UMBRALES, "pantalla": "/indicadores"}


def ahorro_estimado(session: Session, desde: Any = None, hasta: Any = None) -> dict:
    hoy = config.today()
    d2 = _fecha(hasta, hoy)
    d1 = _fecha(desde, d2 - timedelta(days=30))
    return {"desde": d1.isoformat(), "hasta": d2.isoformat(), **kpis_mod.ahorro_estimado(session, d1, d2), "pantalla": "/indicadores"}


def avisos_enviados(session: Session, desde: Any = None, hasta: Any = None) -> dict:
    hoy = config.today()
    d2 = _fecha(hasta, hoy)
    d1 = _fecha(desde, d2 - timedelta(days=30))
    return {"desde": d1.isoformat(), "hasta": d2.isoformat(), **outbox.resumen(session, d1, d2), "pantalla": "/avisos"}


HERRAMIENTAS = {
    "pedidos_pendientes": pedidos_pendientes,
    "plan_reparto": plan_reparto,
    "comparar_escenarios": comparar_escenarios,
    "clientes_en_riesgo": clientes_en_riesgo,
    "resumen_cliente": resumen_cliente,
    "ventas_por_bodega": ventas_por_bodega,
    "incidencias_abiertas": incidencias_abiertas,
    "propuestas_abono": propuestas_abono,
    "resumen_documento": resumen_documento,
    "kpis": kpis,
    "ahorro_estimado": ahorro_estimado,
    "avisos_enviados": avisos_enviados,
}

_FECHA = {"type": ["string", "null"], "description": "Fecha ISO aaaa-mm-dd"}
ESQUEMAS = [
    {"name": "pedidos_pendientes", "description": "Pedidos pendientes de confirmar y mensajes sin convertir.", "input_schema": {"type": "object", "properties": {}}},
    {"name": "plan_reparto", "description": "Plan de reparto de una fecha (null = mañana): paradas por furgoneta, aplazados y km.", "input_schema": {"type": "object", "properties": {"fecha": _FECHA}}},
    {"name": "comparar_escenarios", "description": "Tabla de los 5 escenarios de reparto (simulaciones con datos ficticios).", "input_schema": {"type": "object", "properties": {}}},
    {"name": "clientes_en_riesgo", "description": "Clientes con señales de prioridad alta y media y su motivo.", "input_schema": {"type": "object", "properties": {}}},
    {"name": "resumen_cliente", "description": "Ficha, tendencia, bodegas e incidencias de un cliente.", "input_schema": {"type": "object", "properties": {"codigo_cliente": {"type": "string"}}, "required": ["codigo_cliente"]}},
    {"name": "ventas_por_bodega", "description": "Importe y cajas por bodega y variación.", "input_schema": {"type": "object", "properties": {"desde": _FECHA, "hasta": _FECHA}}},
    {"name": "incidencias_abiertas", "description": "Incidencias abiertas de pedido, albarán o entrega.", "input_schema": {"type": "object", "properties": {"tipo": {"type": ["string", "null"], "enum": ["pedido", "albaran", "entrega", None]}}}},
    {"name": "propuestas_abono", "description": "Faltas y roturas con propuesta de abono.", "input_schema": {"type": "object", "properties": {"desde": _FECHA, "hasta": _FECHA}}},
    {"name": "resumen_documento", "description": "Estado y traza de un pedido (P26-…) o albarán (A26-…).", "input_schema": {"type": "object", "properties": {"numero": {"type": "string"}}, "required": ["numero"]}},
    {"name": "kpis", "description": "Indicadores de un bloque (Comercial, Servicio, Logístico, Documental, Eficiencia) o todos.", "input_schema": {"type": "object", "properties": {"bloque": {"type": ["string", "null"]}}}},
    {"name": "ahorro_estimado", "description": "Horas y coste de tecleo evitados con parámetros supuestos.", "input_schema": {"type": "object", "properties": {"desde": _FECHA, "hasta": _FECHA}}},
    {"name": "avisos_enviados", "description": "Número de avisos por plantilla y coste estimado.", "input_schema": {"type": "object", "properties": {"desde": _FECHA, "hasta": _FECHA}}},
]


def ejecutar(session: Session, nombre: str, parametros: dict | None = None) -> dict:
    if nombre not in HERRAMIENTAS:
        return {"error": f"Herramienta desconocida: {nombre}"}
    return HERRAMIENTAS[nombre](session, **(parametros or {}))
