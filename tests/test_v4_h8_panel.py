"""H8 · Panel de gestión (v4, sección 10)."""

from __future__ import annotations

import json
from datetime import date, timedelta

from sqlalchemy import func, select

from tresbarricas import config
from tresbarricas.models import (
    CargaParada,
    EnlaceConductor,
    ParadaV3,
    Pedido,
    PlanV3,
    RegistroActividad,
    TareaComercial,
    Vehiculo,
)
from tresbarricas.routing_v3 import planes, planificador
from tresbarricas.web.routes_v4_almacen import carga_de_plan

DIA = date(2026, 12, 1)


def _plan(mundo, ruta="NORTE"):
    p = planes.calcular(mundo, DIA, ruta, "almacen", segundos=1.0)
    mundo.commit()
    return p


# --- 10.2 Pedidos -------------------------------------------------------------------------------


def test_tablero_y_transiciones(login, session):
    a = login("admin")
    r = a.get("/pedidos?vista=tablero")
    assert r.status_code == 200 and "Por validar" in r.text and "Incidencia" in r.text
    ped = session.scalar(select(Pedido).where(Pedido.estado == "ENTREGADO").order_by(Pedido.id.desc()))
    ped.estado = "PENDIENTE_CONFIRMACION"  # preparación: un pedido por validar
    session.commit()
    # salto no permitido: vuelve y explica
    r = a.post(f"/api/pedidos/{ped.numero}/mover", json={"columna": "entregado"})
    assert r.status_code == 409 and "no está permitido" in r.json()["motivo"] and r.json()["columna"] == "pendiente_validacion"
    # permitido: validar → confirmar
    r = a.post(f"/api/pedidos/{ped.numero}/mover", json={"columna": "confirmado"})
    assert r.status_code == 200 and r.json()["ok"] and r.json()["columna"] == "confirmado"
    session.expire_all()
    assert session.get(Pedido, ped.id).estado == "CONFIRMADO"
    # gerencia solo mira
    r = login("gerencia").post(f"/api/pedidos/{ped.numero}/mover", json={"columna": "preparado"})
    assert r.status_code == 403


def test_tabla_filtros_csv_y_cajon(login, session):
    g = login("gerencia")
    r = g.get("/pedidos?estado=entregado&orden=-cajas")
    assert r.status_code == 200 and "Exportar CSV" in r.text and 'data-label="Cliente"' in r.text
    csv = g.get("/pedidos.csv?estado=entregado")
    assert csv.status_code == 200 and csv.text.lstrip("﻿").startswith("numero;cliente")
    ped = session.scalar(select(Pedido).where(Pedido.estado == "ENTREGADO"))
    cj = g.get(f"/pedidos/{ped.numero}/cajon")
    assert cj.status_code == 200 and "Líneas" in cj.text and "Historial" in cj.text and "<html" not in cj.text


def test_nuevo_pedido_rapido(login, session):
    a = login("admin")
    r = a.get("/pedidos/nuevo?cliente=C004")
    assert r.status_code == 200 and "Repetir el último pedido" in r.text and "entrega sugerida" in r.text
    antes = session.scalar(select(func.count()).select_from(Pedido))
    r = a.post("/pedidos/nuevo", data={"cliente": "C004", "articulo": ["05011"], "bultos": ["3"]}, follow_redirects=False)
    assert r.status_code == 303 and "creado" in r.headers["location"]
    assert session.scalar(select(func.count()).select_from(Pedido)) == antes + 1
    assert login("almacen").get("/pedidos/nuevo").status_code == 403


# --- 10.3 Planificador --------------------------------------------------------------------------


