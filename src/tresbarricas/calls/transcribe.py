"""Transcripción local con faster-whisper (12.2): CPU, int8, español, VAD, beam 5. Nada sale de la máquina.

El modelo se descarga una vez con `python tasks.py datos-voz` (Hugging Face) a `data/modelos/whisper-<modelo>/`.
`BARRICAS_WHISPER_MODEL` admite `medium` si el equipo es potente. Los tests no ejecutan Whisper.
"""

from __future__ import annotations

import threading
from pathlib import Path

from .. import config

_modelos: dict[str, object] = {}
_lock = threading.Lock()


class ModeloNoDisponible(Exception):
    pass


def ruta_modelo(nombre: str | None = None) -> Path:
    nombre = nombre or config.settings.whisper_model
    return config.settings.modelos_dir / f"whisper-{nombre}"


def modelo_disponible(nombre: str | None = None) -> bool:
    d = ruta_modelo(nombre)
    return (d / "model.bin").exists()


def datos_voz(nombre: str | None = None) -> Path:
    from faster_whisper import download_model

    nombre = nombre or config.settings.whisper_model
    destino = ruta_modelo(nombre)
    destino.mkdir(parents=True, exist_ok=True)
    print(f"Descargando el modelo Whisper «{nombre}» de Hugging Face a {destino}…", flush=True)
    download_model(nombre, output_dir=str(destino))
    print("Modelo de voz listo.", flush=True)
    return destino


def _modelo():
    from faster_whisper import WhisperModel

    d = ruta_modelo()
    if not modelo_disponible():
        raise ModeloNoDisponible("Falta el modelo de voz. Ejecuta «python tasks.py datos-voz».")
    with _lock:
        m = _modelos.get(str(d))
        if m is None:
            m = WhisperModel(str(d), device="cpu", compute_type="int8")
            _modelos[str(d)] = m
        return m


FRECUENCIA = 16000


def cargar_audio(path: Path):
    """Audio mono a 16 kHz en float32.

    Se decodifica aquí (WAV con `wave`; el resto con PyAV) porque faster-whisper 1.2.1 llama a `av.open`
    con un parámetro que PyAV 19 ya no admite.
    """
    import wave

    import numpy as np

    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as w:
                canales, ancho, frecuencia, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
                bruto = w.readframes(n)
            if ancho == 2:
                datos = np.frombuffer(bruto, dtype="<i2").astype(np.float32) / 32768.0
                if canales > 1:
                    datos = datos.reshape(-1, canales).mean(axis=1)
                if frecuencia != FRECUENCIA:
                    from math import gcd

                    from scipy.signal import resample_poly

                    g = gcd(FRECUENCIA, frecuencia)
                    datos = resample_poly(datos, FRECUENCIA // g, frecuencia // g).astype(np.float32)
                return datos
        except wave.Error:
            pass
    import av

    trozos = []
    with av.open(str(path)) as cont:
        remuestreo = av.AudioResampler(format="s16", layout="mono", rate=FRECUENCIA)
        for marco in cont.decode(audio=0):
            for r in remuestreo.resample(marco):
                trozos.append(r.to_ndarray().reshape(-1))
        for r in remuestreo.resample(None):
            trozos.append(r.to_ndarray().reshape(-1))
    if not trozos:
        return np.zeros(0, dtype=np.float32)
    return (np.concatenate(trozos).astype(np.float32) / 32768.0)


def vocabulario(session) -> str:
    """`initial_prompt` con los nombres del catálogo: Whisper escribe bien «Pittacum», «Terras Gauda» o «Moët»."""
    from sqlalchemy import select

    from ..models import Bodega
    from ..orders.parser import SINONIMOS

    bodegas = [b.nombre for b in session.scalars(select(Bodega).where(Bodega.activo.is_(True)).order_by(Bodega.orden))]
    productos = sorted({k for k in SINONIMOS if " " in k})
    productos = [" ".join(w if w in {"de"} else w.capitalize() for w in k.split()) for k in productos] + ["Moët"]
    return (
        "Llamada de un cliente de hostelería para pedir cajas de vino a 3Barricas. Ponme lo de siempre. Vinos: "
        + ", ".join(bodegas + productos) + "."
    )


def transcribir(path: Path, prompt: str | None = None) -> tuple[str, list[dict], float]:
    """(texto, segmentos [{inicio, fin, texto}], duración en segundos)."""
    modelo = _modelo()
    audio = cargar_audio(Path(path))
    with _lock:
        segmentos, info = modelo.transcribe(audio, language="es", vad_filter=True, beam_size=5, initial_prompt=prompt)
        segs = [{"inicio": round(s.start, 2), "fin": round(s.end, 2), "texto": s.text.strip()} for s in segmentos]
    texto = " ".join(s["texto"] for s in segs).strip()
    return texto, segs, float(getattr(info, "duration", 0.0) or 0.0)
