"""Modelo de demanda por cliente (etapa E3): ¿pide ese día? (regresión logística) y ¿cuántas cajas? (Poisson).

Variables: día de la semana, si es uno de sus días de reparto, semanas desde el último pedido, mes y tasa
histórica del cliente en sus días. Se guarda con joblib y lo usa el organizador (lista «Llamar»).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np

MAX_SEMANAS_SIN_PEDIR = 12


def caracteristicas(dia_semana: int, programado: bool, semanas_sin: float, mes: int, tasa: float) -> list[float]:
    one = [1.0 if dia_semana == k else 0.0 for k in range(5)]
    return one + [1.0 if programado else 0.0, min(semanas_sin, MAX_SEMANAS_SIN_PEDIR), np.sin(2 * np.pi * mes / 12), np.cos(2 * np.pi * mes / 12), tasa]


@dataclass
class DemandaEntrenada:
    logistica: object
    poisson: object
    tasa: dict[str, float]
    media_cajas: dict[str, float]
    dias: dict[str, list[int]]
    metricas: dict = field(default_factory=dict)
    # v4 (11.10): si el modelo no mejora a las reglas sencillas con intervalo > 0, se usan las reglas
    regla_pide: bool = False
    regla_cajas: bool = False
    tasa_fuera: float = 0.02

    @property
    def descripcion(self) -> str:
        if self.regla_pide and self.regla_cajas:
            return "Regla sencilla (el modelo no la mejora)"
        if self.regla_pide or self.regla_cajas:
            return "Mixto: " + ("regla para «¿pide?»" if self.regla_pide else "modelo para «¿pide?»") + " y " + ("regla para las cajas" if self.regla_cajas else "modelo para las cajas")
        return "Modelo (mejora a la regla sencilla)"

    def _semanas_sin(self, session, cliente: str, fecha: date) -> float:
        from sqlalchemy import func, select

        from ..models import Pedido

        ultimo = session.scalar(
            select(func.max(Pedido.fecha_entrega)).where(Pedido.cliente_codigo == cliente, Pedido.fecha_entrega < fecha, Pedido.estado.notin_(["BORRADOR", "RECHAZADO"]))
        )
        return (fecha - ultimo).days / 7 if ultimo else MAX_SEMANAS_SIN_PEDIR

    def probabilidad(self, session, cliente: str, fecha: date, programado: bool | None = None) -> float:
        if cliente not in self.tasa:
            raise KeyError(cliente)
        prog = (fecha.weekday() in self.dias.get(cliente, [])) if programado is None else programado
        if self.regla_pide:
            return self.tasa[cliente] if prog else self.tasa_fuera
        x = caracteristicas(fecha.weekday(), prog, self._semanas_sin(session, cliente, fecha), fecha.month, self.tasa[cliente])
        return float(self.logistica.predict_proba(np.asarray([x]))[0, 1])

    def probabilidad_tipica(self, cliente: str, dia_semana: int, mes: int) -> float:
        """Probabilidad en un día programado típico (una semana desde el último pedido): para simular calendarios."""
        if self.regla_pide:
            return self.tasa.get(cliente, 0.5)
        x = caracteristicas(dia_semana, True, 1.0, mes, self.tasa.get(cliente, 0.5))
        return float(self.logistica.predict_proba(np.asarray([x]))[0, 1])

    def cajas(self, session, cliente: str, fecha: date) -> float:
        if self.regla_cajas:
            return float(self.media_cajas.get(cliente, 3.0))
        x = [self.media_cajas.get(cliente, 3.0)] + [1.0 if fecha.weekday() == k else 0.0 for k in range(5)]
        return float(self.poisson.predict(np.asarray([x]))[0])


def entrenar_demanda(pedidos: list[tuple[str, date, int]], calendario: dict[str, list[int]], dias: list[date], validacion_desde: date, excluir: set[date]) -> DemandaEntrenada | None:
    """`pedidos`: (cliente, fecha de entrega, cajas). Entrena con los días anteriores a `validacion_desde`."""
    from sklearn.linear_model import LogisticRegression, PoissonRegressor
    from sklearn.metrics import log_loss

    por_cliente: dict[str, dict[date, int]] = {}
    for c, f, cajas in pedidos:
        por_cliente.setdefault(c, {})[f] = por_cliente.get(c, {}).get(f, 0) + cajas
    clientes = sorted(calendario)
    entreno = [d for d in dias if d < validacion_desde and d not in excluir]
    valid = [d for d in dias if d >= validacion_desde and d not in excluir]
    if len(entreno) < 10 or not valid:
        return None
    tasa, media = {}, {}
    for c in clientes:
        prog = [d for d in entreno if d.weekday() in calendario[c]]
        pide = [d for d in prog if d in por_cliente.get(c, {})]
        tasa[c] = (len(pide) + 1) / (len(prog) + 2)
        # sin fuga: ni validación ni semanas retenidas en la media (11.10)
        cs = [v for d, v in por_cliente.get(c, {}).items() if d < validacion_desde and d not in excluir]
        media[c] = float(np.mean(cs)) if cs else 3.0
    fuera = [(c, d) for c in clientes for d in entreno if d.weekday() not in calendario[c]]
    tasa_fuera = (sum(1 for c, d in fuera if d in por_cliente.get(c, {})) + 1) / (len(fuera) + 2)

    def filas(conjunto: list[date]):
        X, y, Xc, yc, dia_y, dia_c, regla_p, regla_c = [], [], [], [], [], [], [], []
        for c in clientes:
            fechas_c = sorted(por_cliente.get(c, {}))
            for d in conjunto:
                anteriores = [f for f in fechas_c if f < d]
                semanas = (d - anteriores[-1]).days / 7 if anteriores else MAX_SEMANAS_SIN_PEDIR
                prog = d.weekday() in calendario[c]
                X.append(caracteristicas(d.weekday(), prog, semanas, d.month, tasa[c]))
                pidio = d in por_cliente.get(c, {})
                y.append(1 if pidio else 0)
                dia_y.append(d)
                regla_p.append(tasa[c] if prog else tasa_fuera)
                if pidio:
                    Xc.append([media[c]] + [1.0 if d.weekday() == k else 0.0 for k in range(5)])
                    yc.append(por_cliente[c][d])
                    dia_c.append(d)
                    regla_c.append(media[c])
        return np.asarray(X), np.asarray(y), np.asarray(Xc), np.asarray(yc), dia_y, dia_c, np.asarray(regla_p), np.asarray(regla_c)

    X, y, Xc, yc, _, _, _, _ = filas(entreno)
    Xv, yv, Xcv, ycv, dia_yv, dia_cv, regla_pv, regla_cv = filas(valid)
    if len(set(y.tolist())) < 2 or not len(yc):
        return None
    lr = LogisticRegression(max_iter=500)
    lr.fit(X, y)
    pois = PoissonRegressor(alpha=1e-3, max_iter=500)
    pois.fit(Xc, yc)
    from .estadistica import bootstrap_pareado

    pm = np.clip(lr.predict_proba(Xv)[:, 1], 1e-6, 1 - 1e-6)
    pr = np.clip(regla_pv, 1e-6, 1 - 1e-6)
    ll_m = -(yv * np.log(pm) + (1 - yv) * np.log(1 - pm))
    ll_r = -(yv * np.log(pr) + (1 - yv) * np.log(1 - pr))
    em = np.abs(pois.predict(Xcv) - ycv) if len(ycv) else np.zeros(0)
    er = np.abs(regla_cv - ycv) if len(ycv) else np.zeros(0)

    def por_dia(valores, dias_v):
        acc: dict = {}
        for v, d in zip(valores, dias_v, strict=True):
            acc.setdefault(d, []).append(v)
        ks = sorted(acc)
        return [float(np.mean(acc[k])) for k in ks]

    iv_p = bootstrap_pareado(por_dia(ll_r, dia_yv), por_dia(ll_m, dia_yv))  # positivo: el modelo mejora
    iv_c = bootstrap_pareado(por_dia(er, dia_cv), por_dia(em, dia_cv)) if len(ycv) else None
    metricas = {
        "log_loss": round(float(log_loss(yv, lr.predict_proba(Xv)[:, 1], labels=[0, 1])), 4),
        "mae_cajas": round(float(np.mean(em)), 3) if len(ycv) else None,
        "regla_log_loss": round(float(np.mean(ll_r)), 4),
        "regla_mae_cajas": round(float(np.mean(er)), 3) if len(ycv) else None,
        "intervalo_pide": iv_p.dict(), "intervalo_cajas": iv_c.dict() if iv_c else None,
        "ejemplos": int(len(y)),
    }
    m = DemandaEntrenada(lr, pois, tasa, media, {c: list(v) for c, v in calendario.items()}, metricas,
                         regla_pide=not iv_p.significativo, regla_cajas=not (iv_c and iv_c.significativo), tasa_fuera=tasa_fuera)
    m.metricas["usa"] = m.descripcion
    return m


__all__ = ["DemandaEntrenada", "entrenar_demanda", "caracteristicas", "timedelta"]
