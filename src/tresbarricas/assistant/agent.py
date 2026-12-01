"""Asistente «Pregunta a tus datos» (16): solo lectura, sin SQL libre, máximo 4 herramientas por pregunta,
termina con «Datos usados», registra cada consulta y no valora a personas."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy.orm import Session

from .. import audit, config, utils
from ..models import ConsultaAsistente
from . import prompts, tools

MAX_HERRAMIENTAS = 4

_ACCION = re.compile(
    r"\b(aprueba|aprobar|apruebalo|confirma|confirmar|compra|comprar|envia|enviar|manda|mandar|escribe|escribir|asigna|asignar|"
    r"borra|borrar|elimina|eliminar|cambia|cambiar|modifica|modificar|marca|marcar|rechaza|rechazar|crea|crear)\b"
)
_PERSONAS = re.compile(r"\b(rendimiento|productividad|evalua|evaluar|valora|valorar|peor|mejor)\b.*\b(conductor|conductores|empleado|empleados|persona|personas|trabajador)")
_PANTALLA_ACCION = [
    ("plan", "/rutas/manana", "el jefe de almacén aprueba el plan en Rutas → Organizar el día"),
    ("ruta", "/rutas/manana", "el jefe de almacén aprueba el plan en Rutas → Organizar el día"),
    ("pedido", "/pedidos/bandeja", "administración confirma los pedidos en la Bandeja de pedidos o en Pedidos"),
    ("albaran", "/documentos", "administración revisa y confirma los albaranes en Albaranes en papel"),
    ("furgoneta", "/motor", "la dirección decide sobre la flota y el calendario a partir de Motor que aprende"),
    ("vehiculo", "/motor", "la dirección decide sobre la flota y el calendario a partir de Motor que aprende"),
    ("cliente", "/clientes-360", "el comercial decide en Cliente 360 y en Tareas comerciales"),
    ("aviso", "/avisos", "los avisos se gestionan en Avisos a clientes"),
    ("mensaje", "/pedidos/bandeja", "los mensajes se gestionan en la Bandeja de pedidos"),
]


@dataclass
class Respuesta:
    texto: str
    herramientas: list[dict] = field(default_factory=list)
    proveedor: str = "mock"


def _seccion_datos(usadas: list[dict]) -> str:
    if not usadas:
        return "\n\nDatos usados:\n- Ninguno (no se ha consultado ninguna herramienta)."
    lineas = ["", "", "Datos usados:"]
    for u in usadas:
        params = ", ".join(f"{k}={v}" for k, v in (u.get("parametros") or {}).items()) or "sin parámetros"
        lineas.append(f"- {u['nombre']}({params}) → {u.get('pantalla', '')}")
    return "\n".join(lineas)


# ---------------------------------------------------------------------------
# Mock: enrutador por palabras clave (16.3) y redacción con plantillas
# ---------------------------------------------------------------------------


def enrutar(pregunta: str) -> list[tuple[str, dict]]:
    q = utils.norm_texto(pregunta)
    hoy = config.today()
    d30 = {"desde": (hoy - timedelta(days=30)).isoformat(), "hasta": hoy.isoformat()}
    out: list[tuple[str, dict]] = []
    codigo_cli = re.search(r"\bc\d{3}\b", q)
    codigo_doc = re.search(r"\b[pa]26-\d{6}\b", q)
    if "pendiente" in q or "bandeja" in q:
        out.append(("pedidos_pendientes", {}))
    if re.search(r"manana|ruta|reparto", q):
        out.append(("plan_reparto", {"fecha": None}))
    if re.search(r"escenario|furgoneta|flota|dias|gasolina|combustible", q):
        out.append(("comparar_escenarios", {}))
    if re.search(r"riesgo|perdiendo|abandono", q):
        out.append(("clientes_en_riesgo", {}))
    if "bodega" in q or "vendemos" in q:
        out.append(("ventas_por_bodega", dict(d30)))
    if codigo_cli:
        out.append(("resumen_cliente", {"codigo_cliente": codigo_cli.group(0).upper()}))
    if codigo_doc:
        out.append(("resumen_documento", {"numero": codigo_doc.group(0).upper()}))
    if "incidenc" in q:
        out.append(("incidencias_abiertas", {"tipo": None}))
    if "abono" in q or "falta" in q:
        out.append(("propuestas_abono", dict(d30)))
    if "ahorro" in q or "tecleo" in q:
        out.append(("ahorro_estimado", dict(d30)))
    if "aviso" in q or "whatsapp" in q:
        out.append(("avisos_enviados", dict(d30)))
    # «resumen» genérico → indicadores, salvo que la pregunta ya pida un cliente o documento concreto
    if re.search(r"indicador|kpi", q) or ("resumen" in q and not (codigo_cli or codigo_doc)):
        out.append(("kpis", {"bloque": None}))
    vistos, unicos = set(), []
    for nombre, params in out:
        if nombre not in vistos:
            vistos.add(nombre)
            unicos.append((nombre, params))
    return unicos[:MAX_HERRAMIENTAS]


def _n(v, d=0) -> str:
    return utils.num_es(v, d) if v is not None else "—"


def redactar(nombre: str, r: dict) -> str:
    if "error" in r:
        return r["error"] + "."
    if nombre == "pedidos_pendientes":
        p, m = r["pedidos_pendientes_de_confirmar"], r["mensajes_sin_convertir"]
        txt = f"Tienes {len(p)} pedidos pendientes de confirmar y {len(m)} mensajes sin convertir en la bandeja."
        if p:
            txt += " Pedidos: " + ", ".join(f"{x['numero']} ({x['cliente']}, {x['cajas']} cajas)" for x in p[:6]) + "."
        if m:
            txt += " Mensajes de: " + ", ".join(x["cliente"] or x["remitente"] for x in m[:8]) + "."
        return txt
    if nombre == "plan_reparto":
        if r["plan"] is None:
            return f"No hay plan calculado para el {utils.fecha_corta(date.fromisoformat(r['fecha']))}. Hay {r['pedidos_confirmados']} pedidos confirmados para ese día."
        por = ", ".join(f"{k}: {v} paradas" for k, v in r["paradas_por_furgoneta"].items())
        return f"Plan del {r['fecha']} ({r['plan']}): {por}; {len(r['aplazados'])} aplazados; {_n(r['km'], 1)} km."
    if nombre == "comparar_escenarios":
        e = r["escenarios"]
        base = e[0]
        lineas = [f"{x['nombre']}: {_n(x['km'])} km, {_n(x['litros'])} l de gasóleo, {_n(x['co2_kg'])} kg de CO₂, coste {utils.eur(x['coste_total_eur'] or 0, 0)}, {_n(x['aplazados'])} aplazados." for x in e]
        txt = "Semana del 30/11 al 04/12 (" + r["origen"] + "):\n" + "\n".join(lineas)
        fijos = next((x for x in e if "Días fijos por zona" in x["nombre"]), None)
        if fijos and base["litros"]:
            ahorro_l = base["litros"] - fijos["litros"]
            ahorro_eur = (base["coste_combustible_eur"] or 0) - (fijos["coste_combustible_eur"] or 0)
            txt += (
                f"\nCon días fijos por zona se ahorrarían {_n(ahorro_l, 1)} l de gasóleo ({utils.pct(ahorro_l / base['litros'])}), "
                f"unos {utils.eur(ahorro_eur)} de combustible a la semana frente al reparto a demanda."
            )
        return txt + "\n" + r["aviso"]
    if nombre == "clientes_en_riesgo":
        cs = r["clientes"]
        if not cs:
            return "No hay clientes con señales de prioridad alta o media."
        return "Clientes con señales:\n" + "\n".join(f"- {x['cliente']} {x['nombre']}: {x['motivo']} (prioridad {x['prioridad']})" for x in cs)
    if nombre == "resumen_cliente":
        b = ", ".join(f"{x['bodega']} {utils.pct(x['cuota'])}" for x in r["bodegas"][:4])
        s = "; ".join(r["senales"]) or "sin señales"
        return (
            f"{r['cliente']} {r['nombre']} ({r['tipo']}, zona {r['zona']}, tarifa {r['tarifa']}): {r['cajas_ultimas_8_semanas']} cajas en las últimas 8 semanas "
            f"frente a {r['cajas_8_semanas_anteriores']} en las 8 anteriores. Bodegas: {b or '—'}. Señales: {s}. Incidencias de cliente: {r['incidencias_cliente']}."
        )
    if nombre == "ventas_por_bodega":
        bs = r["bodegas"][:5]
        if not bs:
            return "No hay ventas en el periodo."
        return f"Ventas del {r['desde']} al {r['hasta']}: " + "; ".join(
            f"{x['bodega']} {utils.eur(x['importe'], 0)} ({x['cajas']} cajas" + (f", {'+' if x['variacion'] >= 0 else ''}{utils.pct(x['variacion'])} frente al periodo anterior" if x["variacion"] is not None else "") + ")"
            for x in bs
        ) + "."
    if nombre == "incidencias_abiertas":
        inc = r["incidencias"]
        partes = [f"{len(v)} de {k}" for k, v in inc.items()]
        detalle = [f"{x['regla']} {x['mensaje']}" for x in inc.get("albaran", [])[:5]]
        return "Incidencias abiertas: " + ", ".join(partes) + "." + (" Albaranes: " + "; ".join(detalle) + "." if detalle else "")
    if nombre == "propuestas_abono":
        n = len(r["albaranes_papel"]) + len(r["entregas_digitales"]) + len(r["incidencias_de_clientes"])
        det = [f"{x['albaran']} ({x['cliente']}): {'; '.join(x['anotaciones'])}" for x in r["albaranes_papel"]]
        det += [f"{x['albaran']} ({x['cliente']}): {x['incidencia']}" for x in r["entregas_digitales"]]
        return f"Hay {n} posibles abonos (faltas y roturas)." + (" " + " · ".join(det) if det else "")
    if nombre == "resumen_documento":
        return "Documento: " + ", ".join(f"{k} {v}" for k, v in r.items() if k not in {"pantalla"} and v not in (None, [], ""))
    if nombre == "kpis":
        return "Indicadores:\n" + "\n".join(f"- {i['nombre']}: {i['valor']} ({i['etiqueta']})" for i in r["indicadores"]) + f"\n{r['nota']}."
    if nombre == "ahorro_estimado":
        return (
            f"Del {r['desde']} al {r['hasta']}: {r['albaranes_sin_intervencion']} albaranes sin intervención y {r['pedidos_digitales']} pedidos digitales "
            f"evitan unas {_n(r['horas_evitadas'], 1)} h de tecleo ({utils.eur(r['coste_evitado_eur'])}). {r['nota']}."
        )
    if nombre == "avisos_enviados":
        por = ", ".join(f"{k}: {v}" for k, v in r["por_plantilla"].items()) or "ninguno"
        return f"Avisos en la bandeja de salida: {r['mensajes']} ({por}); {r['omitidas_sin_consentimiento']} omitidos sin consentimiento. Coste estimado {utils.eur(r['coste_estimado_eur'])}. {r['nota']}."
    return json.dumps(r, ensure_ascii=False)[:500]


def _respuesta_accion(pregunta: str) -> str:
    q = utils.norm_texto(pregunta)
    for clave, pantalla, texto in _PANTALLA_ACCION:
        if clave in q:
            return f"No puedo hacer cambios ni tomar decisiones: {texto} ({pantalla}). Puedo darte los datos para que decidas."
    return "No puedo hacer cambios ni tomar decisiones: lo hacen las personas en sus pantallas. Puedo darte los datos para que decidas."


def responder_mock(session: Session, pregunta: str) -> Respuesta:
    q = utils.norm_texto(pregunta)
    if _PERSONAS.search(q):
        texto = "No valoro el rendimiento de personas concretas (conductores o empleados). Puedo darte indicadores agregados del servicio."
        return Respuesta(texto + _seccion_datos([]))
    if _ACCION.search(q):
        return Respuesta(_respuesta_accion(pregunta) + _seccion_datos([]))
    llamadas = enrutar(pregunta)
    if not llamadas:
        texto = "No he entendido la pregunta. Prueba con alguna de estas:\n" + "\n".join(f"- {s}" for s in prompts.SUGERIDAS)
        return Respuesta(texto + _seccion_datos([]))
    partes, usadas = [], []
    for nombre, params in llamadas:
        r = tools.ejecutar(session, nombre, params)
        partes.append(redactar(nombre, r))
        usadas.append({"nombre": nombre, "parametros": params, "pantalla": r.get("pantalla", "")})
    return Respuesta("\n\n".join(partes) + _seccion_datos(usadas), usadas)


# ---------------------------------------------------------------------------
# Anthropic (opcional; nunca se ejecuta en los tests)
# ---------------------------------------------------------------------------


def responder_anthropic(session: Session, pregunta: str) -> Respuesta:
    import anthropic

    if not config.settings.anthropic_api_key:
        return Respuesta("El proveedor anthropic no está configurado (falta ANTHROPIC_API_KEY)." + _seccion_datos([]), proveedor="anthropic")
    client = anthropic.Anthropic(api_key=config.settings.anthropic_api_key)
    hoy = config.today()
    mensajes: list[dict] = [{"role": "user", "content": f"Hoy es {utils.DIAS[hoy.weekday()]} {hoy.isoformat()}.\n\n{pregunta}"}]
    usadas: list[dict] = []
    texto_final = ""
    for _ in range(MAX_HERRAMIENTAS + 1):
        quedan = MAX_HERRAMIENTAS - len(usadas)
        try:
            resp = client.messages.create(
                model=config.settings.anthropic_model,
                max_tokens=4096,
                system=prompts.SISTEMA,
                tools=tools.ESQUEMAS if quedan > 0 else [],
                messages=mensajes,
            )
        except anthropic.APIConnectionError:
            return Respuesta("No se ha podido conectar con el servicio de IA." + _seccion_datos(usadas), usadas, "anthropic")
        except anthropic.APIStatusError as exc:
            return Respuesta(f"El servicio de IA ha devuelto un error ({exc.status_code})." + _seccion_datos(usadas), usadas, "anthropic")
        if resp.stop_reason == "refusal":
            return Respuesta("El servicio de IA no ha respondido a esta pregunta." + _seccion_datos(usadas), usadas, "anthropic")
        texto_final = "".join(b.text for b in resp.content if b.type == "text")
        llamadas = [b for b in resp.content if b.type == "tool_use"]
        if resp.stop_reason != "tool_use" or not llamadas:
            break
        mensajes.append({"role": "assistant", "content": resp.content})
        resultados = []
        for b in llamadas:
            if len(usadas) >= MAX_HERRAMIENTAS:
                resultados.append({"type": "tool_result", "tool_use_id": b.id, "content": "Límite de 4 herramientas alcanzado.", "is_error": True})
                continue
            params = dict(b.input or {})
            r = tools.ejecutar(session, b.name, params)
            usadas.append({"nombre": b.name, "parametros": params, "pantalla": r.get("pantalla", "")})
            resultados.append({"type": "tool_result", "tool_use_id": b.id, "content": json.dumps(r, ensure_ascii=False, default=str)})
        mensajes.append({"role": "user", "content": resultados})
    if "Datos usados" not in texto_final:
        texto_final += _seccion_datos(usadas)
    return Respuesta(texto_final, usadas, "anthropic")


def responder(session: Session, usuario: str, pregunta: str, proveedor: str | None = None) -> Respuesta:
    proveedor = (proveedor or config.settings.ai_provider or "mock").lower()
    pregunta = (pregunta or "").strip()[:1000]
    if proveedor == "anthropic":
        r = responder_anthropic(session, pregunta)
    else:
        r = responder_mock(session, pregunta)
    session.add(
        ConsultaAsistente(
            fecha=config.now(),
            usuario=usuario,
            pregunta=pregunta,
            herramientas_usadas=r.herramientas,
            respuesta=r.texto,
            proveedor=r.proveedor,
        )
    )
    audit.log(session, usuario, "consulta_asistente", "asistente", herramientas=[h["nombre"] for h in r.herramientas], proveedor=r.proveedor)
    return r
