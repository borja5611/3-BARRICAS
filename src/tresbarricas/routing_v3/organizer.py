"""Organizador del día (15): a la hora de corte, pedidos de mañana, avisos de pedidos que faltan, planes y carga.

1. Reúne los pedidos confirmados para mañana por ruta.
2. «Llamar antes de las 18:00»: clientes del calendario de mañana con probabilidad de pedir ≥ 0,7 que no han
   pedido, con su teléfono y su pedido habitual.
3. Calcula el plan de cada ruta con la versión de motor campeona y el tráfico de la hora de salida.
4. Se muestra con el mapa, el orden de carga y los avisos; «Aprobar plan» (almacén) genera la hoja del
   conductor, el QR y los avisos de franja de la v2.

Se ejecuta con el botón «Organizar mañana», con `python tasks.py organizar` (Programador de tareas de
Windows) o sola a la hora de corte si la aplicación está abierta (`BARRICAS_ORGANIZAR_AUTO=0` lo desactiva).
"""

from __future__ import annotations

import logging
import os
import threading
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, config, db, utils
from ..models import Cliente, ClienteDia, Pedido
from . import demanda, planes

log = logging.getLogger("tresbarricas.organizador")
UMBRAL_LLAMAR = 0.7


@dataclass
class AvisoLlamar:
    cliente: str
    nombre: str
    telefono: str
    ruta: str
    probabilidad: float
    habitual: str


@dataclass
class ResultadoOrganizar:
    fecha: date
    pedidos_por_ruta: dict[str, int] = field(default_factory=dict)
    llamar: list[AvisoLlamar] = field(default_factory=list)
    planes: dict[str, int] = field(default_factory=dict)  # ruta → id de plan_v3
    errores: list[str] = field(default_factory=list)


def dia_objetivo() -> date:
    return utils.siguiente_laborable(config.today())


def pedido_habitual(session: Session, cliente: str) -> str:
    """Artículos más pedidos en sus últimos 8 pedidos, con la cantidad mediana."""
    peds = session.scalars(
        select(Pedido).where(Pedido.cliente_codigo == cliente, Pedido.estado.notin_(["BORRADOR", "RECHAZADO"])).order_by(Pedido.fecha_entrega.desc(), Pedido.id.desc()).limit(8)
    ).all()
    if not peds:
        return "sin pedidos anteriores"
    cuenta: Counter = Counter()
    cajas: dict[str, list[int]] = {}
    nombres: dict[str, str] = {}
    for p in peds:
        for lp in p.lineas:
            cuenta[lp.articulo_codigo] += 1
            cajas.setdefault(lp.articulo_codigo, []).append(lp.bultos)
            nombres[lp.articulo_codigo] = lp.articulo.denominacion
    trozos = []
    for art, _ in cuenta.most_common(3):
        c = sorted(cajas[art])[len(cajas[art]) // 2]
        trozos.append(f"{c} × {nombres[art]}")
    return ", ".join(trozos)


def avisos_llamar(session: Session, fecha: date) -> list[AvisoLlamar]:
    wd = fecha.weekday()
    programados = session.scalars(select(ClienteDia).where(ClienteDia.dia_semana == wd)).all()
    con_pedido = {p.cliente_codigo for p in session.scalars(select(Pedido).where(Pedido.fecha_entrega == fecha, Pedido.estado.notin_(["BORRADOR", "RECHAZADO"])))}
    modelo = demanda.modelo_actual(session)
    out = []
    for cd in programados:
        if cd.cliente_codigo in con_pedido:
            continue
        c = session.get(Cliente, cd.cliente_codigo)
        if c is None or not c.activo:
            continue
        prob = modelo.probabilidad(session, c.codigo, fecha)
        if prob >= UMBRAL_LLAMAR:
            out.append(AvisoLlamar(c.codigo, c.nombre, c.telefono_whatsapp, cd.ruta_codigo, round(prob, 2), pedido_habitual(session, c.codigo)))
    out.sort(key=lambda a: (-a.probabilidad, a.cliente))
    return out


def organizar(session: Session, fecha: date | None = None, usuario: str = "sistema", segundos: float | None = None) -> ResultadoOrganizar:
    fecha = fecha or dia_objetivo()
    res = ResultadoOrganizar(fecha)
    res.llamar = avisos_llamar(session, fecha)
    ctx = planes.contexto(session)
    for rp in planes.rutas(session):
        res.pedidos_por_ruta[rp.codigo] = len(planes.pedidos_ruta(session, fecha, rp.codigo))
        existente = planes.plan_de(session, fecha, rp.codigo)
        if existente is not None and existente.estado != "borrador":
            res.planes[rp.codigo] = existente.id
            continue
        if not res.pedidos_por_ruta[rp.codigo]:
            continue
        try:
            out = planes.calcular_out(session, fecha, rp.codigo, segundos=segundos, ctx=ctx)
            res.planes[rp.codigo] = planes.guardar(session, out, usuario).id
        except Exception as exc:  # noqa: BLE001 - una ruta con problemas no impide la otra
            log.exception("No se ha podido calcular la ruta %s", rp.codigo)
            res.errores.append(f"{rp.codigo}: {utils.GENERIC_ERROR}")
            audit.log(session, usuario, "error", f"organizar:{rp.codigo}", error=repr(exc)[:300])
    audit.log(session, usuario, "organizar_dia", f"fecha:{fecha.isoformat()}", llamar=len(res.llamar), planes=res.planes)
    return res


def main_cli(fecha: str = "") -> None:
    db.configure(config.settings.db_url)
    f = date.fromisoformat(fecha) if fecha else None
    with db.session_scope() as s:
        r = organizar(s, f)
    print(f"Organizado el {r.fecha.isoformat()}: pedidos {r.pedidos_por_ruta}, planes {r.planes}, llamar a {len(r.llamar)} clientes", flush=True)
    for a in r.llamar:
        print(f"  Llamar a {a.nombre} ({a.telefono}), probabilidad {a.probabilidad:.0%}: {a.habitual}", flush=True)


# ---------------------------------------------------------------------------
# Ejecución automática a la hora de corte (si la aplicación está abierta)
# ---------------------------------------------------------------------------

_hilo: threading.Thread | None = None
_parar = threading.Event()
_hecho: set[date] = set()


def _revisar() -> None:
    ahora = config.now()
    with db.session_scope() as s:
        corte = utils.parse_hhmm(utils.param(s, "hora_corte_pedidos", "18:00"))
        if ahora.time() < corte:
            return
        fecha = dia_objetivo()
        if fecha in _hecho:
            return
        if all(planes.plan_de(s, fecha, rp.codigo) is not None for rp in planes.rutas(s)):
            _hecho.add(fecha)
            return
        organizar(s, fecha, "sistema")
        _hecho.add(fecha)


def _bucle() -> None:
    while not _parar.wait(60):
        try:
            _revisar()
        except Exception:  # noqa: BLE001
            log.exception("Error en la organización automática")


def arrancar_programador() -> bool:
    global _hilo
    if os.environ.get("BARRICAS_ORGANIZAR_AUTO", "1") == "0" or (_hilo is not None and _hilo.is_alive()):
        return False
    _parar.clear()
    _hilo = threading.Thread(target=_bucle, name="organizador", daemon=True)
    _hilo.start()
    return True


__all__ = ["organizar", "avisos_llamar", "pedido_habitual", "arrancar_programador", "main_cli", "timedelta"]
