"""Reglas deterministas de pedido P01–P09 (sección 9.5)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import utils
from ..logistics import zones
from ..models import Articulo, Cliente, MensajeEntrante, Pedido, Zona

SEVERIDAD = {
    "P01": "bloqueante",
    "P02": "bloqueante",
    "P03": "bloqueante",
    "P04": "bloqueante",
    "P05": "aviso",
    "P06": "aviso",
    "P07": "aviso",
    "P08": "aviso",
    "P09": "bloqueante",
}
ESTADOS_ACTIVOS = {
    "RECIBIDO",
    "PENDIENTE_CONFIRMACION",
    "CONFIRMADO",
    "PLANIFICADO",
    "EN_RUTA",
}


@dataclass
class Hallazgo:
    regla: str
    mensaje: str
    severidad: str = ""

    def __post_init__(self):
        self.severidad = self.severidad or SEVERIDAD[self.regla]


@dataclass
class Resultado:
    hallazgos: list[Hallazgo] = field(default_factory=list)
    fecha_propuesta: date | None = None
    union_con: dict | None = None
    total_cajas: int = 0
    lineas_validas: list[dict] = field(default_factory=list)

    @property
    def reglas(self) -> list[str]:
        return [h.regla for h in self.hallazgos]

    @property
    def bloqueantes(self) -> list[Hallazgo]:
        return [h for h in self.hallazgos if h.severidad == "bloqueante"]

    def dict(self) -> dict:
        return {
            "hallazgos": [asdict(h) for h in self.hallazgos],
            "fecha_propuesta": self.fecha_propuesta.isoformat() if self.fecha_propuesta else None,
            "union_con": self.union_con,
            "total_cajas": self.total_cajas,
        }


def cliente_por_remitente(session: Session, remitente: str) -> Cliente | None:
    r = (remitente or "").strip().lower()
    if not r:
        return None
    return session.scalar(
        select(Cliente).where((Cliente.telefono_whatsapp == remitente.strip()) | (Cliente.email == r))
    )


def proponer_fecha(
    session: Session, cliente: Cliente, momento: datetime, fecha_solicitada: date | None, urgente: bool = False
) -> date:
    """Fecha de entrega: la solicitada si es día de su zona y no anterior a la mínima; si no, la mínima (9.2)."""
    minima = zones.fecha_entrega(session, cliente.zona_codigo, momento, urgente=urgente, cliente=cliente.codigo)
    if fecha_solicitada and fecha_solicitada >= minima:
        if urgente and utils.es_laborable(fecha_solicitada):
            return fecha_solicitada
        if zones.es_dia_de_zona(session, cliente.zona_codigo, fecha_solicitada, cliente=cliente.codigo):
            return fecha_solicitada
    return minima


def _parse_fecha(valor) -> date | None:
    if not valor:
        return None
    if isinstance(valor, date):
        return valor
    try:
        return date.fromisoformat(str(valor))
    except ValueError:
        return None


def evaluar(
    session: Session,
    interp: dict,
    cliente: Cliente | None,
    remitente: str,
    momento: datetime,
    umbral: float,
    mensaje_id: int | None = None,
    pedido_id: int | None = None,
    texto_mensaje: str = "",
    urgente: bool = False,
) -> Resultado:
    res = Resultado()
    out = res.hallazgos

    # P01
    if cliente is None or not cliente.activo:
        out.append(Hallazgo("P01", f"No se reconoce el remitente {remitente}"))

    es_pedido = bool(interp.get("es_pedido"))
    if not es_pedido:
        out.append(Hallazgo("P09", "El mensaje no parece un pedido"))
        return _ordenar(res)

    lineas = interp.get("lineas") or []
    if not lineas:
        out.append(Hallazgo("P02", f'No se identifica el artículo en "{texto_mensaje.strip()}"'))
    for linea in lineas:
        texto = linea.get("texto_original") or ""
        cod = linea.get("articulo_codigo")
        art = session.get(Articulo, cod) if cod else None
        ok = True
        if art is None or not art.activo:
            out.append(Hallazgo("P02", f'No se identifica el artículo en "{texto}"'))
            ok = False
        b = linea.get("bultos")
        if not (isinstance(b, int) and not isinstance(b, bool) and b > 0):
            if art is not None or b is not None:  # sin artículo ni cantidad basta con P02 (p. ej. «lo de siempre»)
                out.append(Hallazgo("P03", f'Cantidad no válida en "{texto}"'))
            ok = False
        conf = linea.get("confianza")
        if conf is not None and float(conf) < umbral:
            out.append(Hallazgo("P04", f'Lectura dudosa: "{texto}"'))
        if ok:
            res.lineas_validas.append({"articulo_codigo": cod, "bultos": int(b)})

    if cliente is None or not res.lineas_validas:
        return _ordenar(res)

    total = sum(lv["bultos"] for lv in res.lineas_validas)
    res.total_cajas = total
    solicitada = _parse_fecha(interp.get("fecha_solicitada"))
    fecha = proponer_fecha(session, cliente, momento, solicitada, urgente)
    res.fecha_propuesta = fecha

    # P06
    if solicitada is not None and solicitada != fecha:
        zona = session.get(Zona, cliente.zona_codigo)
        dias = zones.dias_cliente(session, cliente)
        proximo = zones.siguiente_dia_zona(dias, solicitada, incluido=True) if dias else fecha
        if proximo < fecha:
            proximo = fecha
        out.append(
            Hallazgo(
                "P06",
                f"El {utils.fecha_corta(solicitada)} no hay reparto en {zona.nombre}; próximo: {utils.fecha_corta(proximo)}",
            )
        )

    # P07: otro pedido (o mensaje anterior pendiente) del mismo cliente para la misma fecha
    otro = session.scalar(
        select(Pedido)
        .where(Pedido.cliente_codigo == cliente.codigo, Pedido.fecha_entrega == fecha)
        .where(Pedido.estado.in_(ESTADOS_ACTIVOS))
        .where(Pedido.id != (pedido_id or -1))
        .order_by(Pedido.id)
    )
    extra_cajas = 0
    if otro is not None:
        res.union_con = {"tipo": "pedido", "id": otro.id, "numero": otro.numero}
        extra_cajas = otro.total_cajas
    elif mensaje_id is not None:
        previos = session.scalars(
            select(MensajeEntrante)
            .where(MensajeEntrante.id < mensaje_id, MensajeEntrante.estado.in_(["nuevo", "interpretado"]))
            .order_by(MensajeEntrante.id)
        ).all()
        for m in previos:
            r = (m.interpretacion_json or {}).get("_reglas") or {}
            if r.get("cliente") == cliente.codigo and r.get("fecha_propuesta") == fecha.isoformat():
                res.union_con = {"tipo": "mensaje", "id": m.id, "numero": f"mensaje #{m.id}"}
                extra_cajas = int(r.get("total_cajas") or 0)
                break
    if res.union_con is not None:
        out.append(Hallazgo("P07", "Ya hay un pedido para ese día: se propone unirlos"))

    # P05 (si se propone unir, cuenta el total unido)
    minimo = int(utils.param_float(session, "pedido_minimo_cajas", 3))
    if total + extra_cajas < minimo:
        out.append(Hallazgo("P05", f"Pedido por debajo del mínimo ({total + extra_cajas} cajas)"))

    # P08
    if total > 3 * cliente.cajas_media:
        out.append(Hallazgo("P08", "Volumen inusual para este cliente"))
    return _ordenar(res)


def _ordenar(res: Resultado) -> Resultado:
    vistos = []
    unicos = []
    for h in sorted(res.hallazgos, key=lambda h: h.regla):
        clave = (h.regla, h.mensaje)
        if clave not in vistos:
            vistos.append(clave)
            unicos.append(h)
    res.hallazgos = unicos
    return res
