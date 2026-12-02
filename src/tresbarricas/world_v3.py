"""Mundo sintético v3 (sección 14). Semilla 20261130.

90 clientes ficticios colocados en calles del grafo (OpenStreetMap o, sin descarga, la rejilla sintética),
dos rutas (NORTE con FA y MADRID con FB), calendario inicial en `cliente_dia`, pedidos de 14.3 y 26
semanas de historia con planes resueltos con el **perfil por defecto** y tramos «reales» con el sesgo oculto
de 11.5 (A0 a las 08:00–09:30 un 25 % más lento; A3 un 10 % más rápido; ruido log-normal σ = 0,15).
Para cada día y ruta, además, el «orden habitual» simulado del conductor (vecino más cercano desde Algete
con un 20 % de intercambios aleatorios).

Va en una base nueva (`data/tresbarricas_v3.sqlite3`); la de la v2 se conserva.
"""

from __future__ import annotations

import math
import time as _time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config, db, history, seed, utils
from .geo import grafo as grafo_mod
from .geo import snap, td_matrix
from .geo.router import Router
from .logistics import service_time
from .models import (
    Articulo,
    Cliente,
    ClienteDia,
    EntregaHistorica,
    LineaPedido,
    NodoCliente,
    OrdenHabitual,
    Parametro,
    ParadaV3,
    Pedido,
    PlanV3,
    RutaPlantilla,
    Tarifa,
    TramoReal,
    Usuario,
    Vehiculo,
    VersionMotor,
    Zona,
    ZonaDia,
)
from .orders.common import formato_numero, precio_unidad
from .traffic import perfil as perfiles

SEMILLA = 20261130
FIN_HISTORIAL = date(2026, 11, 27)
SEMANAS = 26
CARTERA_FECHAS = [date(2026, 12, 1), date(2026, 12, 2)]
HORA_DEMO = time(16, 0)  # la demo se hace a media tarde, antes de la hora de corte
ALGETE = (40.5970, -3.4970)  # almacén (zona ALG de la v2)

# Tabla 14.1 (literal): código de zona, nombre, centro, radio, clientes, ruta (14.2), urbana, ZBE
MUNICIPIOS = [
    ("ALT", "Algete", 40.5966, -3.4990, 1.2, 6, "NORTE", False, False),
    ("COB", "Cobeña", 40.5660, -3.5010, 0.8, 3, "NORTE", False, False),
    ("PAR", "Paracuellos de Jarama", 40.5050, -3.5300, 1.5, 5, "NORTE", False, False),
    ("SSR", "San Sebastián de los Reyes", 40.5530, -3.6260, 2.0, 10, "NORTE", False, False),
    ("ALC", "Alcobendas", 40.5390, -3.6400, 2.0, 8, "NORTE", False, False),
    ("MOR", "La Moraleja", 40.5145, -3.6520, 0.8, 4, "NORTE", False, False),
    ("TRC", "Tres Cantos", 40.6020, -3.7080, 1.5, 6, "NORTE", False, False),
    ("BAR", "Madrid · Barajas", 40.4720, -3.5800, 0.8, 6, "NORTE", True, False),
    ("HOR", "Madrid · Hortaleza", 40.4750, -3.6400, 1.5, 6, "NORTE", True, False),
    ("CHM", "Madrid · Chamartín", 40.4600, -3.6770, 1.2, 8, "MADRID", True, False),
    ("CHA", "Madrid · Chamberí", 40.4340, -3.7036, 0.9, 8, "MADRID", True, False),
    ("SAL", "Madrid · Salamanca", 40.4300, -3.6780, 0.9, 8, "MADRID", True, False),
    ("CEN", "Madrid · Centro (ZBE)", 40.4168, -3.7038, 0.6, 4, "MADRID", True, True),
    ("TOR", "Torrejón de Ardoz", 40.4550, -3.4790, 1.5, 4, "MADRID", False, False),
    ("ALH", "Alcalá de Henares", 40.4820, -3.3640, 1.5, 4, "MADRID", False, False),
]
RUTAS = [
    ("NORTE", "Ruta Norte", "FA", "conductor1"),
    ("MADRID", "Ruta Madrid", "FB", "conductor2"),
]
TIPOS = [("bar", 0.35), ("restaurante", 0.40), ("hotel", 0.08), ("cafeteria", 0.10), ("vinoteca", 0.07)]
TIPO_NOMBRE = {"bar": "Bar", "restaurante": "Restaurante", "hotel": "Hotel", "cafeteria": "Cafetería", "vinoteca": "Vinoteca"}
# Ventanas por tipo «como en la v2» (clientes.csv)
VENTANAS = {"bar": ("08:00", "11:00"), "restaurante": ("09:00", "12:00"), "hotel": ("07:30", "13:00"), "cafeteria": ("07:00", "10:30"), "vinoteca": ("10:00", "14:00")}
# Forma de pago y tarifa por tipo, como predominan en la v2
PAGO_TARIFA = {"bar": ("CONTADO", "T0"), "restaurante": ("GIRO-30", "T1"), "hotel": ("GIRO-60", "T2"), "cafeteria": ("CONTADO", "T0"), "vinoteca": ("TRANSF", "T1")}
PROB_PEDIDO = 0.85
CAJAS_VALORES = [1, 2, 3, 4, 5, 6, 7, 8]
CAJAS_PROBS = [0.15, 0.30, 0.25, 0.15, 0.08, 0.07 / 3, 0.07 / 3, 0.07 / 3]
CAJAS_ESPERADAS = sum(v * p for v, p in zip(CAJAS_VALORES, CAJAS_PROBS, strict=True))  # 2,99
RANGO_DIA = (30, 35)
RANGO_CALENDARIO = (28, 37)
PROB_URGENTE = 0.05
SIGMA_RUIDO = 0.15

