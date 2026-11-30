"""Llamadas (12): registro del audio, transcripción, clasificación y paso a la bandeja de la v2.

- Pedido → `mensaje_entrante` con `canal='audio'` (la v2 no tiene canal `llamada`) y `origen: "llamada"` en
  `interpretacion_json`; pasa por el **mismo** intérprete y las mismas reglas P01–P09.
- Queja → incidencia abierta para administración (`incidencia_pedido`, regla `CLI`, enlazada al último
  pedido entregado del cliente si lo hay).
- Otro de un número desconocido → solicitud de alta (`alta_cliente`).
- Consulta → queda en /llamadas para que la atienda una persona.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, config
from ..models import IncidenciaPedido, Llamada, Pedido
from ..orders import intake, rules
from ..web_public.content import crear_alta
from . import clasificar, transcribe

EXTENSIONES = {".wav", ".mp3", ".m4a", ".ogg"}
MAX_BYTES = 25 * 1024 * 1024
RE_NOMBRE = re.compile(r"(\d{8})-(\d{6})_(\+\d{9,15})")
Transcriptor = Callable[[Path], tuple[str, list[dict], float]]


def dir_audios() -> Path:
    return config.settings.llamadas_dir / "audios"


def datos_de_nombre(nombre: str) -> tuple[str | None, datetime | None]:
    """Teléfono y fecha si el fichero sigue el patrón `AAAAMMDD-HHMMSS_+34XXXXXXXXX.ext`."""
    m = RE_NOMBRE.search(Path(nombre).name)
    if not m:
        return None, None
    try:
        cuando = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
    except ValueError:
        cuando = None
    return m.group(3), cuando


def registrar(
    session: Session, datos: bytes, nombre: str, origen: str, telefono: str | None = None, recibida_en: datetime | None = None
) -> tuple[Llamada, bool]:
    ext = Path(nombre).suffix.lower()
    if ext not in EXTENSIONES:
        raise HTTPException(422, "Formato de audio no admitido (wav, mp3, m4a u ogg).")
    if len(datos) > MAX_BYTES:
        raise HTTPException(413, "El audio supera 25 MB.")
    if not datos:
        raise HTTPException(422, "El fichero está vacío.")
    sha = hashlib.sha256(datos).hexdigest()
    existente = session.scalar(select(Llamada).where(Llamada.sha256 == sha))
    if existente is not None:
        return existente, False
    tel_nombre, fecha_nombre = datos_de_nombre(nombre)
    destino = dir_audios() / f"{sha[:20]}{ext}"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(datos)
    ll = Llamada(
        fichero=str(destino), sha256=sha, origen=origen, telefono=telefono or tel_nombre,
        recibida_en=recibida_en or fecha_nombre or config.now(), estado="nueva",
    )
    session.add(ll)
    session.flush()
    audit.log(session, "sistema", "recibir_llamada", f"llamada:{ll.id}", origen=origen, fichero=Path(nombre).name)
    return ll, True


def _texto_demo(sha: str) -> str | None:
    """Transcripción literal de una llamada de demostración (si no hay modelo de voz)."""
    from . import demo

    manifiesto = demo.leer_manifiesto()
    item = manifiesto.get(sha)
    return item["texto"] if item else None


def procesar(session: Session, ll: Llamada, transcriptor: Transcriptor | None = None) -> Llamada:
    if ll.estado not in {"nueva", "error"}:
        return ll
    try:
        if transcriptor is not None:
            texto, segs, dur = transcriptor(Path(ll.fichero))
        else:
            texto, segs, dur = transcribe.transcribir(Path(ll.fichero), prompt=transcribe.vocabulario(session))
    except transcribe.ModeloNoDisponible as exc:
        texto = _texto_demo(ll.sha256)
        if texto is None:
            ll.estado = "error"
            ll.segmentos_json = [{"error": str(exc)}]
            audit.log(session, "sistema", "error_transcripcion", f"llamada:{ll.id}", error=str(exc))
            return ll
        segs, dur = [{"inicio": 0.0, "fin": 0.0, "texto": texto, "demo_sin_whisper": True}], None
    except Exception as exc:  # noqa: BLE001 - audio dañado, códec…: se registra y se sigue
        ll.estado = "error"
        ll.segmentos_json = [{"error": f"No se ha podido transcribir: {exc}"}]
        audit.log(session, "sistema", "error_transcripcion", f"llamada:{ll.id}", error=repr(exc)[:300])
        return ll
    ll.transcripcion = texto
    ll.segmentos_json = segs
    ll.duracion_s = dur
    ll.estado = "transcrita"
    session.flush()
    return interpretar(session, ll)


def registrar_transcripcion(
    session: Session, texto: str, telefono: str | None, recibida_en: datetime | None = None, origen: str = "subida", audio_no_disponible: bool = True, clave: str = ""
) -> Llamada:
    """Llamada sin audio (no hay voz española en el equipo): la transcripción ya viene hecha."""
    sha = hashlib.sha256(f"sin-audio|{clave}|{telefono}|{texto}".encode()).hexdigest()
    existente = session.scalar(select(Llamada).where(Llamada.sha256 == sha))
    if existente is not None:
        return existente
    ll = Llamada(
        fichero="", sha256=sha, origen=origen, telefono=telefono, recibida_en=recibida_en or config.now(), duracion_s=None,
        transcripcion=texto, segmentos_json=[{"inicio": 0.0, "fin": 0.0, "texto": texto, "audio_no_disponible": audio_no_disponible}],
        estado="transcrita",
    )
    session.add(ll)
    session.flush()
    return interpretar(session, ll)


def interpretar(session: Session, ll: Llamada) -> Llamada:
    texto = ll.transcripcion or ""
    tel = ll.telefono or "(desconocido)"
    clase = clasificar.clasificar(session, texto, tel)
    ll.clasificacion = clase
    cliente = rules.cliente_por_remitente(session, tel) if ll.telefono else None
    if clase == "pedido":
        m = intake.recibir(session, "audio", tel, texto, ll.recibida_en, adjunto=f"llamada:{ll.id}")
        intake.interpretar(session, m)
        interp = dict(m.interpretacion_json or {})
        interp["origen"] = "llamada"
        interp["llamada_id"] = ll.id
        m.interpretacion_json = interp
        ll.mensaje_id = m.id
    elif clase == "queja":
        ultimo = None
        if cliente is not None:
            ultimo = session.scalar(
                select(Pedido).where(Pedido.cliente_codigo == cliente.codigo, Pedido.estado.in_(["ENTREGADO", "ENTREGADO_CON_INCIDENCIA"]))
                .order_by(Pedido.fecha_entrega.desc(), Pedido.id.desc())
            )
        quien = f"{cliente.codigo} · {cliente.nombre}" if cliente else tel
        session.add(IncidenciaPedido(
            pedido_id=ultimo.id if ultimo else None, mensaje_id=None, regla="CLI", severidad="aviso",
            mensaje=f"Queja por llamada #{ll.id} de {quien}: «{texto}»" + (f" (último pedido entregado {ultimo.numero})" if ultimo else ""),
            estado="abierta",
        ))
    elif clase == "otro" and cliente is None:
        crear_alta(session, {
            "nombre_local": f"Contacto por llamada {tel}", "tipo": "otro", "contacto": "(por confirmar)",
            "telefono": tel if tel.startswith("+") else "", "email": "", "direccion": "(por confirmar)",
            "municipio": "(por confirmar)", "mensaje": texto, "origen": f"llamada:{ll.id}",
        })
    ll.estado = "interpretada"
    session.flush()
    audit.log(session, "sistema", "interpretar_llamada", f"llamada:{ll.id}", clasificacion=clase, mensaje=ll.mensaje_id)
    return ll


def resaltar(ll: Llamada, interp: dict | None) -> list[dict]:
    """Segmentos con los fragmentos de cantidades y artículos detectados marcados para la vista."""
    from .. import utils

    claves = []
    for lin in (interp or {}).get("lineas") or []:
        t = (lin.get("texto_original") or "").strip()
        if t:
            claves.append(t)
    out = []
    for s in ll.segmentos_json or []:
        if "texto" not in s:
            continue
        texto = s["texto"]
        norm = utils.norm_texto(texto)
        marcas = []
        for c in claves:
            i = norm.find(utils.norm_texto(c))
            if i >= 0:
                marcas.append((i, i + len(c)))
        marcas.sort()
        trozos, pos = [], 0
        for a, b in marcas:
            if a < pos:
                continue
            if a > pos:
                trozos.append({"t": texto[pos:a], "m": False})
            trozos.append({"t": texto[a:b], "m": True})
            pos = b
        if pos < len(texto):
            trozos.append({"t": texto[pos:], "m": False})
        out.append({"inicio": s.get("inicio", 0.0), "fin": s.get("fin", 0.0), "trozos": trozos})
    return out


def vencidas(session: Session, hoy: datetime | None = None) -> list[Llamada]:
    from datetime import timedelta

    limite = (hoy or config.now()) - timedelta(days=config.settings.retencion_audio_dias)
    return [ll for ll in session.scalars(select(Llamada).where(Llamada.recibida_en < limite).order_by(Llamada.recibida_en)) if ll.fichero]


def eliminar_audios_vencidos(session: Session, usuario: str) -> int:
    """La persona confirma y se borran los ficheros de audio vencidos; la transcripción se conserva."""
    n = 0
    for ll in vencidas(session):
        p = Path(ll.fichero)
        if p.exists() and dir_audios() in p.parents:
            p.unlink()
        ll.fichero = ""
        segs = list(ll.segmentos_json or [])
        segs.append({"audio_eliminado": config.now().isoformat(timespec="seconds"), "por": usuario})
        ll.segmentos_json = segs
        n += 1
    audit.log(session, usuario, "eliminar_audios_vencidos", "llamadas", n=n, retencion_dias=config.settings.retencion_audio_dias)
    return n


__all__ = ["registrar", "procesar", "interpretar", "registrar_transcripcion", "resaltar", "vencidas", "eliminar_audios_vencidos", "json"]
