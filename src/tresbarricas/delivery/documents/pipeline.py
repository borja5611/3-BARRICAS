"""Pipeline de albaranes en papel: recepción → extracción → normalización → reglas → estado.

Estados (v1, 8.1): RECIBIDO → EXTRAIDO | ERROR_EXTRACCION → VALIDADO_AUTOMATICO (→ EN_MUESTREO)
| PENDIENTE_REVISION → CONFIRMADO | CORREGIDO | RECHAZADO. Transiciones no listadas → 409.
"""

from __future__ import annotations

import copy
import hashlib
import random
import re
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ... import audit, config, utils
from ...models import AlbaranValidado, Articulo, Cliente, Correccion, Documento, Incidencia, LineaValidada
from ...orders.common import precio_para
from . import normalize, providers, rules

TRANSICIONES: dict[str, set[str]] = {
    "RECIBIDO": {"EXTRAIDO", "ERROR_EXTRACCION"},
    "EXTRAIDO": {"VALIDADO_AUTOMATICO", "PENDIENTE_REVISION"},
    "ERROR_EXTRACCION": {"PENDIENTE_REVISION"},
    "VALIDADO_AUTOMATICO": {"EN_MUESTREO"},
    "EN_MUESTREO": {"CONFIRMADO", "CORREGIDO"},
    "PENDIENTE_REVISION": {"CONFIRMADO", "CORREGIDO", "RECHAZADO"},
    "CONFIRMADO": set(),
    "CORREGIDO": set(),
    "RECHAZADO": set(),
}
CERRADOS_VALIDOS = {"VALIDADO_AUTOMATICO", "CONFIRMADO", "CORREGIDO"}
MAX_BYTES = 10 * 1024 * 1024


def transicion(doc: Documento, nuevo: str) -> None:
    if nuevo not in TRANSICIONES.get(doc.estado, set()):
        raise HTTPException(409, f"Transición no permitida: {doc.estado} → {nuevo}")
    doc.estado = nuevo


def bloqueantes_abiertas(doc: Documento) -> list[Incidencia]:
    return [i for i in doc.incidencias if i.estado == "abierta" and i.severidad == "bloqueante"]


def _guardar_fichero(data: bytes, nombre: str, sha: str) -> str:
    destino = config.settings.uploads_dir / "documentos"
    destino.mkdir(parents=True, exist_ok=True)
    limpio = re.sub(r"[^A-Za-z0-9._-]", "_", Path(nombre).name)[-60:] or "documento"
    path = destino / f"{sha[:12]}_{limpio}"
    if not path.exists():
        path.write_bytes(data)
    return str(path)


def _confianza_media(data: dict) -> float | None:
    vals = [float(v) for v in (data.get("confianza") or {}).values() if v is not None]
    return round(sum(vals) / len(vals), 3) if vals else None


def _crear_incidencias(doc: Documento, hallazgos: list[rules.Hallazgo]) -> None:
    for h in hallazgos:
        doc.incidencias.append(
            Incidencia(
                regla=h.regla,
                categoria=h.categoria,
                severidad=h.severidad,
                campo=h.campo,
                mensaje=h.mensaje,
                valor_leido=h.valor_leido,
                valor_esperado=h.valor_esperado,
                estado="abierta",
            )
        )


def escribir_validado(session: Session, doc: Documento, usuario: str, propuesta_abono: bool) -> None:
    data = doc.normalizado_json or {}
    session.execute(delete(LineaValidada).where(LineaValidada.documento_id == doc.id))
    session.execute(delete(AlbaranValidado).where(AlbaranValidado.documento_id == doc.id))
    cab = data.get("cabecera") or {}
    cliente = session.get(Cliente, cab.get("cliente")) if cab.get("cliente") else None
    total_b = total_u = 0
    total = Decimal("0")
    for i, linea in enumerate(data.get("lineas") or []):
        art = session.get(Articulo, linea.get("cod")) if linea.get("cod") else None
        pu = precio_para(session, cliente, art) if art else Decimal("0")
        b, u = int(linea.get("bultos") or 0), int(linea.get("uds") or 0)
        imp = utils.money(pu * u)
        total_b += b
        total_u += u
        total += imp
        session.add(
            LineaValidada(
                documento_id=doc.id,
                orden=i + 1,
                articulo_codigo=linea.get("cod"),
                denominacion=art.denominacion if art else linea.get("art"),
                bultos=b,
                unidades=u,
                precio_unidad=pu,
                importe=imp,
            )
        )
    fecha = None
    try:
        fecha = date.fromisoformat(cab.get("fecha")) if cab.get("fecha") else None
    except ValueError:
        fecha = None
    session.add(
        AlbaranValidado(
            documento_id=doc.id,
            numero=cab.get("numero") or "",
            fecha=fecha,
            cliente_codigo=cab.get("cliente"),
            forma_pago=cab.get("forma_pago"),
            total_bultos=total_b,
            total_unidades=total_u,
            importe_base=utils.money(total),
            firma_presente=bool((data.get("firma") or {}).get("presente")),
            propuesta_abono=propuesta_abono,
            validado_por=usuario,
            validado_en=config.now(),
        )
    )