# Parámetros nuevos de 8.1 (literal) + `segundos_optimizacion` de 8.2
PARAMETROS_V3 = [
    ("llegada_conductor_algete", "07:00", "HH:MM", "Hora a la que el conductor llega a la nave"),
    ("minutos_preparacion_carga", "40", "min", "Tiempo para organizar y cargar en Algete"),
    ("capacidad_furgoneta_cajas", "60", "cajas", "Capacidad de una vuelta (supuesto; sustituir por la ficha técnica)"),
    ("cajas_objetivo_dia_min", "30", "cajas", "Volumen diario habitual (dato del conductor)"),
    ("cajas_objetivo_dia_max", "35", "cajas", "Volumen diario habitual (dato del conductor)"),
    ("fin_ruta", "almacen", "almacen|ultima_parada|punto", "Dónde termina la jornada"),
    ("fin_ruta_lat", "", "grados", "Solo si fin_ruta = punto (dato personal: se guarda solo en local)"),
    ("fin_ruta_lon", "", "grados", "Solo si fin_ruta = punto"),
    ("fin_jornada_max", "15:30", "HH:MM", "Hora límite de fin de reparto"),
    ("penalizacion_vuelta_extra_eur", "80.00", "EUR", "Coste ficticio de volver a Algete a recargar"),
    ("aparcar_A0", "7", "min", "Buscar sitio y descargar en interior M-30 (supuesto)"),
    ("aparcar_A1", "5", "min", "Entre M-30 y M-40 (supuesto)"),
    ("aparcar_A2", "3", "min", "Entre M-40 y M-50 (supuesto)"),
    ("aparcar_A3", "2", "min", "Resto de la Comunidad (supuesto)"),
    ("segundos_optimizacion", "20", "s", "Límite de cálculo del plan diario (el entrenador puede cambiarlo)"),
]


def asegurar_parametros_v3(session: Session) -> int:
    n = 0
    for clave, valor, unidad, desc in PARAMETROS_V3:
        if session.get(Parametro, clave) is None:
            session.add(Parametro(clave=clave, valor=valor, unidad=unidad, descripcion=desc))
            n += 1
    session.flush()
    return n


def dias_historial(semanas: int = SEMANAS, fin: date = FIN_HISTORIAL) -> list[date]:
    inicio = fin - timedelta(days=semanas * 7 - 3)
    return utils.laborables_entre(inicio, fin)


def sesgo_oculto(anillo_destino: int, franja_salida: int) -> float:
    """Sesgo oculto de 11.5 que el entrenador debe descubrir."""
    if anillo_destino == 0 and 32 <= franja_salida < 38:
        return 1.25
    if anillo_destino == 3:
        return 0.90
    return 1.0


def minutos_aparcar(params: dict[str, str], anillo: int) -> float:
    return float(params.get(f"aparcar_A{anillo}", [7, 5, 3, 2][anillo]))


# ---------------------------------------------------------------------------
# Grafo de trabajo
# ---------------------------------------------------------------------------


def grafo_de_trabajo(avisar: bool = True):
    """Grafo de OpenStreetMap si está construido; si no, la rejilla sintética (con aviso)."""
    from .geo import sintetico

    d = config.settings.grafo_dir
    if grafo_mod.existe(d):
        return grafo_mod.cargar(d)
    d_sint = config.settings.osm_dir / "grafo_sintetico"
    if not grafo_mod.existe(d_sint):
        if avisar:
            print("No hay mapa real: se usa la rejilla sintética. Para calles reales: python tasks.py datos-mapa", flush=True)
        sintetico.construir(d_sint)
    return grafo_mod.cargar(d_sint)


