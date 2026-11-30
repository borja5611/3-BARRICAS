"""Albaranes en papel: lista, subida, revisión en dos columnas, muestreo y exportación."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, auth, config, utils
from ..db import get_session
from ..delivery.documents import export, pipeline, providers
from ..models import CATEGORIAS_INCIDENCIA, DOCUMENTO_ESTADOS, Correccion, Documento, Incidencia, RegistroActividad, Usuario
from .templating import render

router = APIRouter()


def _doc(session: Session, doc_id: int) -> Documento:
    doc = session.get(Documento, doc_id)
    if doc is None:
        raise HTTPException(404)
    return doc


@router.get("/documentos")
def lista(
    request: Request,
    estado: str = "",
    categoria: str = "",
    pagina: int = 1,
    user: Usuario = Depends(auth.require_route("/documentos")),
    session: Session = Depends(get_session),
):
    q = select(Documento).order_by(Documento.id)
    if estado:
        q = q.where(Documento.estado == estado)
    if categoria:
        q = q.where(Documento.id.in_(select(Incidencia.documento_id).where(Incidencia.categoria == categoria)))
    total = session.scalar(select(func.count()).select_from(q.subquery()))
    pagina = max(1, pagina)
    docs = session.scalars(q.offset((pagina - 1) * utils.PAGE_SIZE).limit(utils.PAGE_SIZE)).all()
    resumen = dict(session.execute(select(Documento.estado, func.count()).group_by(Documento.estado)).all())
    return render(
        request,
        "interno/documentos.html",
        docs=docs,
        total=total,
        pagina=pagina,
        paginas=max(1, -(-total // utils.PAGE_SIZE)),
        estados=DOCUMENTO_ESTADOS,
        categorias=CATEGORIAS_INCIDENCIA,
        f_estado=estado,
        f_categoria=categoria,
        resumen=resumen,
        puede_escribir=auth.can_write(user, "/documentos"),
        numero=pipeline.numero_albaran,
        nombre=pipeline.nombre_documento,
        mensaje_ok=request.query_params.get("ok"),
    )


@router.post("/documentos/demo")
def cargar_demo(
    request: Request,
    user: Usuario = Depends(auth.require_route("/documentos")),
    session: Session = Depends(get_session),
):
    auth.ensure_write(user, "/documentos")
    if not (config.settings.albaranes_demo_dir / "ALB-0001.png").exists():
        from ..delivery.documents import synthetic

        synthetic.generar(config.settings.albaranes_demo_dir)
    docs = pipeline.cargar_demo(session, user.usuario)
    session.commit()
    validados = sum(1 for d in docs if d.estado in {"VALIDADO_AUTOMATICO", "EN_MUESTREO"})
    msg = f"Cargados {len(docs)} albaranes: {validados} validados sin intervención y {len(docs) - validados} a revisión."
    return RedirectResponse(f"/documentos?ok={msg}", status_code=303)


@router.get("/documentos/subir")
def subir_form(request: Request, user: Usuario = Depends(auth.require_route("/documentos/subir"))):
    return render(
        request,
        "interno/documentos_subir.html",
        aviso_anon=providers.AVISO_ANONIMIZACION,
        proveedor_defecto=config.settings.ai_provider,
        puede_escribir=auth.can_write(user, "/documentos/subir"),
    )


@router.post("/documentos/subir")
async def subir(
    request: Request,
    ficheros: list[UploadFile] = File(...),
    proveedor: str = Form("mock"),
    anonimizado: str = Form(""),
    user: Usuario = Depends(auth.require_route("/documentos/subir")),
    session: Session = Depends(get_session),
):
    auth.ensure_write(user, "/documentos/subir")
    proveedor = proveedor if proveedor in {"mock", "anthropic"} else "mock"
    if proveedor == "anthropic" and not anonimizado:
        return render(
            request,
            "interno/documentos_subir.html",
            status_code=422,
            aviso_anon=providers.AVISO_ANONIMIZACION,
            proveedor_defecto=proveedor,
            puede_escribir=True,
            mensaje_error="Marca «Confirmo que el documento está anonimizado» para usar el proveedor anthropic.",
        )
    errores, procesados = [], []
    for f in ficheros:
        data = await f.read()
        if len(data) > pipeline.MAX_BYTES:
            errores.append(f"{f.filename}: supera 10 MB")
            continue
        if providers.media_type_de(data) is None:
            errores.append(f"{f.filename}: formato no admitido (PNG, JPG, JPEG o WebP)")
            continue
        try:
            doc, _ = pipeline.procesar(session, data, f.filename or "documento", usuario=user.usuario, proveedor=proveedor)
        except providers.ExtractionError as exc:
            errores.append(f"{f.filename}: {exc}")
            continue
        procesados.append(doc)
    session.commit()
    if len(procesados) == 1 and not errores:
        return RedirectResponse(f"/documentos/{procesados[0].id}", status_code=303)
    msg = f"Procesados {len(procesados)} documentos."
    if errores:
        return render(
            request,
            "interno/documentos_subir.html",
            status_code=422 if not procesados else 200,
            aviso_anon=providers.AVISO_ANONIMIZACION,
            proveedor_defecto=proveedor,
            puede_escribir=True,
            mensaje_ok=msg if procesados else None,
            mensaje_error=" · ".join(errores),
        )
    return RedirectResponse(f"/documentos?ok={msg}", status_code=303)


def _conf_clase(conf: dict, path: str) -> str:
    c = conf.get(path)
    if c is None:
        return ""
    if c >= 0.9:
        return "conf-alta"
    if c >= config.settings.confidence_threshold:
        return "conf-media"
    return "conf-baja"


@router.get("/documentos/{doc_id}")
def detalle(
    doc_id: int,
    request: Request,
    user: Usuario = Depends(auth.require_route("/documentos")),
    session: Session = Depends(get_session),
):
    doc = _doc(session, doc_id)
    return _render_detalle(request, session, doc, user)


def _render_detalle(request: Request, session: Session, doc: Documento, user: Usuario, **extra):
    data = doc.normalizado_json or {}
    conf = (data.get("confianza") or {})
    grupos: dict[str, list[Incidencia]] = {}
    for inc in doc.incidencias:
        grupos.setdefault(inc.categoria, []).append(inc)
    historial = session.scalars(
        select(RegistroActividad).where(RegistroActividad.objeto == f"documento:{doc.id}").order_by(RegistroActividad.id)
    ).all()
    correcciones = session.scalars(select(Correccion).where(Correccion.documento_id == doc.id).order_by(Correccion.id)).all()
    return render(
        request,
        "interno/documento.html",
        doc=doc,
        data=data,
        conf=conf,
        conf_clase=lambda p: _conf_clase(conf, p),
        grupos=grupos,
        categorias=CATEGORIAS_INCIDENCIA,
        historial=historial,
        correcciones=correcciones,
        bloqueantes=pipeline.bloqueantes_abiertas(doc),
        puede_escribir=auth.can_write(user, "/documentos") and doc.estado in {"PENDIENTE_REVISION", "EN_MUESTREO"},
        numero=pipeline.numero_albaran(doc),
        nombre=pipeline.nombre_documento(doc),
        **extra,
    )


@router.get("/documentos/{doc_id}/imagen")
def imagen(doc_id: int, user: Usuario = Depends(auth.require_route("/documentos")), session: Session = Depends(get_session)):
    doc = _doc(session, doc_id)
    path = Path(doc.fichero)
    if not path.is_file():
        raise HTTPException(404, "La imagen ya no está disponible.")
    data = path.read_bytes()
    return Response(data, media_type=providers.media_type_de(data) or "application/octet-stream")


@router.post("/documentos/{doc_id}/confirmar")
def confirmar(doc_id: int, request: Request, user: Usuario = Depends(auth.require_route("/documentos")), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/documentos")
    doc = _doc(session, doc_id)
    pipeline.confirmar(session, doc, user.usuario)
    session.commit()
    return RedirectResponse(f"/documentos/{doc.id}", status_code=303)


@router.post("/documentos/{doc_id}/corregir")
async def corregir(doc_id: int, request: Request, user: Usuario = Depends(auth.require_route("/documentos")), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/documentos")
    doc = _doc(session, doc_id)
    form = await request.form()
    cambios = {k[2:]: str(v) for k, v in form.items() if k.startswith("f:")}
    if "f:firma.presente" not in form and "firma_visible" in form:
        cambios["firma.presente"] = ""
    ok = pipeline.corregir(session, doc, cambios, user.usuario)
    session.commit()
    if ok:
        return RedirectResponse(f"/documentos/{doc.id}", status_code=303)
    return _render_detalle(
        request,
        session,
        doc,
        user,
        mensaje_error="La corrección se ha guardado, pero siguen abiertas incidencias bloqueantes."
        if session.scalar(select(func.count()).select_from(Correccion).where(Correccion.documento_id == doc.id))
        else "No has cambiado ningún campo.",
    )


@router.post("/documentos/{doc_id}/rechazar")
def rechazar(doc_id: int, motivo: str = Form(""), user: Usuario = Depends(auth.require_route("/documentos")), session: Session = Depends(get_session)):
    auth.ensure_write(user, "/documentos")
    doc = _doc(session, doc_id)
    pipeline.rechazar(session, doc, user.usuario, motivo)
    session.commit()
    return RedirectResponse(f"/documentos/{doc.id}", status_code=303)


@router.get("/muestreo")
def muestreo(request: Request, user: Usuario = Depends(auth.require_route("/muestreo")), session: Session = Depends(get_session)):
    docs = session.scalars(select(Documento).where(Documento.en_muestreo.is_(True)).order_by(Documento.id)).all()
    return render(
        request,
        "interno/muestreo.html",
        docs=docs,
        tasa=config.settings.sampling_rate,
        numero=pipeline.numero_albaran,
        nombre=pipeline.nombre_documento,
    )


@router.get("/exportacion")
def exportacion(
    request: Request,
    desde: str = "",
    hasta: str = "",
    user: Usuario = Depends(auth.require_route("/exportacion")),
    session: Session = Depends(get_session),
):
    hoy = config.today()
    d1 = date.fromisoformat(desde) if desde else hoy - timedelta(days=30)
    d2 = date.fromisoformat(hasta) if hasta else hoy + timedelta(days=7)
    cab = export.cabeceras_csv(session, d1, d2)
    n = max(0, cab.count("\n") - 1)
    return render(request, "interno/exportacion.html", desde=d1, hasta=d2, n=n, texto=export.TEXTO)


@router.get("/exportacion/{fichero}")
def exportacion_fichero(
    fichero: str,
    desde: str,
    hasta: str,
    user: Usuario = Depends(auth.require_route("/exportacion")),
    session: Session = Depends(get_session),
):
    d1, d2 = date.fromisoformat(desde), date.fromisoformat(hasta)
    if fichero == "cabeceras.csv":
        body, media = export.cabeceras_csv(session, d1, d2), "text/csv; charset=utf-8"
    elif fichero == "lineas.csv":
        body, media = export.lineas_csv(session, d1, d2), "text/csv; charset=utf-8"
    elif fichero == "entregas.json":
        body, media = export.entregas_json(session, d1, d2), "application/json"
    else:
        raise HTTPException(404)
    audit.log(session, user.usuario, "exportar", fichero, desde=desde, hasta=hasta)
    session.commit()
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{fichero}"'})


__all__ = ["router", "FileResponse"]
