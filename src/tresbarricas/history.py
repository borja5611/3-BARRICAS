"""Historial sintético de 26 semanas: pedidos y entregas (sección 7).

Semilla 20261130. 26 semanas laborables que terminan el 2026-11-27. Aplica los patrones
de la tabla 6.8 para que Cliente 360 los detecte.

Además genera una pequeña «cartera abierta» de pedidos CONFIRMADOS para los repartos del
01/12 y 02/12 (clientes sin mensajes de demostración), para que el plan de reparto de la
demo tenga contenido. Ver la bitácora (desviaciones).

Uso: python -m tresbarricas.history [--reset]
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import numpy as np
from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from . import config, db, utils
from .logistics import geo, traffic, zones
from .models import (
    Articulo,
    Cliente,
    EntregaHistorica,
    LineaPedido,
    Pedido,
    Tarifa,
    Zona,
)
from .orders.common import formato_numero, precio_unidad

SEMILLA = 20261130
FIN_HISTORIAL = date(2026, 11, 27)
SEMANAS = 26

# Tabla 6.7: probabilidad de que una línea sea de cada bodega, por tipo de cliente.
BODEGAS_ORDEN = ["PIT", "DTA", "PRO", "TGA", "PBO", "EGU", "HAL", "QSA", "AYU", "SSA", "ROP", "MOE"]
PREFERENCIAS: dict[str, list[float]] = {
    "bar": [0.20, 0.05, 0.20, 0.05, 0.15, 0.10, 0.05, 0.00, 0.15, 0.05, 0.00, 0.00],
    "restaurante": [0.12, 0.10, 0.15, 0.12, 0.10, 0.10, 0.08, 0.05, 0.03, 0.05, 0.05, 0.05],
    "hotel": [0.08, 0.08, 0.15, 0.12, 0.10, 0.08, 0.06, 0.06, 0.02, 0.05, 0.08, 0.12],
    "cafeteria": [0.15, 0.00, 0.20, 0.05, 0.25, 0.10, 0.05, 0.00, 0.15, 0.05, 0.00, 0.00],
    "vinoteca": [0.10, 0.15, 0.10, 0.12, 0.08, 0.08, 0.08, 0.12, 0.02, 0.05, 0.05, 0.05],
}

CANALES = ["telefono", "whatsapp", "email"]
CANALES_P = [0.55, 0.35, 0.10]

# Patrones literales de la tabla 6.8
C004_ULTIMO = date(2026, 10, 14)
C017_SIN_PRO_DESDE = date(2026, 9, 21)
C024_FECHAS = [date(2026, 10, 2), date(2026, 10, 13), date(2026, 10, 23), date(2026, 11, 4), date(2026, 11, 16), date(2026, 11, 25)]
C011_RATIO = 0.45
C012_SIN = {"TGA", "QSA"}

# Cartera abierta (fuera de clientes con mensajes M01–M12 y de C004)
CLIENTES_CON_MENSAJE = {"C002", "C006", "C007", "C010", "C011", "C017", "C019", "C021", "C024", "C028"}
CARTERA_FECHAS = [date(2026, 12, 1), date(2026, 12, 2)]


def dias_historial() -> list[date]:
    inicio = FIN_HISTORIAL - timedelta(days=SEMANAS * 7 - 3)  # lunes 2026-06-01
    return utils.laborables_entre(inicio, FIN_HISTORIAL)


def ultimas_8_semanas_desde(hoy: date) -> date:
    return hoy - timedelta(days=56)


def preferencias_cliente(cliente: Cliente, dia: date) -> np.ndarray:
    """Tabla 6.7 con los ajustes de los patrones (C012 sin TGA/QSA; C017 sin PRO desde 21/09)."""
    p = np.array(PREFERENCIAS[cliente.tipo], dtype=float)
    if cliente.codigo == "C012":
        for b in C012_SIN:
            p[BODEGAS_ORDEN.index(b)] = 0.0
    if cliente.codigo == "C017" and dia >= C017_SIN_PRO_DESDE:
        p[BODEGAS_ORDEN.index("PRO")] = 0.0
    return p / p.sum()


@dataclass
class _Orden:
    dia: date
    cliente: str
    cajas: int
    creado_en: datetime
    canal: str
    lineas: list[tuple[str, int]] = field(default_factory=list)
    estado: str = "ENTREGADO"
    fecha_entrega: date | None = None


def _repartir_bultos(rng: np.random.Generator, cajas: int, n: int) -> list[int]:
    base = [1] * n
    resto = cajas - n
    if resto > 0:
        extra = rng.multinomial(resto, [1 / n] * n)
        base = [b + int(e) for b, e in zip(base, extra, strict=True)]
    return base


def _generar_lineas(
    rng: np.random.Generator,
    cliente: Cliente,
    dia: date,
    cajas: int,
    articulos_por_bodega: dict[str, list[str]],
) -> list[tuple[str, int]]:
    n_lineas = min(cajas, 1 + int(rng.poisson(1.5)))
    p = preferencias_cliente(cliente, dia)
    bultos = _repartir_bultos(rng, cajas, n_lineas)
    agregadas: dict[str, int] = {}
    for b in bultos:
        bodega = BODEGAS_ORDEN[int(rng.choice(len(BODEGAS_ORDEN), p=p))]
        arts = articulos_por_bodega[bodega]
        art = arts[int(rng.integers(len(arts)))]
        agregadas[art] = agregadas.get(art, 0) + b
    return list(agregadas.items())


def _ajustar_c011(ordenes: list[_Orden], desde_ult8: date) -> None:
    """C011: últimas 8 semanas exactamente al 45 % de las 8 anteriores (en cajas)."""
    previas = [o for o in ordenes if desde_ult8 - timedelta(days=56) <= o.dia < desde_ult8]
    ultimas = [o for o in ordenes if o.dia >= desde_ult8]
    if not previas or not ultimas:
        return
    objetivo = max(len(ultimas), round(C011_RATIO * sum(o.cajas for o in previas)))
    actual = sum(o.cajas for o in ultimas)
    for o in ultimas:
        o.cajas = max(1, round(o.cajas * objetivo / actual))
    diff = objetivo - sum(o.cajas for o in ultimas)
    i = 0
    while diff != 0 and i < 10000:
        o = ultimas[i % len(ultimas)]
        if diff > 0:
            o.cajas += 1
            diff -= 1
        elif o.cajas > 1:
            o.cajas -= 1
            diff += 1
        i += 1


def generate(session: Session, seed: int = SEMILLA) -> dict:
    """Genera el historial en la base de datos. Devuelve un resumen."""
    rng = np.random.default_rng(seed)
    clientes = session.scalars(select(Cliente).order_by(Cliente.codigo)).all()
    articulos = session.scalars(select(Articulo).where(Articulo.activo.is_(True)).order_by(Articulo.codigo)).all()
    art_by_code = {a.codigo: a for a in articulos}
    articulos_por_bodega: dict[str, list[str]] = defaultdict(list)
    for a in articulos:
        articulos_por_bodega[a.bodega_codigo].append(a.codigo)
    descuentos = {t.codigo: t.descuento_pct for t in session.scalars(select(Tarifa))}
    zonas_map = {z.codigo: z for z in session.scalars(select(Zona))}
    dias = dias_historial()
    hoy = config.today()
    desde_ult8 = ultimas_8_semanas_desde(hoy)

    # 1) Decidir pedidos (día, cliente, cajas) con los patrones de 6.8
    ordenes: list[_Orden] = []
    for dia in dias:
        for c in clientes:
            u = rng.random()
            cajas = max(1, round(rng.normal(c.cajas_media, 0.3 * c.cajas_media)))
            hora = rng.integers(7 * 60 + 30, 10 * 60 + 30)
            canal = CANALES[int(rng.choice(3, p=CANALES_P))]
            if not c.activo or c.alta >= dia:
                continue
            if c.codigo == "C024":
                pide = dia in C024_FECHAS
            elif c.codigo == "C004":
                pide = (u < c.prob_pedido and dia < C004_ULTIMO) or dia == C004_ULTIMO
            else:
                pide = u < c.prob_pedido
            if not pide:
                continue
            creado = datetime.combine(dia, time(int(hora) // 60, int(hora) % 60))
            ordenes.append(_Orden(dia=dia, cliente=c.codigo, cajas=int(cajas), creado_en=creado, canal=canal))

    _ajustar_c011([o for o in ordenes if o.cliente == "C011"], desde_ult8)

    # 2) Cartera abierta para los repartos del 01/12 y 02/12
    cartera: list[_Orden] = []
    zonas_dia = zones.zonas_por_dia(session)
    cli_by_code = {c.codigo: c for c in clientes}
    for f_entrega in CARTERA_FECHAS:
        zonas_f = set(zonas_dia[f_entrega.weekday()])
        for c in clientes:
            u = rng.random()
            cajas = max(1, round(rng.normal(c.cajas_media, 0.3 * c.cajas_media)))
            minuto = int(rng.integers(0, 90))
            canal = CANALES[int(rng.choice(3, p=CANALES_P))]
            if c.zona_codigo not in zonas_f or c.codigo in CLIENTES_CON_MENSAJE or c.codigo == "C004":
                continue
            if u >= c.prob_pedido:
                continue
            # Confirmado antes del corte: viernes 27/11 si su zona reparte en el siguiente día
            # de zona = f_entrega; si no, el lunes 30/11 a primera hora.
            candidatos = [datetime(2026, 11, 27, 16, 0), datetime(2026, 11, 30, 7, 0)]
            creado = None
            for cand in candidatos:
                cuando = cand + timedelta(minutes=minuto)
                if zones.fecha_entrega(session, c.zona_codigo, cuando) == f_entrega:
                    creado = cuando
                    break
            if creado is None:
                continue
            cartera.append(
                _Orden(
                    dia=creado.date(),
                    cliente=c.codigo,
                    cajas=int(cajas),
                    creado_en=creado,
                    canal=canal,
                    estado="CONFIRMADO",
                    fecha_entrega=f_entrega,
                )
            )

    # 3) Líneas
    todas = sorted(ordenes, key=lambda o: (o.creado_en, o.cliente)) + sorted(
        cartera, key=lambda o: (o.creado_en, o.cliente)
    )
    for o in todas:
        o.lineas = _generar_lineas(rng, cli_by_code[o.cliente], o.dia, o.cajas, articulos_por_bodega)

    # 4) Inserción masiva
    start_id = (session.scalar(select(func.max(Pedido.id))) or 0) + 1
    start_linea = (session.scalar(select(func.max(LineaPedido.id))) or 0) + 1
    pedidos_rows, lineas_rows = [], []
    lid = start_linea
    for i, o in enumerate(todas):
        pid = start_id + i
        c = cli_by_code[o.cliente]
        desc = descuentos[c.tarifa]
        importe_total = Decimal("0")
        for art_code, bultos in o.lineas:
            art = art_by_code[art_code]
            pu = precio_unidad(art, desc)
            uds = bultos * art.uds_por_bulto
            imp = utils.money(pu * uds)
            importe_total += imp
            lineas_rows.append(
                {
                    "id": lid,
                    "pedido_id": pid,
                    "articulo_codigo": art_code,
                    "bultos": bultos,
                    "unidades": uds,
                    "precio_unidad": pu,
                    "importe": imp,
                }
            )
            lid += 1
        confirmado = o.creado_en + timedelta(minutes=int(rng.integers(2, 11)))
        pedidos_rows.append(
            {
                "id": pid,
                "numero": formato_numero(o.creado_en.year, pid),
                "cliente_codigo": o.cliente,
                "canal": o.canal,
                "mensaje_id": None,
                "creado_en": o.creado_en,
                "fecha_entrega": o.fecha_entrega or o.dia,
                "estado": o.estado,
                "urgente": False,
                "total_cajas": sum(b for _, b in o.lineas),
                "importe_base": utils.money(importe_total),
                "confirmado_por": "admin",
                "confirmado_en": confirmado,
                "observaciones": "",
            }
        )
    session.execute(insert(Pedido), pedidos_rows)
    session.execute(insert(LineaPedido), lineas_rows)

    # 5) Entregas históricas (reparto actual simulado: FA urbano, FB resto; orden por cercanía)
    factor = utils.param_float(session, "factor_carretera", 1.35)
    deposito = zonas_map["ALG"]
    entregas_rows = []
    por_dia: dict[date, list[_Orden]] = defaultdict(list)
    for o in ordenes:
        por_dia[o.dia].append(o)
    for dia in dias:
        for veh, zonas_veh in (("FA", {"CEN", "CHA", "SAL", "TET"}), ("FB", None)):
            lista = [
                o
                for o in por_dia.get(dia, [])
                if (cli_by_code[o.cliente].zona_codigo in zonas_veh if zonas_veh else cli_by_code[o.cliente].zona_codigo not in {"CEN", "CHA", "SAL", "TET"})
            ]
            dep = geo.Punto("ALG", deposito.lat, deposito.lon, False)

            def _dist_dep(o: _Orden) -> float:
                c = cli_by_code[o.cliente]
                return geo.haversine_km(dep.lat, dep.lon, c.lat, c.lon)

            lista.sort(key=_dist_dep)
            reloj = 7 * 60.0
            pos = dep
            carga = 0
            for o in lista:
                c = cli_by_code[o.cliente]
                punto = geo.Punto(c.codigo, c.lat, c.lon, zonas_map[c.zona_codigo].urbana)
                if carga + o.cajas > 30 and carga > 0:
                    d = geo.distancia_m(pos, dep, factor)
                    reloj += geo.tiempo_s(d, pos, dep, reloj) / 60 + 20
                    pos, carga = dep, 0
                d = geo.distancia_m(pos, punto, factor)
                reloj += geo.tiempo_s(d, pos, punto, reloj) / 60
                minutos = (
                    4
                    + 0.6 * o.cajas
                    + (5 if c.acceso == "escaleras" else 0)
                    + (3 if c.acceso == "peatonal" else 0)
                    + (2 if c.tipo == "hotel" else 0)
                    + rng.normal(0, 1.2)
                )
                minutos = max(2.0, float(minutos))
                u_inc = rng.random()
                incidencia = None
                if u_inc < 0.01:
                    incidencia = "falta"
                elif u_inc < 0.015:
                    incidencia = "rotura"
                entregas_rows.append(
                    {
                        "fecha": dia,
                        "cliente_codigo": c.codigo,
                        "vehiculo_codigo": veh,
                        "cajas": o.cajas,
                        "llegada": utils.min_to_hhmm(reloj),
                        "minutos_servicio": round(minutos, 2),
                        "km_tramo": round(d / 1000, 2),
                        "incidencia": incidencia,
                    }
                )
                reloj += minutos
                pos = punto
                carga += o.cajas
    session.execute(insert(EntregaHistorica), entregas_rows)
    session.flush()
    return {
        "pedidos": len(ordenes),
        "cartera": len(cartera),
        "lineas": len(lineas_rows),
        "entregas": len(entregas_rows),
        "dias": len(dias),
    }


def resumen_mensual(session: Session) -> list[dict]:
    rows = session.execute(
        select(Pedido.creado_en, Pedido.total_cajas, Pedido.importe_base).where(Pedido.estado == "ENTREGADO")
    ).all()
    acc: dict[str, dict] = {}
    for creado, cajas, importe in rows:
        k = creado.strftime("%Y-%m")
        a = acc.setdefault(k, {"mes": k, "pedidos": 0, "cajas": 0, "importe": Decimal("0")})
        a["pedidos"] += 1
        a["cajas"] += cajas
        a["importe"] += Decimal(importe)
    return [acc[k] for k in sorted(acc)]


MARCA_INI = "<!-- historial:inicio -->"
MARCA_FIN = "<!-- historial:fin -->"


def escribir_resumen_bitacora(session: Session, resumen: dict) -> None:
    path = config.DOCS_DIR / "BITACORA.md"
    filas = resumen_mensual(session)
    lineas = [
        MARCA_INI,
        "",
        "### Resumen del historial sintético (semilla 20261130)",
        "",
        f"{resumen['dias']} días laborables (26 semanas, hasta el 27/11/2026): {resumen['pedidos']} pedidos "
        f"entregados, {resumen['entregas']} entregas históricas y {resumen['cartera']} pedidos confirmados en cartera "
        "para el 01/12 y el 02/12.",
        "",
        "| Mes | Pedidos | Cajas | Importe base |",
        "|---|---:|---:|---:|",
    ]
    for f in filas:
        lineas.append(f"| {f['mes']} | {f['pedidos']} | {f['cajas']} | {utils.eur(f['importe'])} |")
    lineas += ["", MARCA_FIN]
    bloque = "\n".join(lineas)
    texto = path.read_text(encoding="utf-8") if path.exists() else ""
    if MARCA_INI in texto and MARCA_FIN in texto:
        ini = texto.index(MARCA_INI)
        fin = texto.index(MARCA_FIN) + len(MARCA_FIN)
        texto = texto[:ini] + bloque + texto[fin:]
    else:
        texto = texto.rstrip("\n") + "\n\n" + bloque + "\n"
    path.write_text(texto, encoding="utf-8")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Genera el historial sintético de 3-BARRICAS")
    parser.add_argument("--reset", action="store_true", help="Regenera aunque ya exista historial")
    parser.add_argument("--sin-bitacora", action="store_true", help="No actualiza docs/BITACORA.md")
    args = parser.parse_args(argv)
    db.create_all()
    with db.session_scope() as session:
        existe = session.scalar(select(func.count()).select_from(EntregaHistorica))
        if existe and not args.reset:
            print(f"Ya hay historial ({existe} entregas). Usa --reset para regenerarlo.")
            return
        if existe:
            session.execute(delete(EntregaHistorica))
            session.execute(delete(LineaPedido))
            session.execute(delete(Pedido))
        resumen = generate(session)
        if not args.sin_bitacora:
            escribir_resumen_bitacora(session, resumen)
    print(
        f"Historial generado: {resumen['pedidos']} pedidos, {resumen['entregas']} entregas, "
        f"{resumen['cartera']} pedidos en cartera."
    )


if __name__ == "__main__":
    main()