def evaluar_y_asignar(session: Session, doc: Documento) -> None:
    """Ejecuta las reglas sobre el normalizado y decide el estado desde EXTRAIDO."""
    hallazgos, abono = rules.evaluar(
        session, doc.normalizado_json or {}, doc.recibido_en, config.settings.confidence_threshold
    )
    _crear_incidencias(doc, hallazgos)
    session.flush()
    if not hallazgos:
        transicion(doc, "VALIDADO_AUTOMATICO")
        escribir_validado(session, doc, "sistema", abono)
        sorteo = random.Random(doc.id).random()
        if sorteo < config.settings.sampling_rate:
            transicion(doc, "EN_MUESTREO")
            doc.en_muestreo = True
    else:
        transicion(doc, "PENDIENTE_REVISION")


def procesar(
    session: Session,
    data: bytes,
    nombre: str,
    origen: str = "subida",
    usuario: str = "sistema",
    proveedor: str | None = None,
    ruta_existente: str | None = None,
) -> tuple[Documento, bool]:
    """Procesa una imagen. Devuelve (documento, nuevo). Si el SHA-256 ya existe, no se repite."""
    sha = hashlib.sha256(data).hexdigest()
    existente = session.scalar(select(Documento).where(Documento.sha256 == sha))
    if existente is not None:
        return existente, False
    media_type = providers.media_type_de(data) or "image/png"
    extractor = providers.get_extractor(proveedor)
    inicio = time.perf_counter()
    doc = Documento(
        fichero=ruta_existente or _guardar_fichero(data, nombre, sha),
        sha256=sha,
        origen=origen,
        recibido_en=config.now(),
        estado="RECIBIDO",
        proveedor_ia=extractor.nombre,
    )
    session.add(doc)
    session.flush()
    audit.log(session, usuario, "subir_documento", f"documento:{doc.id}", fichero=nombre, origen=origen)

    extraccion = None
    error = None
    for _ in range(2):  # reintento único
        try:
            extraccion = extractor.extract(data, media_type)
            break
        except providers.ExtractionError as exc:
            error = str(exc)
    if extraccion is None:
        transicion(doc, "ERROR_EXTRACCION")
        doc.extraccion_json = {"error": error}
        doc.tiempo_proceso_ms = int((time.perf_counter() - inicio) * 1000)
        transicion(doc, "PENDIENTE_REVISION")
        doc.incidencias.append(
            Incidencia(
                regla="R13",
                categoria="DOCUMENTO_REVISION",
                severidad="bloqueante",
                campo="documento",
                mensaje="Error de lectura: revisión completa manual",
                estado="abierta",
            )
        )
        audit.log(session, "sistema", "error_extraccion", f"documento:{doc.id}", error=error)
        return doc, True

    transicion(doc, "EXTRAIDO")
    doc.extraccion_json = extraccion
    doc.normalizado_json = normalize.normalizar(extraccion)
    doc.confianza_media = _confianza_media(extraccion)
    evaluar_y_asignar(session, doc)
    doc.tiempo_proceso_ms = int((time.perf_counter() - inicio) * 1000)
    audit.log(session, "sistema", "procesar_documento", f"documento:{doc.id}", estado=doc.estado)
    return doc, True


def cargar_demo(session: Session, usuario: str, n: int = 20) -> list[Documento]:
    base = config.settings.albaranes_demo_dir
    docs = []
    for i in range(1, n + 1):
        png = base / f"ALB-{i:04d}.png"
        if not png.exists():
            continue
        doc, _ = procesar(session, png.read_bytes(), png.name, origen="demo", usuario=usuario, ruta_existente=str(png))
        docs.append(doc)
    audit.log(session, usuario, "cargar_albaranes_demo", "documentos", n=len(docs))
    return docs


def nombre_documento(doc: Documento) -> str:
    return Path(doc.fichero).name


def numero_albaran(doc: Documento) -> str | None:
    return ((doc.normalizado_json or {}).get("cabecera") or {}).get("numero")


# ---------------------------------------------------------------------------
# Acciones de la persona
# ---------------------------------------------------------------------------


def _cerrar(doc: Documento, usuario: str) -> None:
    doc.cerrado_por = usuario
    doc.cerrado_en = config.now()


def _resolver_abiertas(doc: Documento, usuario: str, resolucion: str) -> None:
    for inc in doc.incidencias:
        if inc.estado == "abierta":
            inc.estado = "resuelta"
            inc.resuelta_por = usuario
            inc.resuelta_en = config.now()
            inc.resolucion = resolucion


