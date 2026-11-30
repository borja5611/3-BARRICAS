"""Cliente 360 (sección 13): ficha, señales deterministas, modelo de abandono y tareas.

No se envía nada al cliente automáticamente: el comercial decide.
"""

from __future__ import annotations

import statistics
import threading
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from html import escape

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, config, db, utils
from ..history import BODEGAS_ORDEN, PREFERENCIAS
from ..models import Articulo, Bodega, Cliente, EntregaHistorica, LineaPedido, Pedido, TareaComercial

ESTADOS_VALIDOS = ["RECIBIDO", "PENDIENTE_CONFIRMACION", "CONFIRMADO", "PLANIFICADO", "EN_RUTA", "ENTREGADO", "ENTREGADO_CON_INCIDENCIA", "NO_ENTREGADO"]
TEXTO_MODELO = "Estimación orientativa entrenada con datos sintéticos"
TIPO_TAREA = {"riesgo": "riesgo", "caida": "caida", "abandono": "caida", "oportunidad": "oportunidad", "nuevo": "alta"}


@dataclass
class Senal:
    tipo: str  # riesgo | caida | abandono | oportunidad | nuevo
    prioridad: str  # alta | media | baja
    texto: str

    def dict(self) -> dict:
        return {"tipo": self.tipo, "prioridad": self.prioridad, "texto": self.texto}


@dataclass
class PedidoLite:
    fecha: date
    cajas: int
    bodegas: list[str]  # una entrada por línea


def pedidos_cliente(session: Session, codigo: str, hasta: date) -> list[PedidoLite]:
    rows = session.execute(
        select(Pedido.id, Pedido.creado_en, Pedido.total_cajas, Articulo.bodega_codigo)
        .join(LineaPedido, LineaPedido.pedido_id == Pedido.id)
        .join(Articulo, Articulo.codigo == LineaPedido.articulo_codigo)
        .where(Pedido.cliente_codigo == codigo, Pedido.estado.in_(ESTADOS_VALIDOS))
        .where(Pedido.creado_en < datetime.combine(hasta, datetime.min.time()))
        .order_by(Pedido.creado_en, Pedido.id)
    ).all()
    por_id: dict[int, PedidoLite] = {}
    for pid, creado, cajas, bodega in rows:
        if pid not in por_id:
            por_id[pid] = PedidoLite(creado.date(), cajas, [])
        por_id[pid].bodegas.append(bodega)
    return list(por_id.values())


def _todos_los_pedidos(session: Session, hasta: date) -> dict[str, list[PedidoLite]]:
    rows = session.execute(
        select(Pedido.id, Pedido.cliente_codigo, Pedido.creado_en, Pedido.total_cajas, Articulo.bodega_codigo)
        .join(LineaPedido, LineaPedido.pedido_id == Pedido.id)
        .join(Articulo, Articulo.codigo == LineaPedido.articulo_codigo)
        .where(Pedido.estado.in_(ESTADOS_VALIDOS))
        .where(Pedido.creado_en < datetime.combine(hasta, datetime.min.time()))
        .order_by(Pedido.creado_en, Pedido.id)
    ).all()
    por_id: dict[int, tuple[str, PedidoLite]] = {}
    for pid, cli, creado, cajas, bodega in rows:
        if pid not in por_id:
            por_id[pid] = (cli, PedidoLite(creado.date(), cajas, []))
        por_id[pid][1].bodegas.append(bodega)
    out: dict[str, list[PedidoLite]] = defaultdict(list)
    for cli, p in por_id.values():
        out[cli].append(p)
    return out


def senales(cliente: Cliente, pedidos: list[PedidoLite], hoy: date, nombres_bodega: dict[str, str]) -> list[Senal]:
    out: list[Senal] = []
    ini26 = hoy - timedelta(days=182)
    ini8 = hoy - timedelta(days=56)
    ini16 = hoy - timedelta(days=112)
    p26 = [p for p in pedidos if ini26 <= p.fecha < hoy]

    # En riesgo
    if pedidos:
        ultimo = max(p.fecha for p in pedidos)
        dias = (hoy - ultimo).days
        fechas = sorted({p.fecha for p in p26})
        intervalos = [(b - a).days for a, b in zip(fechas, fechas[1:], strict=False)]
        mediana = statistics.median(intervalos) if intervalos else 0
        if dias > max(14, 2 * mediana):
            out.append(Senal("riesgo", "alta", f"En riesgo: {dias} días sin pedir"))

    # Caída de compra
    ult = sum(p.cajas for p in pedidos if ini8 <= p.fecha < hoy)
    prev = sum(p.cajas for p in pedidos if ini16 <= p.fecha < ini8)
    if prev > 0 and ult < 0.70 * prev:
        out.append(Senal("caida", "alta", f"Caída de compra −{round((1 - ult / prev) * 100)} %"))

    # Abandono de bodega
    lineas_9_26 = [b for p in pedidos if ini26 <= p.fecha < ini8 for b in p.bodegas]
    lineas_8 = [b for p in pedidos if ini8 <= p.fecha < hoy for b in p.bodegas]
    if lineas_9_26:
        for b in BODEGAS_ORDEN:
            cuota = lineas_9_26.count(b) / len(lineas_9_26)
            if cuota >= 0.10 and lineas_8.count(b) == 0:
                out.append(Senal("abandono", "media", f"Ha dejado de comprar {nombres_bodega.get(b, b)}"))

    # Oportunidad: bodegas no compradas en 26 semanas que su tipo compra (≥ 0,08)
    compradas = {b for p in p26 for b in p.bodegas}
    pref = PREFERENCIAS.get(cliente.tipo, [])
    candidatas = [b for b, pr in zip(BODEGAS_ORDEN, pref, strict=False) if pr >= 0.08 and b not in compradas]
    if candidatas:
        out.append(
            Senal("oportunidad", "baja", "Oportunidad: bodegas no compradas (" + ", ".join(nombres_bodega.get(b, b) for b in candidatas) + ")")
        )

    # Cliente nuevo
    if (hoy - cliente.alta).days <= 90:
        out.append(Senal("nuevo", "media", "Cliente nuevo: primera revisión a los 60 días"))
    return out


