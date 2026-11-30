"""Plan manual simulado (escenario 5) y recálculo de horas de una secuencia fija de paradas.

Reparto «a ojo» de la v1: FA zonas urbanas (CEN, CHA, SAL, TET), FB el resto; orden por cercanía al
almacén; sin aplazamientos; recarga en Algete cuando la furgoneta se llena. Plan simulado, no medido.
"""

from __future__ import annotations

from .. import utils
from . import geo, solver

ZONAS_FA = {"CEN", "CHA", "SAL", "TET"}
ETIQUETA = "Plan manual simulado, no medido. En el piloto se sustituye por el plan real del jefe de almacén."


def _viaje(a: geo.Punto, b: geo.Punto, reloj_min: float, factor: float) -> tuple[int, float]:
    d = geo.distancia_m(a, b, factor)
    return d, geo.tiempo_s(d, a, b, reloj_min) / 60


def simular_vehiculo(
    vueltas: list[list[solver.ParadaIn]],
    v: solver.VehiculoIn,
    p: solver.Parametros,
    deposito: tuple[float, float],
) -> dict:
    """Recorre las vueltas en el orden dado con tráfico por franja. Espera a la apertura de la ventana."""
    dep = geo.Punto("ALG", *deposito)
    reloj = float(utils.hhmm_to_min(v.inicio))
    inicio_ruta = reloj
    out_vueltas = []
    min_cond = 0.0
    for nv, paradas in enumerate(vueltas, start=1):
        if not paradas:
            continue
        if out_vueltas:
            reloj += p.minutos_carga
        pos = dep
        metros = 0
        vu = {"vuelta": nv, "paradas": [], "cajas": 0, "inicio": utils.min_to_hhmm(reloj)}
        ini_vuelta = reloj
        for par in paradas:
            punto = geo.Punto(par.cliente, par.lat, par.lon, par.urbana, par.zbe)
            d, t = _viaje(pos, punto, reloj, p.factor_carretera)
            metros += d
            min_cond += t
            reloj += t
            reloj = max(reloj, utils.hhmm_to_min(par.ventana_inicio))
            llegada = reloj
            reloj += par.servicio_min
            vu["paradas"].append({
                "ref": par.ref,
                "numero": par.numero,
                "cliente": par.cliente,
                "nombre": par.nombre,
                "zona": par.zona,
                "urbana": par.urbana,
                "lat": par.lat,
                "lon": par.lon,
                "cajas": par.cajas,
                "ventana": f"{par.ventana_inicio}–{par.ventana_fin}",
                "llegada": utils.min_to_hhmm(llegada),
                "llegada_min": round(llegada, 1),
                "salida": utils.min_to_hhmm(reloj),
                "servicio_min": round(par.servicio_min, 1),
                "en_ventana": utils.hhmm_to_min(par.ventana_inicio) <= llegada <= utils.hhmm_to_min(par.ventana_fin),
                "obligatorio": par.obligatorio,
                "n_pedidos": par.n_pedidos,
            })
            vu["cajas"] += par.cajas
            pos = punto
        d, t = _viaje(pos, dep, reloj, p.factor_carretera)
        metros += d
        min_cond += t
        reloj += t
        vu["km"] = round(metros / 1000, 2)
        vu["fin"] = utils.min_to_hhmm(reloj)
        vu["minutos"] = round(reloj - ini_vuelta, 1)
        out_vueltas.append(vu)
    for i, vu in enumerate(out_vueltas, start=1):
        vu["vuelta"] = i
    return {
        "codigo": v.codigo,
        "nombre": v.nombre,
        "etiqueta": v.etiqueta,
        "capacidad": v.capacidad,
        "vueltas": out_vueltas,
        "km_total": round(sum(vu["km"] for vu in out_vueltas), 2),
        "minutos_conduccion": round(min_cond, 1),
        "minutos_servicio": round(sum(pp["servicio_min"] for vu in out_vueltas for pp in vu["paradas"]), 1),
        "minutos_reparto": round(reloj - inicio_ruta, 1) if out_vueltas else 0.0,
        "inicio": utils.min_to_hhmm(inicio_ruta),
        "fin": utils.min_to_hhmm(reloj),
        "ocupacion_media": round(sum(vu["cajas"] for vu in out_vueltas) / (v.capacidad * len(out_vueltas)), 3) if out_vueltas else 0.0,
    }


def plan_manual(
    paradas: list[solver.ParadaIn],
    vehiculos: list[solver.VehiculoIn],
    p: solver.Parametros,
    deposito: tuple[float, float],
) -> dict:
    por_codigo = {v.codigo: v for v in vehiculos}
    asignacion = {"FA": [x for x in paradas if x.zona in ZONAS_FA], "FB": [x for x in paradas if x.zona not in ZONAS_FA]}
    vehs = []
    for codigo, lista in asignacion.items():
        v = por_codigo.get(codigo)
        if v is None or not lista:
            continue
        lista = sorted(lista, key=lambda x: geo.haversine_km(deposito[0], deposito[1], x.lat, x.lon))
        vueltas: list[list[solver.ParadaIn]] = [[]]
        carga = 0
        for x in lista:
            if carga + x.cajas > v.capacidad and vueltas[-1]:
                vueltas.append([])
                carga = 0
            vueltas[-1].append(x)
            carga += x.cajas
        vehs.append(simular_vehiculo(vueltas, v, p, deposito))
    avisos = [ETIQUETA]
    for vo in vehs:
        for vu in vo["vueltas"]:
            for pp in vu["paradas"]:
                if pp["urbana"] and pp["llegada_min"] >= solver.HORA_DUM_MIN:
                    avisos.append(f"Horario DUM: {pp['nombre']} ({vo['codigo']}) queda a las {pp['llegada']}, después de las 14:00.")
    return {
        "motor": "Plan manual simulado",
        "vehiculos": vehs,
        "aplazados": [],
        "kpis": solver._kpis(vehs, [], sum(x.n_pedidos for x in paradas), p, vehiculos),
        "orden_carga": {vo["codigo"]: [[pp["cliente"] for pp in reversed(vu["paradas"])] for vu in vo["vueltas"]] for vo in vehs},
        "avisos": avisos,
        "pasadas": [],
    }