# ---------------------------------------------------------------------------
# Maestros, clientes y calendario
# ---------------------------------------------------------------------------


def _punto_en_disco(rng: np.random.Generator, lat: float, lon: float, radio_km: float) -> tuple[float, float]:
    r = radio_km * math.sqrt(rng.random())
    ang = rng.random() * 2 * math.pi
    dlat = r * math.cos(ang) / 110.54
    dlon = r * math.sin(ang) / (111.32 * math.cos(math.radians(lat)))
    return lat + dlat, lon + dlon


def _nombre_calle(g, nodo: int) -> str:
    mask = (g.origen == nodo) | (g.destino == nodo)
    candidatas = np.nonzero(mask)[0]
    nombres = [g.nombre_arista(int(e)) for e in candidatas if g.grupo[int(e)] != 0]
    nombres = [n for n in nombres if n] or [g.nombre_arista(int(e)) for e in candidatas if g.nombre_arista(int(e))]
    return sorted(nombres, key=lambda x: (len(x), x))[0] if nombres else ""


def crear_maestros(session: Session) -> None:
    seed.load_masters(session, solo={"tarifa", "forma_pago", "bodega", "articulo", "vehiculo", "parametro"})
    asegurar_parametros_v3(session)
    from . import parametros_v4

    parametros_v4.asegurar(session)
    capacidad = int(float(utils.param(session, "capacidad_furgoneta_cajas", "60")))
    for v in session.scalars(select(Vehiculo)):
        v.capacidad_cajas = capacidad
    session.merge(Zona(codigo="ALG", nombre="Almacén Algete", lat=ALGETE[0], lon=ALGETE[1], urbana=False, zbe_centro=False))
    for codigo, nombre, lat, lon, _r, _n, _ruta, urbana, zbe in MUNICIPIOS:
        session.merge(Zona(codigo=codigo, nombre=nombre, lat=lat, lon=lon, urbana=urbana, zbe_centro=zbe))
    for codigo, nombre, veh, cond in RUTAS:
        session.merge(RutaPlantilla(codigo=codigo, nombre=nombre, vehiculo_codigo=veh, conductor_usuario=cond, activa=True))
    session.flush()


def crear_clientes(session: Session, g, rng: np.random.Generator) -> dict[str, str]:
    """Crea los 90 clientes y su `nodo_cliente`. Devuelve {cliente: ruta}."""
    # Proporciones de 14.1 con el método del mayor resto (bar 32, restaurante 36, hotel 7, cafetería 9, vinoteca 6)
    cuotas = {t: p * 90 for t, p in TIPOS}
    n_tipo = {t: int(math.floor(q)) for t, q in cuotas.items()}
    for t in sorted(cuotas, key=lambda t: cuotas[t] - n_tipo[t], reverse=True)[: 90 - sum(n_tipo.values())]:
        n_tipo[t] += 1
    tipos: list[str] = [t for t, _ in TIPOS for _ in range(n_tipo[t])]
    rng.shuffle(tipos)
    ruta_de: dict[str, str] = {}
    usados: set[str] = set()
    n = 0
    for codigo_zona, nombre_zona, lat, lon, radio, num, ruta, _urb, zbe in MUNICIPIOS:
        for _ in range(num):
            n += 1
            codigo = f"C{n:03d}"
            plat, plon = _punto_en_disco(rng, lat, lon, radio)
            aj = snap.ajustar(g, plat, plon)
            tipo = tipos[n - 1]
            calle = _nombre_calle(g, aj.nodo) or nombre_zona.replace("Madrid · ", "")
            nombre = f"{TIPO_NOMBRE[tipo]} {calle} Demo"
            k = 2
            while nombre in usados:
                nombre = f"{TIPO_NOMBRE[tipo]} {calle} {k} Demo"
                k += 1
            usados.add(nombre)
            pago, tarifa = PAGO_TARIFA[tipo]
            acceso = "peatonal" if zbe else ("escaleras" if rng.random() < 0.2 else "normal")
            alta = date(2012, 1, 1) + timedelta(days=int(rng.integers(0, 365 * 13)))
            session.add(
                Cliente(
                    codigo=codigo,
                    nombre=nombre,
                    tipo=tipo,
                    zona_codigo=codigo_zona,
                    lat=round(plat, 6),
                    lon=round(plon, 6),
                    ventana_inicio=VENTANAS[tipo][0],
                    ventana_fin=VENTANAS[tipo][1],
                    cajas_media=3,
                    prob_pedido=PROB_PEDIDO,
                    acceso=acceso,
                    forma_pago=pago,
                    tarifa=tarifa,
                    telefono_whatsapp=f"+34{600000000 + n}",
                    email=f"c{n:03d}@demo.invalid",
                    alta=min(alta, date(2025, 12, 31)),
                    activo=True,
                    acepta_avisos=True,
                )
            )
            session.add(
                NodoCliente(
                    cliente_codigo=codigo,
                    nodo_osm=int(g.osm_id[aj.nodo]),
                    lat_snap=aj.lat,
                    lon_snap=aj.lon,
                    distancia_snap_m=round(aj.distancia_m, 1),
                )
            )
            ruta_de[codigo] = ruta
    session.flush()
    return ruta_de