def test_simulacion_del_planificador_no_escribe(mundo_login, mundo):
    p1, p2 = _plan(mundo, "NORTE"), _plan(mundo, "MADRID")
    orden = [x.cliente_codigo for x in sorted(p1.paradas, key=lambda x: x.orden)]
    otra = [x.cliente_codigo for x in sorted(p2.paradas, key=lambda x: x.orden)]
    c = mundo_login("almacen")
    antes = (mundo.scalar(select(func.count()).select_from(RegistroActividad)), json.dumps(p1.kpis_json, sort_keys=True, default=str))
    invertido = list(reversed(orden))
    r = c.post(f"/api/rutas/plan/{p1.id}/simular", json={"rutas": {"NORTE": invertido, "MADRID": otra}})
    assert r.status_code == 200
    d = r.json()["rutas"]
    assert [x["cliente"] for x in d["NORTE"]["orden"]] == invertido and d["NORTE"]["km"] > 0
    # pasar una parada a la otra ruta
    r = c.post(f"/api/rutas/plan/{p1.id}/simular", json={"rutas": {"NORTE": orden[1:], "MADRID": otra + orden[:1]}})
    assert r.status_code == 200 and r.json()["rutas"]["MADRID"]["paradas"] == len(otra) + 1
    mundo.expire_all()
    assert (mundo.scalar(select(func.count()).select_from(RegistroActividad)), json.dumps(mundo.get(PlanV3, p1.id).kpis_json, sort_keys=True, default=str)) == antes
    assert c.post(f"/api/rutas/plan/{p1.id}/simular", json={"rutas": {"NORTE": orden + orden[:1]}}).status_code == 422


def test_guardar_aprobar_crea_enlace_y_qr_y_desaprobar(mundo_login, mundo):
    p = _plan(mundo)
    orden = [x.cliente_codigo for x in sorted(p.paradas, key=lambda x: x.orden)]
    c = mundo_login("almacen")
    assert "Planificador de rutas" in c.get(f"/rutas/planificar?fecha={DIA.isoformat()}").text
    r = c.post("/rutas/planificar/guardar", data={"fecha": DIA.isoformat(), "asignacion": json.dumps({"NORTE": list(reversed(orden))})}, follow_redirects=True)
    assert "Orden guardado" in r.text
    mundo.expire_all()
    p = mundo.get(PlanV3, p.id)
    assert [x.cliente_codigo for x in sorted(p.paradas, key=lambda x: x.orden)] == list(reversed(orden)) and p.kpis_json.get("manual") is True
    r = c.post(f"/rutas/planificar/aprobar/{p.id}", follow_redirects=True)
    assert "aprobado" in r.text
    mundo.expire_all()
    assert mundo.scalar(select(EnlaceConductor).where(EnlaceConductor.plan_id == p.id)) is not None
    assert c.get(f"/rutas/qr/{p.id}/0.png").content.startswith(b"\x89PNG")
    r = c.post(f"/rutas/planificar/desaprobar/{p.id}", follow_redirects=True)
    assert "borrador" in r.text
    mundo.expire_all()
    assert mundo.get(PlanV3, p.id).estado == "borrador"
    assert mundo_login("gerencia").post(f"/rutas/planificar/aprobar/{p.id}").status_code == 403


# --- 10.4 Carga ---------------------------------------------------------------------------------