def nombres_bodegas(session: Session) -> dict[str, str]:
    return {b.codigo: b.nombre for b in session.scalars(select(Bodega))}


def senales_todos(session: Session, hoy: date | None = None) -> dict[str, list[Senal]]:
    hoy = hoy or config.today()
    nb = nombres_bodegas(session)
    todos = _todos_los_pedidos(session, hoy)
    return {
        c.codigo: senales(c, todos.get(c.codigo, []), hoy, nb)
        for c in session.scalars(select(Cliente).where(Cliente.activo.is_(True)).order_by(Cliente.codigo))
    }


# ---------------------------------------------------------------------------
# Modelo de probabilidad de abandono (13.3)
# ---------------------------------------------------------------------------

VARIABLES = ["dias_desde_ultimo", "pedidos_8s", "cajas_8s", "variacion_8s", "bodegas_8s", "incidencias_8s"]


def _features(pedidos: list[PedidoLite], incidencias: list[date], t: date) -> list[float] | None:
    previos = [p for p in pedidos if p.fecha < t]
    if not previos:
        return None
    ultimo = max(p.fecha for p in previos)
    p8 = [p for p in previos if p.fecha >= t - timedelta(days=56)]
    p16 = [p for p in previos if t - timedelta(days=112) <= p.fecha < t - timedelta(days=56)]
    c8, c16 = sum(p.cajas for p in p8), sum(p.cajas for p in p16)
    variacion = (c8 / c16 - 1) if c16 else 0.0
    return [
        float((t - ultimo).days),
        float(len(p8)),
        float(c8),
        float(variacion),
        float(len({b for p in p8 for b in p.bodegas})),
        float(sum(1 for d in incidencias if t - timedelta(days=56) <= d < t)),
    ]


@dataclass
class ModeloAbandono:
    modelo: object | None
    auc: float | None
    n_ventanas: int
    positivos: int
    validacion: str

    def probabilidad(self, x: list[float] | None) -> float | None:
        if self.modelo is None or x is None:
            return None
        return float(self.modelo.predict_proba(np.array([x]))[0][1])


def entrenar_abandono(session: Session, hoy: date | None = None) -> ModeloAbandono:
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import StratifiedKFold, cross_val_predict
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    hoy = hoy or config.today()
    todos = _todos_los_pedidos(session, hoy)
    inc = defaultdict(list)
    for cli, f in session.execute(select(EntregaHistorica.cliente_codigo, EntregaHistorica.fecha).where(EntregaHistorica.incidencia.is_not(None))):
        inc[cli].append(f)
    X, y = [], []
    t = hoy - timedelta(days=182 - 56)
    while t <= hoy - timedelta(days=28):
        for cli, peds in todos.items():
            x = _features(peds, inc[cli], t)
            if x is None:
                continue
            X.append(x)
            y.append(int(not any(t <= p.fecha < t + timedelta(days=28) for p in peds)))
        t += timedelta(days=7)
    positivos = sum(y)
    if len(X) < 20 or positivos < 2 or positivos == len(y):
        return ModeloAbandono(None, None, len(X), positivos, "sin datos suficientes")
    Xa, ya = np.array(X), np.array(y)
    pipe = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, class_weight="balanced"))
    folds = min(5, positivos)
    pred = cross_val_predict(pipe, Xa, ya, cv=StratifiedKFold(n_splits=folds, shuffle=True, random_state=0), method="predict_proba")[:, 1]
    auc = float(roc_auc_score(ya, pred))
    pipe.fit(Xa, ya)
    return ModeloAbandono(pipe, auc, len(X), positivos, f"validación cruzada estratificada ({folds} particiones)")


_cache: dict[str, ModeloAbandono] = {}
_lock = threading.Lock()


def modelo_abandono(session: Session, forzar: bool = False) -> ModeloAbandono:
    clave = str(db.get_engine().url)
    with _lock:
        if forzar or clave not in _cache:
            _cache[clave] = entrenar_abandono(session)
        return _cache[clave]


