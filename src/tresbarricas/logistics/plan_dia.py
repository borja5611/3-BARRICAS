"""Plan del día y aprobación (10.7). Sin aprobación no hay avisos ni hojas de conductor."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, config, utils
from ..models import Escenario, Parada, Pedido, PlanReparto, Vehiculo
from ..notify import outbox
from ..orders import pipeline
from . import datos, manual_plan, service_time, solver, zones

ESTADOS_ACTIVOS = ["aprobado", "en_curso"]


def manana() -> date:
    return utils.siguiente_laborable(config.today())


def plan_de(session: Session, fecha: date) -> PlanReparto | None:
    return session.scalar(
        select(PlanReparto).where(PlanReparto.fecha == fecha, PlanReparto.estado != "cerrado").order_by(PlanReparto.id.desc())
    )


def resultado(session: Session, plan: PlanReparto) -> dict | None:
    e = session.get(Escenario, plan.escenario_id) if plan.escenario_id else None
    return e.resultado_json if e else None


def calcular(session: Session, fecha: date, usuario: str) -> PlanReparto:
    plan = plan_de(session, fecha)
    if plan is not None and plan.estado != "borrador":
        raise HTTPException(409, "El plan de ese día ya está aprobado.")
    pedidos = datos.pedidos_confirmados(session, fecha)
    paradas_in = datos.paradas_de_pedidos(session, pedidos, fecha)
    vehs = datos.vehiculos(session, ["FA", "FB"])
    res = solver.resolver(paradas_in, vehs, datos.parametros(session), datos.deposito(session))
    res["modelo_tiempos"] = service_time.modelo_actual(session).descripcion
    esc = Escenario(
        nombre=f"Plan del día {utils.fecha_corta(fecha)}",
        tipo="dias_por_zona",
        fecha_inicio=fecha,
        dias=1,
        factor_demanda=1.0,
        vehiculos=[v.codigo for v in vehs],
        creado_por=usuario,
        creado_en=config.now(),
        resultado_json=res,
        estado="calculado",
    )
    session.add(esc)
    session.flush()
    if plan is None:
        plan = PlanReparto(fecha=fecha, estado="borrador")
        session.add(plan)
        session.flush()
    else:
        plan.paradas.clear()
        session.flush()
    plan.escenario_id = esc.id
    _paradas_desde_resultado(session, plan, res)
    audit.log(session, usuario, "calcular_plan", f"plan:{plan.id}", fecha=fecha.isoformat(), pedidos=len(pedidos))
    return plan


def _paradas_desde_resultado(session: Session, plan: PlanReparto, res: dict) -> None:
    pedidos = {p.id: p for p in session.scalars(select(Pedido).where(Pedido.id.in_(
        [pp["ref"] for v in res["vehiculos"] for vu in v["vueltas"] for pp in vu["paradas"]] + [a["ref"] for a in res["aplazados"]]
    )))}
    for v in res["vehiculos"]:
        for vu in v["vueltas"]:
            for orden, pp in enumerate(vu["paradas"], start=1):
                p = pedidos[pp["ref"]]
                plan.paradas.append(Parada(
                    vehiculo_codigo=v["codigo"], vuelta=vu["vuelta"], orden=orden, pedido_id=p.id,
                    cliente_codigo=p.cliente_codigo, llegada_prevista=pp["llegada"], estado="pendiente",
                ))
    for orden, a in enumerate(res["aplazados"], start=1):
        p = pedidos[a["ref"]]
        plan.paradas.append(Parada(
            vehiculo_codigo=None, vuelta=0, orden=orden, pedido_id=p.id, cliente_codigo=p.cliente_codigo,
            llegada_prevista=None, estado="pendiente",
        ))
    session.flush()


def _parada_in(session: Session, par: Parada, fecha: date) -> solver.ParadaIn:
    p = par.pedido
    return datos.parada(session, p.cliente, p.total_cajas, fecha, p.id, p.urgente, p.numero)


def recalcular_horas(session: Session, plan: PlanReparto) -> dict:
    """Recalcula las llegadas con el orden actual de las paradas (tras un cambio manual)."""
    vehs = {v.codigo: v for v in datos.vehiculos(session)}
    params = datos.parametros(session)
    dep = datos.deposito(session)
    out_vehs = []
    for codigo in sorted({p.vehiculo_codigo for p in plan.paradas if p.vehiculo_codigo}):
        paradas = sorted([p for p in plan.paradas if p.vehiculo_codigo == codigo], key=lambda p: (p.vuelta, p.orden))
        vueltas_n = sorted({p.vuelta for p in paradas})
        secuencias = [[_parada_in(session, p, plan.fecha) for p in paradas if p.vuelta == n] for n in vueltas_n]
        vo = manual_plan.simular_vehiculo(secuencias, vehs[codigo], params, dep)
        # Guarda las nuevas llegadas en las paradas
        por_ref = {pp["ref"]: pp for vu in vo["vueltas"] for pp in vu["paradas"]}
        for p in paradas:
            p.llegada_prevista = por_ref[p.pedido_id]["llegada"]
        out_vehs.append(vo)
    aplazados = [
        solver._aplazado(_parada_in(session, p, plan.fecha), "aplazado") for p in plan.paradas if not p.vehiculo_codigo
    ]
    total = len(plan.paradas)
    avisos = []
    for v in vehs.values():
        if v.etiqueta.upper() in solver.ETIQUETAS_SIN_ZBE:
            avisos.append(f"{v.nombre} (etiqueta {v.etiqueta}) no entra en Madrid Centro (ZBE).")
    for vo in out_vehs:
        for vu in vo["vueltas"]:
            for pp in vu["paradas"]:
                if pp["urbana"] and pp["llegada_min"] >= solver.HORA_DUM_MIN:
                    avisos.append(f"Horario DUM: {pp['nombre']} ({vo['codigo']}) queda a las {pp['llegada']}, después de las 14:00.")
                if not pp["en_ventana"]:
                    avisos.append(f"Fuera de ventana: {pp['nombre']} ({vo['codigo']}) llega a las {pp['llegada']} (ventana {pp['ventana']}).")
    res = {
        "motor": "Plan modificado por el jefe de almacén (horas recalculadas)",
        "vehiculos": out_vehs,
        "aplazados": aplazados,
        "kpis": solver._kpis(out_vehs, aplazados, total, params, list(vehs.values())),
        "orden_carga": {vo["codigo"]: [[pp["cliente"] for pp in reversed(vu["paradas"])] for vu in vo["vueltas"]] for vo in out_vehs},
        "avisos": avisos,
        "pasadas": [],
        "modificado_manual": True,
        "modelo_tiempos": service_time.modelo_actual(session).descripcion,
    }
    esc = session.get(Escenario, plan.escenario_id)
    esc.resultado_json = res
    return res


def mover(session: Session, plan: PlanReparto, parada_id: int, vehiculo: str, vuelta: int, usuario: str) -> None:
    if plan.estado != "borrador":
        raise HTTPException(409, "Solo se pueden mover paradas de un plan en borrador.")
    par = session.get(Parada, parada_id)
    if par is None or par.plan_id != plan.id:
        raise HTTPException(404)
    if vehiculo == "":
        destino_veh = None
    else:
        destino_veh = session.get(Vehiculo, vehiculo)
        if destino_veh is None or vuelta not in (1, 2):
            raise HTTPException(422, "Furgoneta o vuelta no válida.")
        if destino_veh.etiqueta_dgt.upper() in solver.ETIQUETAS_SIN_ZBE and par.cliente.zona.zbe_centro:
            raise HTTPException(409, f"{destino_veh.nombre} (etiqueta {destino_veh.etiqueta_dgt}) no puede entrar en la ZBE de Madrid Centro.")
        carga = sum(p.pedido.total_cajas for p in plan.paradas if p.vehiculo_codigo == vehiculo and p.vuelta == vuelta and p.id != par.id)
        if carga + par.pedido.total_cajas > destino_veh.capacidad_cajas:
            raise HTTPException(409, f"La vuelta {vuelta} de {destino_veh.nombre} superaría {destino_veh.capacidad_cajas} cajas.")
    origen = (par.vehiculo_codigo, par.vuelta)
    if destino_veh is None:
        par.vehiculo_codigo, par.vuelta = None, 0
        par.orden = 1 + max((p.orden for p in plan.paradas if not p.vehiculo_codigo and p.id != par.id), default=0)
    else:
        # Inserta en la posición que menos distancia añade dentro de la vuelta destino
        from . import geo

        dep = datos.deposito(session)
        seq = sorted([p for p in plan.paradas if p.vehiculo_codigo == vehiculo and p.vuelta == vuelta and p.id != par.id], key=lambda p: p.orden)
        pts = [geo.Punto("ALG", *dep)] + [geo.Punto(p.cliente_codigo, p.cliente.lat, p.cliente.lon) for p in seq] + [geo.Punto("ALG", *dep)]
        nuevo = geo.Punto(par.cliente_codigo, par.cliente.lat, par.cliente.lon)
        mejor, mejor_i = None, 0
        for i in range(len(pts) - 1):
            extra = geo.haversine_km(pts[i].lat, pts[i].lon, nuevo.lat, nuevo.lon) + geo.haversine_km(nuevo.lat, nuevo.lon, pts[i + 1].lat, pts[i + 1].lon) - geo.haversine_km(pts[i].lat, pts[i].lon, pts[i + 1].lat, pts[i + 1].lon)
            if mejor is None or extra < mejor:
                mejor, mejor_i = extra, i
        seq.insert(mejor_i, par)
        par.vehiculo_codigo, par.vuelta = vehiculo, vuelta
        for n, p in enumerate(seq, start=1):
            p.orden = n
    # Renumera la vuelta de origen
    if origen[0]:
        for n, p in enumerate(sorted([p for p in plan.paradas if p.vehiculo_codigo == origen[0] and p.vuelta == origen[1]], key=lambda p: p.orden), start=1):
            p.orden = n
    session.flush()
    recalcular_horas(session, plan)
    audit.log(session, usuario, "mover_parada", f"plan:{plan.id}", parada=par.id, desde=list(origen), hacia=[vehiculo, vuelta])


def aprobar(session: Session, plan: PlanReparto, usuario: str) -> int:
    """Aprueba el plan: pedidos a PLANIFICADO y avisos de franja en la bandeja de salida."""
    if plan.estado != "borrador":
        raise HTTPException(409, "El plan ya está aprobado.")
    if not any(p.vehiculo_codigo for p in plan.paradas):
        raise HTTPException(409, "El plan no tiene paradas asignadas.")
    margen = int(utils.param_float(session, "margen_aviso_min", 20))
    plan.estado = "aprobado"
    plan.aprobado_por = usuario
    plan.aprobado_en = config.now()
    avisos = 0
    for par in plan.paradas:
        p = par.pedido
        if par.vehiculo_codigo:
            llegada = utils.hhmm_to_min(par.llegada_prevista)
            par.franja_aviso_inicio = utils.min_to_hhmm(llegada - margen)
            par.franja_aviso_fin = utils.min_to_hhmm(llegada + margen)
            pipeline.transicion(p, "PLANIFICADO")
            outbox.notificar(
                session, p.cliente_codigo, "franja", relacion=f"parada:{par.id}", usuario=usuario,
                fecha_corta=utils.fecha_dm(plan.fecha), local=p.cliente.nombre,
                inicio=par.franja_aviso_inicio, fin=par.franja_aviso_fin,
            )
            avisos += 1
        else:
            dias = zones.dias_por_zona(session)[p.cliente.zona_codigo]
            p.fecha_entrega = zones.siguiente_dia_zona(dias, plan.fecha)
            audit.log(session, usuario, "aplazar_pedido", f"pedido:{p.numero}", fecha_entrega=p.fecha_entrega.isoformat())
    audit.log(session, usuario, "aprobar_plan", f"plan:{plan.id}", fecha=plan.fecha.isoformat(), avisos=avisos)
    return avisos


def hoja_conductor(session: Session, vehiculo: str) -> tuple[PlanReparto | None, list[Parada]]:
    """Hoja del día: el plan aprobado más próximo (desde hoy) con paradas para la furgoneta."""
    planes = session.scalars(
        select(PlanReparto)
        .where(PlanReparto.estado.in_(ESTADOS_ACTIVOS), PlanReparto.fecha >= config.today())
        .order_by(PlanReparto.fecha)
    ).all()
    for plan in planes:
        paradas = sorted([p for p in plan.paradas if p.vehiculo_codigo == vehiculo], key=lambda p: (p.vuelta, p.orden))
        if paradas:
            return plan, paradas
    return None, []


def fechas_con_pedidos(session: Session) -> list[date]:
    hoy = config.today()
    rows = session.scalars(
        select(Pedido.fecha_entrega).where(Pedido.estado == "CONFIRMADO", Pedido.fecha_entrega > hoy).distinct().order_by(Pedido.fecha_entrega)
    ).all()
    return [d for d in rows if d and d <= hoy + timedelta(days=14)]
