"""M8 · Indicadores (sección 15): 24 indicadores comerciales, de servicio, logísticos, documentales y de eficiencia.

Ninguna pantalla muestra objetivos: los umbrales se acordarán con la empresa tras medir la línea base.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import config, utils
from .models import (
    AltaCliente,
    Articulo,
    Bodega,
    Correccion,
    Documento,
    Entrega,
    Incidencia,
    LineaPedido,
    Parada,
    Pedido,
)

TEXTO_UMBRALES = "Los umbrales se acordarán con la empresa tras medir la línea base"
DESDE_INICIO = "desde el inicio"
TRAS_IMPLANTACION = "tras implantación"
SUPUESTOS = "estimación con supuestos"
ESTADOS_PEDIDO = ["RECIBIDO", "PENDIENTE_CONFIRMACION", "CONFIRMADO", "PLANIFICADO", "EN_RUTA", "ENTREGADO", "ENTREGADO_CON_INCIDENCIA", "NO_ENTREGADO"]
BLOQUES = ["Comercial", "Servicio", "Logístico", "Documental", "Eficiencia"]


@dataclass
class Indicador:
    bloque: str
    nombre: str
    valor: str
    detalle: str
    etiqueta: str
    valor_num: float | None = None

    def dict(self) -> dict:
        return asdict(self)


def _rango(hoy: date, dias: int = 30) -> tuple[datetime, datetime]:
    return datetime.combine(hoy - timedelta(days=dias), time.min), datetime.combine(hoy, time.max)


def _pedidos(session: Session, desde: datetime, hasta: datetime) -> list[Pedido]:
    return list(
        session.scalars(select(Pedido).where(Pedido.estado.in_(ESTADOS_PEDIDO), Pedido.creado_en >= desde, Pedido.creado_en <= hasta))
    )


def ventas_por_bodega(session: Session, desde: date, hasta: date) -> list[dict]:
    """Importe base y cajas por bodega en [desde, hasta] y variación frente al periodo anterior de igual duración."""
    dur = (hasta - desde).days + 1

    def agg(a: date, b: date) -> dict[str, tuple[Decimal, int]]:
        rows = session.execute(
            select(Articulo.bodega_codigo, func.sum(LineaPedido.importe), func.sum(LineaPedido.bultos))
            .join(LineaPedido, LineaPedido.articulo_codigo == Articulo.codigo)
            .join(Pedido, Pedido.id == LineaPedido.pedido_id)
            .where(Pedido.estado.in_(ESTADOS_PEDIDO))
            .where(Pedido.creado_en >= datetime.combine(a, time.min), Pedido.creado_en <= datetime.combine(b, time.max))
            .group_by(Articulo.bodega_codigo)
        ).all()
        return {r[0]: (Decimal(r[1] or 0), int(r[2] or 0)) for r in rows}

    act = agg(desde, hasta)
    ant = agg(desde - timedelta(days=dur), desde - timedelta(days=1))
    nombres = {b.codigo: b.nombre for b in session.scalars(select(Bodega))}
    out = []
    for cod in sorted(set(act) | set(ant), key=lambda c: -float(act.get(c, (0, 0))[0])):
        imp, cajas = act.get(cod, (Decimal(0), 0))
        imp_ant = ant.get(cod, (Decimal(0), 0))[0]
        out.append({
            "bodega": nombres.get(cod, cod),
            "codigo": cod,
            "importe": float(imp),
            "cajas": cajas,
            "importe_anterior": float(imp_ant),
            "variacion": (float(imp / imp_ant) - 1) if imp_ant else None,
        })
    return out


def _docs_stats(session: Session) -> dict:
    docs = session.scalars(select(Documento)).all()
    procesados = [d for d in docs if d.estado not in {"RECIBIDO"}]
    sin_intervencion = [d for d in procesados if d.estado in {"VALIDADO_AUTOMATICO", "EN_MUESTREO"}]
    campos = 0
    for d in procesados:
        n_lineas = len(((d.extraccion_json or {}).get("lineas")) or [])
        campos += 5 + 3 * n_lineas
    correcciones = session.scalar(select(func.count()).select_from(Correccion)) or 0
    tiempos = []
    for d in procesados:
        t = (d.tiempo_proceso_ms or 0) / 60000
        if d.cerrado_en and d.estado in {"CONFIRMADO", "CORREGIDO", "RECHAZADO"}:
            t += max(0.0, (d.cerrado_en - d.recibido_en).total_seconds() / 60)
        tiempos.append(t)
    incs = session.execute(select(Incidencia, Documento.recibido_en).join(Documento)).all()
    resol = [(i.resuelta_en - rec).total_seconds() / 60 for i, rec in incs if i.resuelta_en]
    return {
        "procesados": len(procesados),
        "sin_intervencion": len(sin_intervencion),
        "campos": campos,
        "correcciones": correcciones,
        "tiempo_medio_min": statistics.mean(tiempos) if tiempos else None,
        "incidencias": len(incs),
        "resolucion_min": statistics.mean(resol) if resol else None,
    }


def ahorro_estimado(session: Session, desde: date, hasta: date) -> dict:
    min_alb = utils.param_float(session, "minutos_tecleo_albaran", 3.0)
    min_ped = utils.param_float(session, "minutos_tecleo_pedido", 4.0)
    coste_h = utils.param_float(session, "coste_hora_administracion", 17.0)
    d1, d2 = datetime.combine(desde, time.min), datetime.combine(hasta, time.max)
    albaranes = session.scalar(
        select(func.count()).select_from(Documento).where(
            Documento.estado.in_(["VALIDADO_AUTOMATICO", "EN_MUESTREO"]), Documento.recibido_en >= d1, Documento.recibido_en <= d2
        )
    ) or 0
    digitales = session.scalar(
        select(func.count()).select_from(Pedido).where(
            Pedido.estado.in_(ESTADOS_PEDIDO),
            Pedido.creado_en >= d1,
            Pedido.creado_en <= d2,
            (Pedido.canal == "portal") | (Pedido.mensaje_id.is_not(None)),
        )
    ) or 0
    horas = (albaranes * min_alb + digitales * min_ped) / 60
    return {
        "albaranes_sin_intervencion": albaranes,
        "pedidos_digitales": digitales,
        "minutos_por_albaran": min_alb,
        "minutos_por_pedido": min_ped,
        "horas_evitadas": round(horas, 2),
        "coste_evitado_eur": round(horas * coste_h, 2),
        "nota": "Estimación con parámetros supuestos",
    }


def _escenario_base(session: Session) -> tuple[dict | None, dict | None]:
    from .logistics import scenarios

    lote = scenarios.ultimos(session)
    if not lote:
        return None, None
    return lote[0].resultado_json["semana"], (lote[1].resultado_json["semana"] if len(lote) > 1 else None)


def calcular(session: Session, hoy: date | None = None, dias: int = 30) -> list[Indicador]:
    hoy = hoy or config.today()
    d1, d2 = _rango(hoy, dias)
    per = f"{dias} días"
    peds = _pedidos(session, d1, d2)
    n = len(peds)
    out: list[Indicador] = []

    # --- Comercial ---
    por_canal: dict[str, int] = defaultdict(int)
    for p in peds:
        por_canal[p.canal] += 1
    canales = ["portal", "whatsapp", "audio", "email", "telefono"]
    det = " · ".join(f"{c} {utils.pct(por_canal[c] / n if n else 0)}" for c in canales)
    out.append(Indicador("Comercial", "Pedidos por canal", f"{n} pedidos ({per})", det, DESDE_INICIO, n))
    digitales = sum(1 for p in peds if p.canal == "portal" or p.mensaje_id)
    out.append(Indicador("Comercial", "Pedidos digitales", utils.pct(digitales / n if n else 0, 1), f"{digitales} de {n} (portal + mensajes interpretados)", DESDE_INICIO, digitales / n if n else 0))
    activos = len({p.cliente_codigo for p in peds})
    out.append(Indicador("Comercial", "Clientes activos", str(activos), f"con pedido en los últimos {per}", DESDE_INICIO, activos))
    from .customers import c360

    senales = c360.senales_todos(session, hoy)
    riesgo = [c for c, ss in senales.items() if any(s.tipo == "riesgo" for s in ss)]
    ventas26 = Decimal(0)
    if riesgo:
        ventas26 = session.scalar(
            select(func.sum(Pedido.importe_base)).where(
                Pedido.cliente_codigo.in_(riesgo), Pedido.estado.in_(ESTADOS_PEDIDO), Pedido.creado_en >= datetime.combine(hoy - timedelta(days=182), time.min)
            )
        ) or Decimal(0)
    out.append(Indicador("Comercial", "Clientes en riesgo", str(len(riesgo)), f"{', '.join(riesgo) or 'ninguno'} · ventas anuales asociadas {utils.eur(float(ventas26) * 2, 0)} (26 semanas × 2)", DESDE_INICIO, len(riesgo)))
    vb = ventas_por_bodega(session, hoy - timedelta(days=dias), hoy)
    top = vb[:3]
    det = " · ".join(f"{x['bodega']} {utils.eur(x['importe'], 0)}" + (f" ({'+' if x['variacion'] >= 0 else ''}{utils.pct(x['variacion'])})" if x["variacion"] is not None else "") for x in top)
    out.append(Indicador("Comercial", "Ventas por bodega", utils.eur(sum(x["importe"] for x in vb), 0), det or "sin ventas", DESDE_INICIO, sum(x["importe"] for x in vb)))
    altas = session.scalars(select(AltaCliente)).all()
    conv = sum(1 for a in altas if a.estado == "convertida")
    out.append(Indicador("Comercial", "Altas desde la web", str(len(altas)), f"{conv} convertidas ({utils.pct(conv / len(altas) if altas else 0)})", TRAS_IMPLANTACION, len(altas)))
    importe = sum((Decimal(p.importe_base) for p in peds), Decimal(0))
    out.append(Indicador("Comercial", "Ticket medio", utils.eur(float(importe) / n if n else 0), f"importe base / pedido ({per})", DESDE_INICIO, float(importe) / n if n else 0))

    # --- Servicio (entregas registradas en la app del conductor) ---
    ents = session.execute(select(Entrega, Parada, Pedido).join(Parada, Parada.id == Entrega.parada_id).join(Pedido, Pedido.id == Parada.pedido_id)).all()
    ne = len(ents)
    en_su_dia = sum(1 for e, par, p in ents if e.registrada_en.date() == par.plan.fecha)
    en_franja = 0
    for e, par, _p in ents:
        if par.franja_aviso_inicio and par.llegada_real:
            m = par.llegada_real.hour * 60 + par.llegada_real.minute
            if utils.hhmm_to_min(par.franja_aviso_inicio) <= m <= utils.hhmm_to_min(par.franja_aviso_fin):
                en_franja += 1
    con_inc = sum(1 for e, _par, _p in ents if e.incidencia != "ninguna")
    sin = "sin entregas digitales registradas aún"
    out.append(Indicador("Servicio", "Pedidos entregados en su día", utils.pct(en_su_dia / ne) if ne else "—", f"{en_su_dia} de {ne}" if ne else sin, TRAS_IMPLANTACION, en_su_dia / ne if ne else None))
    out.append(Indicador("Servicio", "Llegadas dentro de la franja avisada", utils.pct(en_franja / ne) if ne else "—", f"{en_franja} de {ne}" if ne else sin, TRAS_IMPLANTACION, en_franja / ne if ne else None))
    out.append(Indicador("Servicio", "Incidencias de entrega", utils.pct(con_inc / ne) if ne else "—", f"{con_inc} de {ne} entregas" if ne else sin, TRAS_IMPLANTACION, con_inc / ne if ne else None))
    tiempos = [(p.confirmado_en - p.creado_en).total_seconds() / 60 for p in peds if p.confirmado_en and p.confirmado_en >= p.creado_en]
    tm = statistics.mean(tiempos) if tiempos else None
    out.append(Indicador("Servicio", "Tiempo hasta confirmar un pedido", f"{utils.num_es(tm, 1)} min" if tm is not None else "—", f"media de {len(tiempos)} pedidos ({per})", DESDE_INICIO, tm))

    # --- Logístico (escenario semanal; se sustituirá por el plan real) ---
    base, fijos = _escenario_base(session)
    sin_esc = "calcula los escenarios en Rutas → Escenarios"

    def log(nombre: str, valor: str, detalle: str, num):
        out.append(Indicador("Logístico", nombre, valor if base else "—", detalle if base else sin_esc, TRAS_IMPLANTACION, num if base else None))

    b = base or {}
    f = fijos or {}
    log("Km por semana", f"{utils.num_es(b.get('km'), 0)} km", f"reparto a demanda (simulado); días fijos por zona: {utils.num_es(f.get('km'), 0)} km", b.get("km"))
    log("Litros y coste de combustible", f"{utils.num_es(b.get('litros'), 0)} l · {utils.eur(b.get('coste_combustible_eur') or 0, 0)}", f"días fijos: {utils.num_es(f.get('litros'), 0)} l · {utils.eur(f.get('coste_combustible_eur') or 0, 0)}", b.get("litros"))
    log("Km por caja entregada", utils.num_es(b.get("km_por_caja"), 2), f"días fijos: {utils.num_es(f.get('km_por_caja'), 2)}", b.get("km_por_caja"))
    log("Horas de conducción y de reparto", f"{utils.num_es(b.get('horas_conduccion'), 1)} h · {utils.num_es(b.get('horas_reparto'), 1)} h", f"días fijos: {utils.num_es(f.get('horas_conduccion'), 1)} h · {utils.num_es(f.get('horas_reparto'), 1)} h", b.get("horas_reparto"))
    log("Ocupación de vehículos", utils.pct(b.get("ocupacion")) if base else "—", f"días fijos: {utils.pct(f.get('ocupacion'))}", b.get("ocupacion"))
    log("Paradas urbanas tras las 14:00", utils.num_es(b.get("paradas_urbanas_tras_14"), 0), f"días fijos: {utils.num_es(f.get('paradas_urbanas_tras_14'), 0)}", b.get("paradas_urbanas_tras_14"))
    log("CO₂ estimado", f"{utils.num_es(b.get('co2_kg'), 0)} kg", f"días fijos: {utils.num_es(f.get('co2_kg'), 0)} kg (litros × 2,64, aproximado)", b.get("co2_kg"))

    # --- Documental (v1) ---
    ds = _docs_stats(session)
    p = ds["procesados"]
    out.append(Indicador("Documental", "Tiempo medio por documento", f"{utils.num_es(ds['tiempo_medio_min'], 1)} min" if ds["tiempo_medio_min"] is not None else "—", f"{p} documentos procesados (lectura + revisión)", DESDE_INICIO, ds["tiempo_medio_min"]))
    out.append(Indicador("Documental", "% documentos sin intervención", utils.pct(ds["sin_intervencion"] / p) if p else "—", f"{ds['sin_intervencion']} de {p} (validados automáticamente o en muestreo)", DESDE_INICIO, ds["sin_intervencion"] / p if p else None))
    correctos = 1 - ds["correcciones"] / ds["campos"] if ds["campos"] else None
    out.append(Indicador("Documental", "% campos correctos", utils.pct(correctos, 1) if correctos is not None else "—", f"{ds['correcciones']} correcciones sobre {ds['campos']} campos leídos", DESDE_INICIO, correctos))
    out.append(Indicador("Documental", "Nº incidencias y tiempo de resolución", str(ds["incidencias"]), f"resolución media {utils.num_es(ds['resolucion_min'], 0)} min" if ds["resolucion_min"] is not None else "sin incidencias resueltas", DESDE_INICIO, ds["incidencias"]))

    # --- Eficiencia ---
    ah = ahorro_estimado(session, hoy - timedelta(days=dias), hoy)
    out.append(Indicador("Eficiencia", "Horas de tecleo evitadas", f"{utils.num_es(ah['horas_evitadas'], 1)} h", f"{ah['albaranes_sin_intervencion']} albaranes × {utils.num_es(ah['minutos_por_albaran'], 1)} min + {ah['pedidos_digitales']} pedidos digitales × {utils.num_es(ah['minutos_por_pedido'], 1)} min ({per})", SUPUESTOS, ah["horas_evitadas"]))
    out.append(Indicador("Eficiencia", "Coste evitado", utils.eur(ah["coste_evitado_eur"]), "horas × coste hora de administración", SUPUESTOS, ah["coste_evitado_eur"]))
    return out


# v4 (10.7): cuatro pestañas y fuente de cada indicador
PESTANAS = ["Reparto", "Pedidos", "Clientes", "Documentos"]
PESTANA_DE = {
    "Pedidos por canal": "Pedidos", "Pedidos digitales": "Pedidos", "Ticket medio": "Pedidos", "Tiempo hasta confirmar un pedido": "Pedidos",
    "Clientes activos": "Clientes", "Clientes en riesgo": "Clientes", "Ventas por bodega": "Clientes", "Altas desde la web": "Clientes",
}
FUENTE = {
    "Comercial": "pedidos, clientes y altas de la base", "Servicio": "entregas registradas en la app del conductor",
    "Logístico": "escenario semanal del motor (simulación)", "Documental": "albaranes en papel leídos y revisados",
    "Eficiencia": "supuestos editables en Datos maestros",
}


def pestana(i: Indicador) -> str:
    if i.bloque in ("Servicio", "Logístico"):
        return "Reparto"
    if i.bloque in ("Documental", "Eficiencia"):
        return "Documentos"
    return PESTANA_DE.get(i.nombre, "Pedidos")


def por_bloque(session: Session, bloque: str | None = None) -> list[Indicador]:
    todos = calcular(session)
    if not bloque:
        return todos
    b = utils.norm_texto(bloque)
    return [i for i in todos if utils.norm_texto(i.bloque).startswith(b[:5])]


__all__ = ["calcular", "por_bloque", "ventas_por_bodega", "ahorro_estimado", "TEXTO_UMBRALES", "BLOQUES", "Parada"]