def _esperadas_visita() -> float:
    return PROB_PEDIDO * CAJAS_ESPERADAS


def crear_calendario(session: Session, ruta_de: dict[str, str], rng: np.random.Generator) -> dict[str, list[int]]:
    """Calendario inicial (14.2): días por cliente agrupando por municipio, 28–37 cajas esperadas por día y ruta."""
    clientes = {c.codigo: c for c in session.scalars(select(Cliente))}
    orden_mun = {m[0]: i for i, m in enumerate(MUNICIPIOS)}
    por_ruta: dict[str, list[str]] = defaultdict(list)
    for c, r in ruta_de.items():
        por_ruta[r].append(c)
    total_dos = int(round(0.40 * len(ruta_de)))
    visitas_obj = (len(ruta_de) + total_dos) / len(por_ruta)
    # Reparto de los clientes de 2 visitas para equilibrar el volumen entre rutas
    n_norte = len(por_ruta["NORTE"])
    dos_norte = int(max(0, min(n_norte, total_dos, round(visitas_obj - n_norte))))
    dos_por_ruta = {"NORTE": dos_norte, "MADRID": total_dos - dos_norte}
    e = _esperadas_visita()
    dias_de: dict[str, list[int]] = {}
    for ruta, codigos in por_ruta.items():
        codigos = sorted(codigos, key=lambda c: (orden_mun[clientes[c].zona_codigo], math.atan2(clientes[c].lat - ALGETE[0], clientes[c].lon - ALGETE[1])))
        dos = set(rng.choice(codigos, size=dos_por_ruta[ruta], replace=False).tolist()) if dos_por_ruta[ruta] else set()
        total = e * (len(codigos) + len(dos))
        objetivo = total / 5
        carga = [0.0] * 5
        acumulado = 0.0
        asignado: dict[str, list[int]] = {}
        for c in codigos:
            dia = min(4, int(acumulado // objetivo))
            asignado[c] = [dia]
            acumulado += e
            carga[dia] += e
        for c in codigos:
            if c in dos:
                d1 = asignado[c][0]
                opciones = [(d1 + 2) % 5, (d1 + 3) % 5]
                d2 = min(opciones, key=lambda d: carga[d])
                asignado[c].append(d2)
                carga[d2] += e
        # Reparación: llevar cada día al rango 28–37 moviendo visitas sueltas
        for _ in range(500):
            alto = max(range(5), key=lambda d: carga[d])
            bajo = min(range(5), key=lambda d: carga[d])
            if carga[alto] <= RANGO_CALENDARIO[1] and carga[bajo] >= RANGO_CALENDARIO[0] and carga[alto] - carga[bajo] <= 2 * e:
                break
            candidatos = [c for c in codigos if alto in asignado[c] and bajo not in asignado[c]]
            if not candidatos:
                break
            zonas_bajo = {clientes[c].zona_codigo for c in codigos if bajo in asignado[c]}
            candidatos.sort(key=lambda c: (clientes[c].zona_codigo not in zonas_bajo, len(asignado[c]), c))
            c = candidatos[0]
            asignado[c] = [bajo if d == alto else d for d in asignado[c]]
            carga[alto] -= e
            carga[bajo] += e
        for c, dias in asignado.items():
            dias_de[c] = sorted(dias)
            for d in dias:
                session.add(ClienteDia(cliente_codigo=c, dia_semana=d, ruta_codigo=ruta, origen="manual", version_calendario=1))
    # zona_dia se conserva como valor inicial: unión de los días de sus clientes
    zona_dias: dict[str, set[int]] = defaultdict(set)
    for c, dias in dias_de.items():
        zona_dias[clientes[c].zona_codigo].update(dias)
    for z, dias in zona_dias.items():
        for d in dias:
            session.merge(ZonaDia(zona_codigo=z, dia_semana=d))
    session.flush()
    return dias_de


def cajas_esperadas_calendario(session: Session) -> dict[tuple[str, int], float]:
    e = _esperadas_visita()
    out: dict[tuple[str, int], float] = defaultdict(float)
    for cd in session.scalars(select(ClienteDia)):
        out[(cd.ruta_codigo, cd.dia_semana)] += e
    return dict(out)


# ---------------------------------------------------------------------------
# Pedidos (14.3)
# ---------------------------------------------------------------------------


@dataclass
class _Ped:
    dia: date
    cliente: str
    ruta: str
    cajas: int
    urgente: bool = False
    lineas: list[tuple[str, int]] = field(default_factory=list)
    pedido_id: int | None = None


def _cajas(rng: np.random.Generator) -> int:
    return int(rng.choice(CAJAS_VALORES, p=CAJAS_PROBS))


def pedidos_del_dia(dia: date, ruta: str, calendario: dict[str, list[int]], ruta_de: dict[str, str], rng: np.random.Generator) -> list[_Ped]:
    wd = dia.weekday()
    programados = sorted(c for c, ds in calendario.items() if ruta_de[c] == ruta and wd in ds)
    otros = sorted(c for c, ds in calendario.items() if ruta_de[c] == ruta and wd not in ds)
    peds = [_Ped(dia, c, ruta, _cajas(rng)) for c in programados if rng.random() < PROB_PEDIDO]
    n_urg = int(PROB_URGENTE * len(peds) + rng.random())  # redondeo estocástico del 5 %
    if n_urg and otros:
        for c in rng.choice(otros, size=min(n_urg, len(otros)), replace=False).tolist():
            peds.append(_Ped(dia, c, ruta, _cajas(rng), urgente=True))
    if not peds:
        return peds
    total = sum(p.cajas for p in peds)
    for _ in range(200):
        if total < RANGO_DIA[0]:
            p = peds[int(rng.integers(len(peds)))]
            p.cajas += 1
            total += 1
        elif total > RANGO_DIA[1]:
            cand = [p for p in peds if p.cajas > 1]
            if not cand:
                break
            p = cand[int(rng.integers(len(cand)))]
            p.cajas -= 1
            total -= 1
        else:
            break
    return peds


# ---------------------------------------------------------------------------
# Historia: planes con el perfil por defecto, tramos «reales» y orden habitual
# ---------------------------------------------------------------------------


def _vecino_mas_cercano(dist: np.ndarray) -> list[int]:
    n = dist.shape[0]
    seq, actual, pend = [], 0, set(range(1, n))
    while pend:
        j = min(pend, key=lambda x: (dist[actual, x], x))
        seq.append(j)
        pend.remove(j)
        actual = j
    return seq


def _coste_secuencia(seq: list[int], seg: np.ndarray) -> float:
    camino = [0, *seq, 0]
    return float(sum(seg[a, b] for a, b in zip(camino[:-1], camino[1:], strict=True)))


def dos_opt(seq: list[int], seg: np.ndarray, max_iter: int = 50) -> list[int]:
    mejor = list(seq)
    coste = _coste_secuencia(mejor, seg)
    for _ in range(max_iter):
        mejorado = False
        for i in range(len(mejor) - 1):
            for j in range(i + 1, len(mejor)):
                cand = mejor[:i] + mejor[i : j + 1][::-1] + mejor[j + 1 :]
                c = _coste_secuencia(cand, seg)
                if c < coste - 1e-6:
                    mejor, coste, mejorado = cand, c, True
        if not mejorado:
            break
    return mejor


def simular(seq: list[int], seg: np.ndarray, salida_min: float, ventanas: list[tuple[float, float]], servicio: list[float]):
    """Llegada, inicio de servicio y salida previstos (min) de cada punto de la secuencia; vuelta a Algete."""
    t = salida_min
    prev = 0
    llegadas, salidas = {0: salida_min}, {0: salida_min}
    for i in seq:
        t += seg[prev, i] / 60
        llegadas[i] = t
        t = max(t, ventanas[i][0]) + servicio[i]
        salidas[i] = t
        prev = i
    fin = t + seg[prev, 0] / 60
    return llegadas, salidas, fin


def orden_habitual_simulado(puntos: list[tuple[float, float]], rng: np.random.Generator) -> list[int]:
    """Vecino más cercano (línea recta) desde Algete con un 20 % de intercambios aleatorios."""
    from .logistics.geo import haversine_km

    n = len(puntos)
    dist = np.array([[haversine_km(*puntos[i], *puntos[j]) for j in range(n)] for i in range(n)])
    seq = _vecino_mas_cercano(dist)
    for _ in range(int(round(0.2 * len(seq)))):
        if len(seq) < 2:
            break
        a, b = rng.choice(len(seq), size=2, replace=False)
        seq[a], seq[b] = seq[b], seq[a]
    return seq


def _generar_historia(session: Session, g, ruta_de, calendario, dias: list[date], rng, articulos_por_bodega, precios, progreso: bool) -> dict:
    clientes = {c.codigo: c for c in session.scalars(select(Cliente))}
    nodos_cli = {nc.cliente_codigo: nc for nc in session.scalars(select(NodoCliente))}
    idx_nodo = {c: int(np.nonzero(g.osm_id == nc.nodo_osm)[0][0]) for c, nc in nodos_cli.items()}
    zonas = {z.codigo: z for z in session.scalars(select(Zona))}
    params = utils.all_params(session)
    salida = utils.hhmm_to_min(params["llegada_conductor_algete"]) + float(params["minutos_preparacion_carga"])
    alg = snap.ajustar(g, *ALGETE).nodo
    perfil = perfiles.perfil_defecto()
    numero = 0
    n_tramos = 0
    t0 = _time.time()
    vehiculo = {r[0]: r[2] for r in RUTAS}
    for k, dia in enumerate(dias):
        router = td_matrix.router_con_trafico(g, perfil, dia)
        router.cache_dir = None
        for ruta, *_ in RUTAS:
            peds = pedidos_del_dia(dia, ruta, calendario, ruta_de, rng)
            for p in peds:
                p.lineas = history._generar_lineas(rng, clientes[p.cliente], dia, p.cajas, articulos_por_bodega)
            numero = _guardar_pedidos(session, peds, "ENTREGADO", numero, clientes, precios, rng)
            servibles = [p for p in peds if not zonas[clientes[p.cliente].zona_codigo].zbe_centro]
            if not servibles:
                continue
            n_tramos += _plan_historico(session, g, router, dia, ruta, vehiculo[ruta], servibles, clientes, idx_nodo, alg, salida, params, rng)
        if progreso and (k + 1) % 10 == 0:
            print(f"  historia: {k + 1}/{len(dias)} días ({_time.time() - t0:.0f} s)", flush=True)
    return {"pedidos": numero, "tramos": n_tramos}


def _plan_historico(session, g, router: Router, dia, ruta, veh, peds, clientes, idx_nodo, alg, salida, params, rng) -> int:
    cods = [p.cliente for p in peds]
    nodos = [alg] + [idx_nodo[c] for c in cods]
    anillos = [3] + [int(g.anillo_nodo[n]) for n in nodos[1:]]
    ventanas = [(0.0, 24 * 60.0)] + [(utils.hhmm_to_min(clientes[c].ventana_inicio), utils.hhmm_to_min(clientes[c].ventana_fin)) for c in cods]
    aparcar = [0.0] + [minutos_aparcar(params, a) for a in anillos[1:]]
    descarga = [0.0] + [service_time.formula(p.cajas, clientes[p.cliente].acceso, clientes[p.cliente].tipo) for p in peds]
    servicio = [a + d for a, d in zip(aparcar, descarga, strict=True)]

    def resolver(m, seg):
        seq = dos_opt(_vecino_mas_cercano(seg), seg, max_iter=20)
        lleg, sal, _ = simular(seq, seg, salida, ventanas, servicio)
        return td_matrix.SolucionTD(lleg, sal, seq)

    res = td_matrix.resolver_td(router, nodos, salida, dia, resolver, max_pasadas=2)
    seq = res.solucion.datos
    seg, met = res.segundos, res.matriz.metros
    lleg_p, sal_p, fin_p = simular(seq, seg, salida, ventanas, servicio)
    plan = PlanV3(fecha=dia, ruta_codigo=ruta, version_motor="historico-perfil-defecto", salida=utils.min_to_hhmm(salida), fin_tipo="almacen", estado="cerrado")
    session.add(plan)
    session.flush()
    # Tiempos «reales»: ruido log-normal y sesgo oculto
    t_real = salida
    prev = 0
    n = 0
    km_total = 0.0
    camino = [*seq, 0]
    for orden, i in enumerate(camino, start=1):
        franja = perfiles.franja_de_minuto(t_real)
        previsto = seg[prev, i] / 60
        real = previsto * float(np.exp(rng.normal(0, SIGMA_RUIDO))) * sesgo_oculto(anillos[i], franja)
        sal_dt = datetime.combine(dia, time()) + timedelta(minutes=t_real)
        t_real += real
        lleg_dt = datetime.combine(dia, time()) + timedelta(minutes=t_real)
        km_total += met[prev, i] / 1000
        session.add(TramoReal(
            fecha=dia, ruta_codigo=ruta, desde="ALG" if prev == 0 else cods[prev - 1], hasta="ALG" if i == 0 else cods[i - 1],
            salida_real=sal_dt, llegada_real=lleg_dt, minutos_previstos=round(previsto, 2), minutos_reales=round(real, 2),
            km_previstos=round(met[prev, i] / 1000, 3), franja=franja,
        ))
        n += 1
        if i == 0:
            break
        p = peds[i - 1]
        c = clientes[p.cliente]
        espera = max(0.0, ventanas[i][0] - t_real)
        aparcar_real = aparcar[i] * float(np.exp(rng.normal(0, SIGMA_RUIDO)))
        descarga_real = descarga[i] * float(np.exp(rng.normal(0, SIGMA_RUIDO)))
        inicio = t_real + espera
        t_real = inicio + aparcar_real + descarga_real
        session.add(ParadaV3(
            plan_id=plan.id, orden=orden, pedido_id=p.pedido_id, cliente_codigo=p.cliente, cajas=p.cajas,
            llegada_prevista=utils.min_to_hhmm(lleg_p[i]), salida_prevista=utils.min_to_hhmm(sal_p[i]),
            ventana_ok=ventanas[i][0] <= max(lleg_p[i], ventanas[i][0]) <= ventanas[i][1],
            minutos_aparcar=round(aparcar[i], 1), minutos_servicio=round(descarga[i], 1),
            llegada_real=lleg_dt, salida_real=datetime.combine(dia, time()) + timedelta(minutes=t_real), estado="entregada",
        ))
        session.add(EntregaHistorica(
            fecha=dia, cliente_codigo=p.cliente, vehiculo_codigo=veh, cajas=p.cajas, llegada=utils.min_to_hhmm(inicio),
            minutos_servicio=round(descarga_real, 2), km_tramo=round(met[prev, i] / 1000, 2), incidencia=None,
        ))
        prev = i
    plan.kpis_json = {
        "km": round(km_total, 1), "paradas": len(seq), "cajas": sum(p.cajas for p in peds),
        "fin_previsto": utils.min_to_hhmm(fin_p), "fin_real": utils.min_to_hhmm(t_real), "pasadas": res.n_pasadas,
    }
    puntos = [ALGETE] + [(clientes[c].lat, clientes[c].lon) for c in cods]
    hab = orden_habitual_simulado(puntos, rng)
    session.add(OrdenHabitual(fecha=dia, ruta_codigo=ruta, secuencia_json=[cods[i - 1] for i in hab], registrado_por="simulado"))
    return n


def _guardar_pedidos(session: Session, peds: list[_Ped], estado: str, numero: int, clientes, precios, rng, hasta: datetime | None = None) -> int:
    """Guarda los pedidos; con `hasta`, solo los ya recibidos a esa hora (el resto aún no ha llegado)."""
    for p in peds:
        dia_previo = p.dia - timedelta(days=1 if p.dia.weekday() else 3)
        minuto = int(rng.integers(8 * 60, 18 * 60)) if not p.urgente else int(rng.integers(7 * 60, 9 * 60))
        creado = datetime.combine(p.dia if p.urgente else dia_previo, time(minuto // 60, minuto % 60))
        if hasta is not None and creado > hasta:
            continue
        numero += 1
        c = clientes[p.cliente]
        canal = history.CANALES[int(rng.choice(3, p=history.CANALES_P))]
        ped = Pedido(
            numero=formato_numero(creado.year, numero), cliente_codigo=p.cliente, canal=canal, creado_en=creado,
            fecha_entrega=p.dia, estado=estado, urgente=p.urgente, confirmado_por="sistema", confirmado_en=creado,
            observaciones="Pedido urgente fuera de su día" if p.urgente else "",
        )
        total_cajas, importe = 0, Decimal("0")
        for art, bultos in p.lineas:
            a, desc = precios[(art, c.tarifa)]
            pu = precio_unidad(a, desc)
            uds = bultos * a.uds_por_bulto
            imp = utils.money(pu * uds)
            ped.lineas.append(LineaPedido(articulo_codigo=art, bultos=bultos, unidades=uds, precio_unidad=pu, importe=imp))
            total_cajas += bultos
            importe += imp
        ped.total_cajas = total_cajas
        ped.importe_base = utils.money(importe)
        session.add(ped)
        session.flush()
        p.pedido_id = ped.id
    return numero


# ---------------------------------------------------------------------------
# Orquestación
# ---------------------------------------------------------------------------


def generar(session: Session, g=None, semanas: int = SEMANAS, semilla: int = SEMILLA, progreso: bool = False) -> dict:
    g = g or grafo_de_trabajo()
    rng = np.random.default_rng(semilla)
    crear_maestros(session)
    ruta_de = crear_clientes(session, g, rng)
    calendario = crear_calendario(session, ruta_de, rng)
    seed.load_masters(session, solo={"usuario"})
    clientes = {c.codigo: c for c in session.scalars(select(Cliente))}
    for u in session.scalars(select(Usuario).where(Usuario.cliente_codigo.is_not(None))):
        if u.cliente_codigo in clientes:
            u.nombre = clientes[u.cliente_codigo].nombre
    articulos = session.scalars(select(Articulo).where(Articulo.activo.is_(True)).order_by(Articulo.codigo)).all()
    articulos_por_bodega: dict[str, list[str]] = defaultdict(list)
    for a in articulos:
        articulos_por_bodega[a.bodega_codigo].append(a.codigo)
    descuentos = {t.codigo: t.descuento_pct for t in session.scalars(select(Tarifa))}
    precios = {(a.codigo, t): (a, d) for a in articulos for t, d in descuentos.items()}
    dias = dias_historial(semanas)
    hist = _generar_historia(session, g, ruta_de, calendario, dias, rng, articulos_por_bodega, precios, progreso)
    # Cartera abierta: pedidos para el 01/12 y el 02/12 ya recibidos a la hora de la demo (16:00 de «hoy»).
    # Los que se reciben más tarde aún no están: son los de la lista «Llamar antes de las 18:00».
    numero = hist["pedidos"]
    ahora_demo = datetime.combine(config.today(), HORA_DEMO)
    for f in CARTERA_FECHAS:
        for ruta, *_ in RUTAS:
            peds = pedidos_del_dia(f, ruta, calendario, ruta_de, rng)
            for p in peds:
                p.lineas = history._generar_lineas(rng, clientes[p.cliente], f, p.cajas, articulos_por_bodega)
            numero = _guardar_pedidos(session, peds, "CONFIRMADO", numero, clientes, precios, rng, hasta=ahora_demo)
    cartera = numero - hist["pedidos"]
    # Versión de motor inicial (campeona): perfil activo, calendario v1, modelo de servicio de la v2
    perfil = perfiles.perfil_activo()
    session.add(VersionMotor(
        nombre=f"motor-{config.today():%Y%m%d}-0000", creada_en=datetime.combine(config.today(), time(0, 0)),
        componentes_json={"perfil_trafico": perfil.version, "calendario": 1, "servicio": "formula-v2", "correccion_tramos": None, "segundos_optimizacion": 20},
        metricas_json={}, estado="campeon", promovida_por="sistema", promovida_en=datetime.combine(config.today(), time(0, 0)),
    ))
    session.flush()
    marcados = session.scalars(select(NodoCliente).where(NodoCliente.distancia_snap_m > snap.MAX_SNAP_M)).all()
    return {
        "clientes": len(clientes),
        "marcados_revision": len(marcados),
        "pedidos_historia": hist["pedidos"],
        "tramos": hist["tramos"],
        "cartera": cartera,
        "dias": len(dias),
        "grafo": g.version,
        "sintetico": g.sintetico,
    }


def preparar_base(reset: bool = True, motivo: str = "mundo-v3") -> Path | None:
    """Prepara la base v3. Con `reset`, la base vieja se aparta antes a `data/copias/` (v4 2.3): nunca se borra."""
    from . import copias

    copia = None
    if reset:
        db.configure(config.settings.db_url)
        db.get_engine().dispose()
        copia, renombrada = copias.retirar_base(motivo, copias.ruta_de_url(config.settings.db_url))
        db.configure(config.settings.db_url)
        if copia is not None:
            print(f"Copia de la base anterior: {copia}", flush=True)
        if copia is not None and not renombrada:
            db.drop_all()
    else:
        db.configure(config.settings.db_url)
    db.create_all()
    return copia


def main_cli(reset: bool = True, semanas: int = SEMANAS, motivo: str = "mundo-v3") -> dict:
    t0 = _time.time()
    print(f"Base del mundo v3: {config.settings.db_url}", flush=True)
    preparar_base(reset, motivo)
    g = grafo_de_trabajo()
    with db.session_scope() as s:
        res = generar(s, g, semanas=semanas, progreso=True)
    print(f"Mundo v3 listo en {_time.time() - t0:.0f} s: {res}", flush=True)
    return res


def demo_v3() -> dict:
    """seed + mundo sintético v3 + plan de mañana (organizador) + audios de las llamadas de demostración."""
    from .calls import demo as llamadas_demo
    from .routing_v3 import organizer

    res = main_cli(reset=True, motivo="demo-v3")
    with db.session_scope() as s:
        r = organizer.organizar(s, organizer.dia_objetivo(), "sistema")
    print(f"Plan de mañana ({r.fecha:%d/%m/%Y}): {r.planes} · llamar a {len(r.llamar)} clientes", flush=True)
    manifiesto = llamadas_demo.generar_audios()
    con_audio = sum(1 for v in manifiesto.values() if not v.get("audio_no_disponible"))
    print(f"Llamadas de demostración: {con_audio} audios en {llamadas_demo.dir_demo()} (súbelos en /llamadas/subir)", flush=True)
    res["plan_manana"] = r.planes
    res["llamar"] = len(r.llamar)
    return res


__all__ = ["generar", "main_cli", "demo_v3", "MUNICIPIOS", "RUTAS", "Decimal", "ParadaV3", "PlanV3"]
