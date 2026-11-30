"""v3 · Pedidos por llamada (12): lista, subida, detalle, aviso de grabación, retención y webhook local."""

from __future__ import annotations

import hmac
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import auth, config
from ..calls import demo, pipeline, transcribe
from ..db import get_session
from ..models import Llamada, MensajeEntrante, Usuario
from .templating import render

router = APIRouter()

TEXTO_LOCUCION = "Esta llamada puede ser grabada para gestionar su pedido. Puede consultar nuestra política de privacidad en 3barricas.es."
HOSTS_LOCALES = {"127.0.0.1", "::1", "localhost", "testclient"}


def _llamada(session: Session, lid: int) -> Llamada:
    ll = session.get(Llamada, lid)
    if ll is None:
        raise HTTPException(404)
    return ll


@router.get("/llamadas")
def lista(request: Request, user: Usuario = Depends(auth.require_route("/llamadas")), session: Session = Depends(get_session)):
    llamadas = session.scalars(select(Llamada).order_by(Llamada.recibida_en.desc(), Llamada.id.desc()).limit(200)).all()
    return render(
        request,
        "interno/llamadas.html",
        llamadas=llamadas,
        puede=auth.can_write(user, "/llamadas"),
        modelo=transcribe.modelo_disponible(),
        modelo_nombre=config.settings.whisper_model,
        demo=demo.LLAMADAS,
        mensaje_ok=request.query_params.get("ok"),
        mensaje_error=request.query_params.get("error"),
    )


@router.post("/llamadas/demo")
def cargar_demo(user: Usuario = Depends(auth.require_route("/llamadas")), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/llamadas")
    n = len(demo.cargar_demo(session, user.usuario))
    session.commit()
    return RedirectResponse(f"/llamadas?ok=Procesadas {n} llamadas de demostración", status_code=303)


@router.get("/llamadas/subir")
def subir_form(request: Request, user: Usuario = Depends(auth.require_route("/llamadas/subir"))):
    return render(request, "interno/llamadas_subir.html", modelo=transcribe.modelo_disponible(), max_mb=pipeline.MAX_BYTES // (1024 * 1024))


@router.post("/llamadas/subir")
async def subir(
    request: Request,
    audio: UploadFile = File(...),
    telefono: str = Form(""),
    user: Usuario = Depends(auth.require_route("/llamadas/subir")),
    session: Session = Depends(get_session),
):
    datos = await audio.read(pipeline.MAX_BYTES + 1)
    ll, nueva = pipeline.registrar(session, datos, audio.filename or "llamada.wav", "subida", telefono.strip() or None)
    if nueva or ll.estado in {"nueva", "error"}:
        pipeline.procesar(session, ll)
    session.commit()
    return RedirectResponse(f"/llamadas/{ll.id}", status_code=303)


@router.get("/llamadas/aviso")
def aviso(request: Request, user: Usuario = Depends(auth.require_route("/llamadas/aviso"))):
    return render(request, "interno/llamadas_aviso.html", texto=TEXTO_LOCUCION, retencion=config.settings.retencion_audio_dias)


@router.get("/llamadas/retencion")
def retencion(request: Request, user: Usuario = Depends(auth.require_route("/llamadas/retencion")), session: Session = Depends(get_session)):
    return render(
        request,
        "interno/llamadas_retencion.html",
        vencidas=pipeline.vencidas(session),
        dias=config.settings.retencion_audio_dias,
        puede=auth.can_write(user, "/llamadas/retencion"),
        mensaje_ok=request.query_params.get("ok"),
        mensaje_error=request.query_params.get("error"),
    )


@router.post("/llamadas/retencion")
def eliminar_vencidos(confirmo: str = Form(""), user: Usuario = Depends(auth.require_route("/llamadas/retencion")), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/llamadas/retencion")
    if confirmo != "si":
        return RedirectResponse("/llamadas/retencion?error=Marca la casilla para confirmar", status_code=303)
    n = pipeline.eliminar_audios_vencidos(session, user.usuario)
    session.commit()
    return RedirectResponse(f"/llamadas/retencion?ok=Eliminados {n} audios vencidos (las transcripciones se conservan)", status_code=303)


@router.get("/llamadas/{lid:int}")
def detalle(lid: int, request: Request, user: Usuario = Depends(auth.require_route("/llamadas")), session: Session = Depends(get_session)):
    ll = _llamada(session, lid)
    m = session.get(MensajeEntrante, ll.mensaje_id) if ll.mensaje_id else None
    interp = (m.interpretacion_json or {}) if m else {}
    return render(request, "interno/llamada.html", ll=ll, m=m, interp=interp, segmentos=pipeline.resaltar(ll, interp))


@router.get("/llamadas/{lid:int}/audio")
def audio(lid: int, user: Usuario = Depends(auth.require_roles("administracion", "gerencia")), session: Session = Depends(get_session)):
    ll = _llamada(session, lid)
    p = Path(ll.fichero) if ll.fichero else None
    if p is None or not p.exists():
        raise HTTPException(404, "Audio no disponible.")
    tipos = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".ogg": "audio/ogg"}
    return FileResponse(p, media_type=tipos.get(p.suffix.lower(), "application/octet-stream"))


@router.post("/api/llamadas/webhook")
async def webhook(
    request: Request,
    audio: UploadFile = File(...),
    telefono: str = Form(""),
    fecha: str = Form(""),
    x_token: str = Header(""),
    session: Session = Depends(get_session),
):
    """Solo en 127.0.0.1 y con `X-Token` = `BARRICAS_WEBHOOK_TOKEN`. Exponerlo a internet queda fuera del prototipo."""
    host = request.client.host if request.client else ""
    if host not in HOSTS_LOCALES:
        raise HTTPException(403, "El webhook solo acepta peticiones locales.")
    esperado = config.settings.webhook_token
    if not esperado:
        raise HTTPException(403, "Webhook desactivado: define BARRICAS_WEBHOOK_TOKEN.")
    if not hmac.compare_digest(x_token or "", esperado):
        raise HTTPException(401, "Token no válido.")
    cuando = None
    if fecha:
        try:
            cuando = datetime.fromisoformat(fecha)
        except ValueError:
            raise HTTPException(422, "Fecha no válida.") from None
    datos = await audio.read(pipeline.MAX_BYTES + 1)
    ll, nueva = pipeline.registrar(session, datos, audio.filename or "llamada.wav", "webhook", telefono.strip() or None, cuando)
    if nueva or ll.estado in {"nueva", "error"}:
        pipeline.procesar(session, ll)
    session.commit()
    return JSONResponse({"ok": True, "llamada": ll.id, "estado": ll.estado, "clasificacion": ll.clasificacion})
