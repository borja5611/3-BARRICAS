"""Llamadas de demostración L01–L08 (12.4, literales).

Si hay una voz española de Windows (pyttsx3: Helena, Laura, Pablo…), se generan `.wav` con estos textos en
`data/llamadas/demo/` con el patrón de nombre `AAAAMMDD-HHMMSS_+34XXXXXXXXX.wav`. Si no la hay, se guardan los
textos como transcripción ya hecha y se marca «audio no disponible».
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from .. import audit, config

LLAMADAS = [
    ("L01", "+34600000007", "Hola, soy de Olavide. Para el miércoles me pones tres cajas de Pittacum crianza y dos de Terras Gauda. Gracias.", "Pedido C007, 2 líneas"),
    ("L02", "+34600000010", "Buenos días, del restaurante Goya. Mándame cuatro de Protos roble, dos de verdejo de Bornos y una de Moët para el viernes.", "Pedido C010, 3 líneas"),
    ("L03", "+34600000019", "Oye, ¿me puedes decir cuánto está la caja de Estola?", "Consulta"),
    ("L04", "+34600000028", "Para el jueves cinco cajas de Dominio de Tares y dos de Quinta Sardonia.", "Pedido C028, 2 líneas"),
    ("L05", "+34600000002", "Lo del otro día llegó una caja rota, a ver cómo lo hacemos.", "Queja → incidencia para administración"),
    ("L06", "+34600000017", "Ponme lo de siempre pero con una de Oporto más.", "Pedido con aclaración (P02) y la línea de Oporto"),
    ("L07", "+34600000099", "Hola, tengo un restaurante en Tres Cantos y querría trabajar con vosotros.", "Otro → crear alta_cliente"),
    ("L08", "+34600000011", "Necesito seis cajas de Moët para mañana, es urgente.", "Pedido C011; la persona puede marcarlo urgente"),
]


def dir_demo() -> Path:
    return config.settings.llamadas_dir / "demo"


def minuto_llamada(i: int) -> int:
    """L01 a las 08:00 y una llamada cada 9 minutos."""
    return 8 * 60 + i * 9


def nombre_fichero(i: int, telefono: str) -> str:
    hoy = config.today()
    m = minuto_llamada(i)
    return f"{hoy:%Y%m%d}-{m // 60:02d}{m % 60:02d}00_{telefono}.wav"


def voz_espanola():
    import pyttsx3

    motor = pyttsx3.init()
    for v in motor.getProperty("voices"):
        marca = f"{v.id} {v.name}"
        if "ES" in marca or "Spanish" in marca:
            return motor, v
    return motor, None


def generar_audios(destino: Path | None = None) -> dict:
    """Genera los .wav (si hay voz española) y el manifiesto {sha256: {id, telefono, texto}}."""
    destino = destino or dir_demo()
    destino.mkdir(parents=True, exist_ok=True)
    manifiesto: dict[str, dict] = {}
    try:
        motor, voz = voz_espanola()
    except Exception:  # noqa: BLE001 - sin motor de voz en el sistema
        motor, voz = None, None
    disponible = voz is not None
    if disponible:
        motor.setProperty("voice", voz.id)
        motor.setProperty("rate", 165)
        for i, (lid, tel, texto, _) in enumerate(LLAMADAS):
            motor.save_to_file(texto, str(destino / nombre_fichero(i, tel)))
        motor.runAndWait()
    for i, (lid, tel, texto, esperado) in enumerate(LLAMADAS):
        f = destino / nombre_fichero(i, tel)
        if disponible and f.exists() and f.stat().st_size > 0:
            sha = hashlib.sha256(f.read_bytes()).hexdigest()
            manifiesto[sha] = {"id": lid, "telefono": tel, "texto": texto, "fichero": f.name, "esperado": esperado}
        else:
            manifiesto[f"sin-audio-{lid}"] = {"id": lid, "telefono": tel, "texto": texto, "fichero": "", "esperado": esperado, "audio_no_disponible": True}
    (destino / "manifest.json").write_text(json.dumps(manifiesto, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifiesto


def leer_manifiesto() -> dict:
    f = dir_demo() / "manifest.json"
    if not f.exists():
        return {}
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        return {}


def cargar_demo(session: Session, usuario: str, ids: list[str] | None = None, transcriptor=None) -> list:
    """Registra y procesa las llamadas de demostración (con audio si existe; si no, con el texto)."""
    from . import pipeline

    manifiesto = leer_manifiesto() or generar_audios()
    por_id = {v["id"]: (k, v) for k, v in manifiesto.items()}
    out = []
    for i, (lid, tel, texto, _) in enumerate(LLAMADAS):
        if ids and lid not in ids:
            continue
        sha, item = por_id.get(lid, (None, None))
        cuando = datetime.combine(config.today(), datetime.min.time()).replace(hour=minuto_llamada(i) // 60, minute=minuto_llamada(i) % 60)
        f = dir_demo() / item["fichero"] if item and item.get("fichero") else None
        if f is not None and f.exists():
            ll, nueva = pipeline.registrar(session, f.read_bytes(), f.name, "subida", tel, cuando)
            if nueva or ll.estado in {"nueva", "error"}:
                pipeline.procesar(session, ll, transcriptor)
        else:
            ll = pipeline.registrar_transcripcion(session, texto, tel, cuando, clave=lid)
        out.append(ll)
    audit.log(session, usuario, "cargar_llamadas_demo", "llamadas", n=len(out))
    return out