def probabilidades(session: Session) -> dict[str, float | None]:
    m = modelo_abandono(session)
    hoy = config.today()
    todos = _todos_los_pedidos(session, hoy)
    inc = defaultdict(list)
    for cli, f in session.execute(select(EntregaHistorica.cliente_codigo, EntregaHistorica.fecha).where(EntregaHistorica.incidencia.is_not(None))):
        inc[cli].append(f)
    return {cli: m.probabilidad(_features(peds, inc[cli], hoy)) for cli, peds in todos.items()}


# ---------------------------------------------------------------------------
# Tareas (13.4): una abierta por cliente y tipo como máximo
# ---------------------------------------------------------------------------


def generar_tareas(session: Session, usuario: str = "sistema") -> list[TareaComercial]:
    nuevas: list[TareaComercial] = []
    abiertas = {
        (t.cliente_codigo, t.tipo)
        for t in session.scalars(select(TareaComercial).where(TareaComercial.estado == "abierta", TareaComercial.cliente_codigo.is_not(None)))
    }
    for cli, lista in senales_todos(session).items():
        por_tipo: dict[str, list[str]] = defaultdict(list)
        for s in lista:
            por_tipo[TIPO_TAREA[s.tipo]].append(s.texto)
        for tipo, motivos in por_tipo.items():
            if (cli, tipo) in abiertas:
                continue
            t = TareaComercial(
                cliente_codigo=cli,
                tipo=tipo,
                motivo=" · ".join(motivos),
                creada_en=config.now(),
                estado="abierta",
                responsable="comercial",
            )
            session.add(t)
            nuevas.append(t)
            abiertas.add((cli, tipo))
    if nuevas:
        session.flush()
        audit.log(session, usuario, "generar_tareas_comerciales", "tareas", n=len(nuevas))
    return nuevas


def cerrar_tarea(session: Session, t: TareaComercial, estado: str, nota: str, usuario: str) -> None:
    if estado not in {"hecha", "descartada"}:
        raise ValueError(estado)
    t.estado = estado
    t.nota = nota
    audit.log(session, usuario, f"tarea_{estado}", f"tarea:{t.id}", cliente=t.cliente_codigo)


# ---------------------------------------------------------------------------
# Ficha y gráficos SVG
# ---------------------------------------------------------------------------


def cajas_por_semana(pedidos: list[PedidoLite], hoy: date, semanas: int = 26) -> list[tuple[date, int]]:
    lunes_actual = hoy - timedelta(days=hoy.weekday())
    inicio = lunes_actual - timedelta(weeks=semanas)
    out = []
    for i in range(semanas):
        a = inicio + timedelta(weeks=i)
        b = a + timedelta(weeks=1)
        out.append((a, sum(p.cajas for p in pedidos if a <= p.fecha < b)))
    return out


def reparto_bodegas(pedidos: list[PedidoLite], hoy: date) -> list[tuple[str, float]]:
    lineas = [b for p in pedidos if p.fecha >= hoy - timedelta(days=182) for b in p.bodegas]
    if not lineas:
        return []
    return sorted(((b, lineas.count(b) / len(lineas)) for b in set(lineas)), key=lambda x: -x[1])


def svg_semanas(serie: list[tuple[date, int]]) -> str:
    ancho, alto, pad = 640, 180, 24
    maximo = max((v for _, v in serie), default=0) or 1
    w = (ancho - 2 * pad) / max(1, len(serie))
    partes = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ancho} {alto + 24}" role="img" aria-label="Cajas por semana, últimas 26 semanas">']
    partes.append(f'<line x1="{pad}" y1="{alto}" x2="{ancho - pad}" y2="{alto}" stroke="#e5e3dc"/>')
    for i, (lunes, v) in enumerate(serie):
        h = (alto - pad) * v / maximo
        x = pad + i * w
        partes.append(
            f'<rect x="{x + 1:.1f}" y="{alto - h:.1f}" width="{w - 2:.1f}" height="{h:.1f}" fill="#6b1e2e"><title>Semana del {lunes.strftime("%d/%m")}: {v} cajas</title></rect>'
        )
        if i % 4 == 0:
            partes.append(f'<text x="{x:.1f}" y="{alto + 16}" font-size="10" fill="#6e6e73">{lunes.strftime("%d/%m")}</text>')
    partes.append(f'<text x="{pad}" y="12" font-size="10" fill="#6e6e73">máx. {maximo} cajas</text>')
    partes.append("</svg>")
    return "".join(partes)


def svg_barras(items: list[tuple[str, float]]) -> str:
    alto_fila = 22
    partes = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 {alto_fila * len(items) + 4}" role="img" aria-label="Reparto de líneas por bodega">']
    for i, (nombre, v) in enumerate(items):
        y = i * alto_fila
        partes.append(f'<text x="0" y="{y + 15}" font-size="12">{escape(nombre)}</text>')
        partes.append(f'<rect x="150" y="{y + 4}" width="{max(1, 220 * v):.1f}" height="14" fill="#1f5f8b"/>')
        partes.append(f'<text x="{156 + 220 * v:.1f}" y="{y + 15}" font-size="11" fill="#6e6e73">{utils.pct(v)}</text>')
    partes.append("</svg>")
    return "".join(partes)