def confirmar(session: Session, doc: Documento, usuario: str) -> None:
    if doc.estado not in {"PENDIENTE_REVISION", "EN_MUESTREO"}:
        raise HTTPException(409, f"No se puede confirmar un documento en estado {doc.estado}")
    if bloqueantes_abiertas(doc):
        raise HTTPException(409, "Hay incidencias bloqueantes abiertas: corrige antes de confirmar.")
    abono = any(i.regla == "R11" for i in doc.incidencias)
    _resolver_abiertas(doc, usuario, "confirmado sin cambios")
    transicion(doc, "CONFIRMADO")
    _cerrar(doc, usuario)
    escribir_validado(session, doc, usuario, abono)
    audit.log(session, usuario, "confirmar_documento", f"documento:{doc.id}")


def _get_path(data: dict, path: str):
    m = re.fullmatch(r"lineas\[(\d+)\]\.(\w+)", path)
    if m:
        return data["lineas"][int(m.group(1))].get(m.group(2))
    a, b = path.split(".")
    return (data.get(a) or {}).get(b)


def _set_path(data: dict, path: str, value) -> None:
    m = re.fullmatch(r"lineas\[(\d+)\]\.(\w+)", path)
    if m:
        data["lineas"][int(m.group(1))][m.group(2)] = value
        return
    a, b = path.split(".")
    data.setdefault(a, {})[b] = value


CAMPOS_EDITABLES_CAB = ["cabecera.numero", "cabecera.fecha", "cabecera.cliente", "cabecera.forma_pago", "totales.importe"]


def _convertir(path: str, valor: str):
    valor = (valor or "").strip()
    if path == "firma.presente":
        return valor.lower() in {"1", "true", "si", "sí", "on"}
    if valor == "":
        return None
    if path.endswith(".bultos") or path.endswith(".uds"):
        return normalize.norm_cantidad(valor)
    if path == "totales.importe":
        return normalize.norm_importe(valor)
    if path.endswith(".cod"):
        return normalize.norm_codigo(valor)
    if path == "cabecera.fecha":
        return normalize.norm_fecha(valor)
    if path == "cabecera.cliente":
        return normalize.norm_cliente(valor)
    if path == "cabecera.forma_pago":
        return normalize.norm_forma_pago(valor)
    if path == "firma.presente":
        return valor.lower() in {"1", "true", "si", "sí", "on"}
    return valor


def corregir(session: Session, doc: Documento, cambios: dict[str, str], usuario: str) -> bool:
    """Aplica correcciones. Devuelve True si el documento queda CORREGIDO."""
    if doc.estado not in {"PENDIENTE_REVISION", "EN_MUESTREO"}:
        raise HTTPException(409, f"No se puede corregir un documento en estado {doc.estado}")
    data = copy.deepcopy(doc.normalizado_json or {})
    aplicados = 0
    for path, bruto in cambios.items():
        nuevo = _convertir(path, bruto)
        try:
            anterior = _get_path(data, path)
        except (KeyError, IndexError, ValueError):
            continue
        if anterior == nuevo or (anterior is not None and nuevo is not None and str(anterior) == str(nuevo)):
            continue
        _set_path(data, path, nuevo)
        data.setdefault("confianza", {})[path] = 1.0  # verificado por una persona
        session.add(
            Correccion(
                documento_id=doc.id,
                campo=path,
                valor_anterior=None if anterior is None else str(anterior),
                valor_nuevo=None if nuevo is None else str(nuevo),
                usuario=usuario,
                fecha=config.now(),
            )
        )
        aplicados += 1
    if aplicados == 0:
        return False
    # Una persona ha revisado la imagen: tipo y calidad dejan de bloquear si corrige campos.
    data["tipo_documento"] = "albaran" if data.get("tipo_documento") in {None, "albaran"} else data["tipo_documento"]
    doc.normalizado_json = data
    hallazgos, abono = rules.evaluar(session, data, doc.recibido_en, config.settings.confidence_threshold)
    bloq = [h for h in hallazgos if h.severidad == "bloqueante"]
    audit.log(session, usuario, "corregir_documento", f"documento:{doc.id}", campos=list(cambios), aplicados=aplicados)
    if bloq:
        _resolver_abiertas(doc, usuario, "sustituida tras corrección")
        _crear_incidencias(doc, hallazgos)
        return False
    _resolver_abiertas(doc, usuario, "corregido")
    transicion(doc, "CORREGIDO")
    _cerrar(doc, usuario)
    escribir_validado(session, doc, usuario, abono or any(i.regla == "R11" for i in doc.incidencias))
    return True


def rechazar(session: Session, doc: Documento, usuario: str, motivo: str = "") -> None:
    if doc.estado != "PENDIENTE_REVISION":
        raise HTTPException(409, f"No se puede rechazar un documento en estado {doc.estado}")
    _resolver_abiertas(doc, usuario, "rechazado: nueva captura")
    transicion(doc, "RECHAZADO")
    _cerrar(doc, usuario)
    audit.log(session, usuario, "rechazar_documento", f"documento:{doc.id}", motivo=motivo)
