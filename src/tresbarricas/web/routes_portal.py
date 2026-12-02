"""M2 · Portal B2B del hostelero (/portal, rol cliente). Nunca muestra datos de otros clientes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, auth, config, utils
from ..db import get_session
from ..delivery.documents.providers import media_type_de
from ..models import Cliente, FormaPago, IncidenciaPedido, Pedido, Tarifa, Usuario, Zona
from ..notify import outbox
from ..orders import pipeline
from ..portal import service
from .routes_orders import linea_tiempo
from .templating import STATIC_DIR, render

router = APIRouter()
requiere_cliente = auth.require_route("/portal")

TIPOS_INCIDENCIA = [("falta", "Falta"), ("rotura", "Rotura"), ("articulo_equivocado", "Artículo equivocado")]


def _cliente(session: Session, user: Usuario) -> Cliente:
    c = session.get(Cliente, user.cliente_codigo) if user.cliente_codigo else None
    if c is None:
        raise HTTPException(403, "Tu usuario no está asociado a ningún establecimiento.")
    return c


def _pedido_propio(session: Session, user: Usuario, numero: str) -> Pedido:
    p = session.scalar(select(Pedido).where(Pedido.numero == numero))
    if p is None:
        raise HTTPException(404)
    if p.cliente_codigo != user.cliente_codigo:
        raise HTTPException(403, "Este pedido no pertenece a tu establecimiento.")
    return p


@router.get("/portal")
def inicio(request: Request, user: Usuario = Depends(requiere_cliente), session: Session = Depends(get_session)):
    c = _cliente(session, user)
    return render(
        request,
        "portal/inicio.html",
        cliente=c,
        proximo=service.proximo_reparto(session, c),
        corte=utils.param(session, "hora_corte_pedidos", "18:00"),
        ultimo=service.ultimo_pedido(session, c),
        pedidos=service.ultimos_pedidos(session, c),
        franjas=service.franjas_comunicadas(session, c),
        carrito=service.carrito(session, c, crear=False),
        mensaje_ok=request.query_params.get("ok"),
    )


@router.post("/portal/repetir")
def repetir(user: Usuario = Depends(requiere_cliente), session: Session = Depends(get_session)):
    c = _cliente(session, user)
    p = service.repetir_ultimo(session, c)
    if p is None:
        return RedirectResponse("/portal/catalogo", status_code=303)
    audit.log(session, user.usuario, "repetir_ultimo_pedido", f"pedido:{p.numero}")
    session.commit()
    return RedirectResponse("/portal/carrito", status_code=303)


@router.get("/portal/catalogo")
def catalogo(request: Request, user: Usuario = Depends(requiere_cliente), session: Session = Depends(get_session)):
    c = _cliente(session, user)
    return render(
        request,
        "portal/catalogo.html",
        cliente=c,
        grupos=service.catalogo_con_precios(session, c),
        tarifa=session.get(Tarifa, c.tarifa),
        mensaje_ok=request.query_params.get("ok"),
    )


@router.post("/portal/carrito/anadir")
def anadir(
    codigo: str = Form(...),
    bultos: int = Form(1),
    user: Usuario = Depends(requiere_cliente),
    session: Session = Depends(get_session),
):
    c = _cliente(session, user)
    if bultos <= 0 or bultos > 999:
        raise HTTPException(422, "Cantidad no válida.")
    service.anadir(session, c, codigo, bultos)
    session.commit()
    return RedirectResponse("/portal/catalogo?ok=Añadido al carrito", status_code=303)


@router.get("/portal/carrito")
def ver_carrito(request: Request, user: Usuario = Depends(requiere_cliente), session: Session = Depends(get_session)):
    c = _cliente(session, user)
    p = service.carrito(session, c, crear=False)
    minimo = int(utils.param_float(session, "pedido_minimo_cajas", 3))
    return render(
        request,
        "portal/carrito.html",
        cliente=c,
        p=p,
        minimo=minimo,
        fecha=service.proximo_reparto(session, c),
        corte=utils.param(session, "hora_corte_pedidos", "18:00"),
    )


@router.post("/portal/carrito")
async def actualizar_carrito(request: Request, user: Usuario = Depends(requiere_cliente), session: Session = Depends(get_session)):
    c = _cliente(session, user)
    p = service.carrito(session, c)
    form = await request.form()
    lineas = []
    for k, v in form.items():
        if k.startswith("b:"):
            try:
                lineas.append((k[2:], max(0, int(str(v) or 0))))
            except ValueError:
                raise HTTPException(422, "Cantidad no válida.") from None
    pipeline.fijar_lineas(session, p, lineas)
    accion = form.get("accion")
    if accion == "enviar":
        if not p.lineas:
            session.commit()
            return RedirectResponse("/portal/carrito", status_code=303)
        pipeline.enviar(session, p, user.usuario)
        session.commit()
        return RedirectResponse(f"/portal/pedidos/{p.numero}?ok=1", status_code=303)
    session.commit()
    return RedirectResponse("/portal/carrito", status_code=303)


def _eta(session: Session, p: Pedido) -> tuple[str, str] | None:
    """Franja de llegada del día (H7) sin exponer la posición de la furgoneta (13)."""
    from ..models import ParadaV3, PlanV3
    from ..routing_v3 import vivo

    if p.fecha_entrega != config.today():
        return None
    pv = session.scalar(select(ParadaV3).join(PlanV3, PlanV3.id == ParadaV3.plan_id)
                        .where(ParadaV3.pedido_id == p.id, PlanV3.estado.in_(["aprobado", "en_curso"])).order_by(PlanV3.id.desc()))
    if pv is None:
        return None
    try:
        return vivo.eta_cliente(session, pv.plan, pv)
    except Exception:  # noqa: BLE001 - sin hora estimada si no se puede calcular
        return None


@router.get("/portal/pedidos/{numero}")
def pedido(numero: str, request: Request, user: Usuario = Depends(requiere_cliente), session: Session = Depends(get_session)):
    p = _pedido_propio(session, user, numero)
    par, ent = service.parada_y_entrega(session, p)
    return render(
        request,
        "portal/pedido.html",
        eta=_eta(session, p),
        p=p,
        parada=par,
        entrega=ent,
        timeline=linea_tiempo(p),
        enviado=request.query_params.get("ok") == "1",
    )


@router.get("/portal/pedidos/{numero}/albaran.pdf")
def albaran_pdf(numero: str, user: Usuario = Depends(requiere_cliente), session: Session = Depends(get_session)):
    p = _pedido_propio(session, user, numero)
    _par, ent = service.parada_y_entrega(session, p)
    if ent is None:
        raise HTTPException(404, "El albarán digital estará disponible cuando se entregue el pedido.")
    from ..delivery import epod

    path = epod.ruta_pdf(ent)
    if not path.exists():
        epod.generar_pdf(session, ent)
    return FileResponse(path, media_type="application/pdf", filename=path.name)


@router.get("/portal/incidencia")
def incidencia_form(request: Request, numero: str = "", user: Usuario = Depends(requiere_cliente), session: Session = Depends(get_session)):
    c = _cliente(session, user)
    entregados = session.scalars(
        select(Pedido)
        .where(Pedido.cliente_codigo == c.codigo, Pedido.estado.in_(["ENTREGADO", "ENTREGADO_CON_INCIDENCIA"]))
        .order_by(Pedido.creado_en.desc())
        .limit(10)
    ).all()
    return render(request, "portal/incidencia.html", pedidos=entregados, tipos=TIPOS_INCIDENCIA, sel=numero)


@router.post("/portal/incidencia")
async def incidencia(
    request: Request,
    numero: str = Form(...),
    tipo: str = Form(...),
    nota: str = Form(""),
    foto: UploadFile | None = File(None),
    user: Usuario = Depends(requiere_cliente),
    session: Session = Depends(get_session),
):
    p = _pedido_propio(session, user, numero)
    if p.estado not in {"ENTREGADO", "ENTREGADO_CON_INCIDENCIA"}:
        raise HTTPException(409, "Solo se pueden abrir incidencias sobre pedidos entregados.")
    if tipo not in dict(TIPOS_INCIDENCIA):
        raise HTTPException(422, "Tipo de incidencia no válido.")
    texto = f"Incidencia del cliente ({dict(TIPOS_INCIDENCIA)[tipo]}): {nota.strip()}".strip()
    if foto is not None and foto.filename:
        data = await foto.read()
        if len(data) > 10 * 1024 * 1024 or media_type_de(data) is None:
            raise HTTPException(422, "La foto debe ser PNG, JPG o WebP de menos de 10 MB.")
        carpeta = config.settings.uploads_dir / "incidencias"
        carpeta.mkdir(parents=True, exist_ok=True)
        ruta = carpeta / f"{p.numero}_{len(list(carpeta.glob(p.numero + '*'))) + 1}.img"
        ruta.write_bytes(data)
        texto += f" · foto: {ruta.name}"
    inc = IncidenciaPedido(pedido_id=p.id, regla="CLI", severidad="aviso", mensaje=texto, estado="abierta")
    session.add(inc)
    session.flush()
    audit.log(session, user.usuario, "abrir_incidencia_cliente", f"pedido:{p.numero}", tipo=tipo, incidencia=inc.id)
    outbox.notificar(session, p.cliente_codigo, "incidencia", relacion=f"pedido:{p.id}", usuario=user.usuario, numero=p.numero)
    session.commit()
    return render(request, "portal/incidencia_ok.html", p=p)


@router.get("/portal/datos")
def datos(request: Request, user: Usuario = Depends(requiere_cliente), session: Session = Depends(get_session)):
    c = _cliente(session, user)
    from ..logistics import zones

    dias = sorted(zones.dias_cliente(session, c))
    return render(
        request,
        "portal/datos.html",
        cliente=c,
        zona=session.get(Zona, c.zona_codigo),
        dias=" y ".join(utils.DIAS[d] for d in dias),
        tarifa=session.get(Tarifa, c.tarifa),
        forma_pago=session.get(FormaPago, c.forma_pago),
        mensaje_ok=request.query_params.get("ok"),
    )


@router.post("/portal/datos")
def guardar_datos(acepta_avisos: str = Form(""), user: Usuario = Depends(requiere_cliente), session: Session = Depends(get_session)):
    c = _cliente(session, user)
    c.acepta_avisos = bool(acepta_avisos)
    audit.log(session, user.usuario, "cambiar_consentimiento_avisos", f"cliente:{c.codigo}", acepta_avisos=c.acepta_avisos)
    session.commit()
    return RedirectResponse("/portal/datos?ok=Preferencia guardada", status_code=303)


@router.get("/portal/manifest.webmanifest")
def manifest_portal():
    data = {
        "name": "3Barricas · Mi portal",
        "short_name": "3Barricas",
        "start_url": "/portal",
        "scope": "/portal",
        "display": "standalone",
        "background_color": "#fafaf7",
        "theme_color": "#6b1e2e",
        "lang": "es-ES",
        "icons": [{"src": "/static/icono.svg", "sizes": "any", "type": "image/svg+xml"}],
    }
    import json

    return Response(json.dumps(data, ensure_ascii=False), media_type="application/manifest+json")


@router.get("/sw.js")
def service_worker():
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript", headers={"Service-Worker-Allowed": "/"})