def test_orden_de_carga_inverso_y_salida(mundo_login, mundo):
    p = _plan(mundo)
    planes.aprobar(mundo, p, "almacen")
    mundo.commit()
    c = carga_de_plan(mundo, p)
    ordenes = [f["pv"].orden for f in c["filas"]]
    assert ordenes == sorted(ordenes, reverse=True) and c["filas"][0]["posicion"] == 1
    cl = mundo_login("almacen")
    r = cl.get(f"/almacen/carga?fecha={DIA.isoformat()}")
    assert r.status_code == 200 and "Fondo de la furgoneta" in r.text and "Lista de preparación" in r.text
    r = cl.post(f"/almacen/carga/{p.id}/salida", follow_redirects=True)
    assert "Faltan" in r.text
    for f in c["filas"]:
        cl.post(f"/almacen/carga/{p.id}/parada/{f['pv'].id}", data={"cargada": "1"})
    pv0 = c["filas"][0]["pv"]
    cl.post(f"/almacen/carga/{p.id}/parada/{pv0.id}", data={"cargada": "0"})
    mundo.expire_all()
    assert mundo.scalar(select(CargaParada).where(CargaParada.parada_id == pv0.id)).anulado_ts is not None  # no se borra
    cl.post(f"/almacen/carga/{p.id}/parada/{pv0.id}", data={"cargada": "1"})
    r = cl.post(f"/almacen/carga/{p.id}/salida", follow_redirects=True)
    assert "en ruta desde" in r.text
    mundo.expire_all()
    assert mundo.get(PlanV3, p.id).salida_real_ts is not None and mundo.get(PlanV3, p.id).estado == "en_curso"
    e = cl.get(f"/almacen/carga/{p.id}/etiquetas")
    assert e.status_code == 200 and e.text.count('class="etq"') == len(c["filas"])


# --- 10.5 Clientes 360, 10.6 Flota, 10.1 Inicio, 10.7 Indicadores ------------------------------


def test_ficha_360(login):
    g = login("gerencia")
    r = g.get("/clientes-360/C004")
    for t in ("Nuevo pedido para este cliente", "días de ciclo habitual", "días desde el último pedido", "Cajas por mes", "Dónde está", "Llamadas y mensajes"):
        assert t in r.text, t
    assert "Nuevo pedido para este cliente" not in login("comercial").get("/clientes-360/C004").text
    r = g.get("/clientes-360?sin_pedir=1&riesgo=1")
    assert r.status_code == 200 and "mapa-clientes" in r.text
    r = login("comercial").post("/clientes/tareas/nueva", data={"cliente": "C004"}, follow_redirects=True)
    assert "Tarea de llamada creada" in r.text


def test_flota_sin_metricas_por_conductor(login, session):
    g = login("gerencia")
    r = g.get("/ajustes/flota")
    assert r.status_code == 200 and "supuesto" in r.text and "Etiqueta DGT" in r.text
    for prohibido in ("km recorridos", "puntuación", "ranking", "retraso medio", "velocidad media"):
        assert prohibido not in r.text.lower()
    pronto = (config.today() + timedelta(days=10)).isoformat()
    g.post("/ajustes/flota/FA", data={"matricula": "1234abc", "capacidad_cajas": "60", "etiqueta_dgt": "ECO", "itv_hasta": pronto, "seguro_hasta": ""})
    session.expire_all()
    v = session.get(Vehiculo, "FA")
    assert v.matricula == "1234ABC" and v.itv_hasta.isoformat() == pronto
    assert "ITV de" in g.get("/inicio").text  # aviso a 30 días en la campana
    assert login("comercial").get("/ajustes/flota").status_code == 403


def test_centro_de_mando_por_rol(login):
    g = login("gerencia").get("/inicio").text
    for t in ("Reparto de hoy", "Mañana", "Pedidos", "Clientes", "Motor de rutas", "Semana", "Avisos"):
        assert t in g, t
    c = login("comercial").get("/inicio").text
    assert "Clientes" in c and "Reparto de hoy" not in c and "Motor de rutas</h2>" not in c
    a = login("admin").get("/inicio").text
    assert "Llamadas y bandeja" in a and "Nuevo pedido" in a and "Semana" not in a


def test_indicadores_en_pestanas_y_periodo(login):
    g = login("gerencia")
    r = g.get("/indicadores?periodo=90")
    assert r.status_code == 200
    for t in ("Reparto", "Pedidos", "Clientes", "Documentos", "frente al periodo anterior" if "frente al periodo anterior" in r.text else "Periodo anterior", "Fuente:", "simulado"):
        assert t in r.text, t
    assert "90 días" in r.text and r.text.count('class="bloque"') >= 24
