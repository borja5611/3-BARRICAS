"""Pantallas internas generales: inicio, altas, datos maestros, actividad y aviso de sistemas algorítmicos."""

from __future__ import annotations

import csv
import io
from datetime import datetime, time
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from markupsafe import Markup, escape
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, auth, config, utils
from ..customers import c360
from ..db import get_session
from ..logistics import plan_dia
from ..models import (
    NodoCliente,
    AltaCliente,
    Articulo,
    Bodega,
    Cliente,
    Documento,
    Entrega,
    FormaPago,
    IncidenciaPedido,
    MensajeEntrante,
    Parametro,
    Pedido,
    RegistroActividad,
    Tarifa,
    Usuario,
    Vehiculo,
    Zona,
    ZonaDia,
)
from .templating import render

router = APIRouter()


# ---------------------------------------------------------------------------
# Inicio
# ---------------------------------------------------------------------------


def _estado_planes_v3(session: Session, fecha) -> str:
    from ..models import PlanV3

    planes_v3 = session.scalars(select(PlanV3).where(PlanV3.fecha == fecha, PlanV3.estado != "cerrado").order_by(PlanV3.ruta_codigo)).all()
    return " · ".join(f"{p.ruta_codigo} {p.estado}" for p in planes_v3)


@router.get("/inicio")
def inicio(request: Request, user: Usuario = Depends(auth.require_route("/inicio")), session: Session = Depends(get_session)):
    """Inicio de la v2/v3. En la v4 lo tapa el Centro de mando (routes_v4_inicio), que reutiliza sus tarjetas."""
    tarjetas, manana = tarjetas_inicio(session, user)
    return render(request, "interno/inicio.html", tarjetas=tarjetas, manana=manana)


def tarjetas_inicio(session: Session, user: Usuario):
    hoy = config.today()
    manana = plan_dia.manana()
    plan = plan_dia.plan_de(session, manana)
    confirmados_manana = session.scalar(
        select(func.count()).select_from(Pedido).where(Pedido.estado == "CONFIRMADO", Pedido.fecha_entrega == manana)
    )
    senales = c360.senales_todos(session)
    tarjetas = [
        {
            "titulo": "Pedidos pendientes",
            "valor": session.scalar(select(func.count()).select_from(Pedido).where(Pedido.estado == "PENDIENTE_CONFIRMACION")),
            "detalle": f"{session.scalar(select(func.count()).select_from(MensajeEntrante).where(MensajeEntrante.estado.in_(['nuevo', 'interpretado'])))} mensajes sin convertir en la bandeja",
            "href": "/pedidos/bandeja",
        },
        {
            "titulo": f"Plan de mañana ({utils.fecha_corta(manana)})",
            "valor": _estado_planes_v3(session, manana) or (plan.estado if plan else "sin calcular"),
            "detalle": f"{confirmados_manana} pedidos confirmados para ese día",
            "href": f"/rutas/manana?fecha={manana.isoformat()}",
        },
        {
            "titulo": "Entregas de hoy",
            "valor": session.scalar(
                select(func.count()).select_from(Entrega).where(Entrega.registrada_en >= datetime.combine(hoy, time.min))
            ),
            "detalle": "registradas en la app del conductor",
            "href": "/pedidos?estado=ENTREGADO",
        },
        {
            "titulo": "Albaranes en revisión",
            "valor": session.scalar(select(func.count()).select_from(Documento).where(Documento.estado == "PENDIENTE_REVISION")),
            "detalle": f"{session.scalar(select(func.count()).select_from(Documento).where(Documento.estado == 'EN_MUESTREO'))} en muestreo",
            "href": "/documentos?estado=PENDIENTE_REVISION",
        },
        {
            "titulo": "Clientes en riesgo",
            "valor": sum(1 for ss in senales.values() if any(s.tipo == "riesgo" for s in ss)),
            "detalle": f"{sum(1 for ss in senales.values() if ss)} clientes con alguna señal",
            "href": "/clientes-360?solo=senales",
        },
        {
            "titulo": "Altas nuevas",
            "valor": session.scalar(select(func.count()).select_from(AltaCliente).where(AltaCliente.estado == "nueva")),
            "detalle": "solicitudes desde la web",
            "href": "/altas",
        },
        {
            "titulo": "Incidencias de clientes",
            "valor": session.scalar(select(func.count()).select_from(IncidenciaPedido).where(IncidenciaPedido.regla == "CLI", IncidenciaPedido.estado == "abierta")),
            "detalle": "abiertas desde el portal o por llamada (proponer abono)",
            "href": "/pedidos?estado=ENTREGADO_CON_INCIDENCIA",
        },
    ]
    permitidas = {href for _, href in auth.nav_for(user.rol)}
    for t in tarjetas:
        base = t["href"].split("?")[0]
        t["enlace"] = base in permitidas or base.rsplit("/", 1)[0] in permitidas
    return tarjetas, manana


# ---------------------------------------------------------------------------
# Altas de clientes
# ---------------------------------------------------------------------------


@router.get("/altas")
def altas(request: Request, user: Usuario = Depends(auth.require_route("/altas")), session: Session = Depends(get_session)):
    lista = session.scalars(select(AltaCliente).order_by(AltaCliente.id.desc())).all()
    return render(request, "interno/altas.html", altas=lista, mensaje_ok=request.query_params.get("ok"))


@router.post("/altas/{alta_id}")
def cambiar_alta(alta_id: int, estado: str = Form(...), user: Usuario = Depends(auth.require_route("/altas")), session: Session = Depends(get_session)):
    a = session.get(AltaCliente, alta_id)
    if a is None:
        raise HTTPException(404)
    if estado not in {"contactada", "convertida", "descartada"}:
        raise HTTPException(422, "Estado no válido.")
    if a.estado in {"convertida", "descartada"}:
        raise HTTPException(409, "La solicitud ya está cerrada.")
    anterior = a.estado
    a.estado = estado
    a.asignada_a = user.usuario
    audit.log(session, user.usuario, "cambiar_estado_alta", f"alta_cliente:{a.id}", antes=anterior, despues=estado)
    session.commit()
    return RedirectResponse(f"/altas?ok=Solicitud {estado}", status_code=303)


# ---------------------------------------------------------------------------
# Datos maestros (edición según rol)
# ---------------------------------------------------------------------------

EDICION = {
    "parametros": ["gerencia"],
    "clientes": ["almacen"],
    "flota": ["almacen"],
    "dias": ["almacen"],
    "catalogo": ["administracion"],
    "tarifas": ["administracion"],
    "bodegas": ["administracion"],
}
SECCIONES = [
    ("bodegas", "Bodegas"),
    ("catalogo", "Catálogo"),
    ("clientes", "Clientes"),
    ("dias", "Zonas y días de reparto"),
    ("flota", "Flota"),
    ("tarifas", "Tarifas y formas de pago"),
    ("parametros", "Parámetros"),
]


@router.get("/maestros")
def maestros(request: Request, seccion: str = "clientes", user: Usuario = Depends(auth.require_route("/maestros")), session: Session = Depends(get_session)):
    if seccion not in dict(SECCIONES):
        seccion = "clientes"
    dias_zona: dict[str, set[int]] = {}
    for zd in session.scalars(select(ZonaDia)):
        dias_zona.setdefault(zd.zona_codigo, set()).add(zd.dia_semana)
    return render(
        request,
        "interno/maestros.html",
        seccion=seccion,
        secciones=SECCIONES,
        puede=user.rol in EDICION[seccion],
        editores={k: ", ".join(auth.ROL_NOMBRE[r] for r in v) for k, v in EDICION.items()},
        bodegas=session.scalars(select(Bodega).order_by(Bodega.orden)).all(),
        articulos=session.scalars(select(Articulo).order_by(Articulo.codigo)).all(),
        clientes=session.scalars(select(Cliente).order_by(Cliente.codigo)).all(),
        ajustes={n.cliente_codigo: n for n in session.scalars(select(NodoCliente))},
        zonas=session.scalars(select(Zona).order_by(Zona.codigo)).all(),
        dias_zona=dias_zona,
        vehiculos=session.scalars(select(Vehiculo).order_by(Vehiculo.codigo)).all(),
        tarifas=session.scalars(select(Tarifa).order_by(Tarifa.codigo)).all(),
        formas_pago=session.scalars(select(FormaPago).order_by(FormaPago.codigo)).all(),
        parametros=session.scalars(select(Parametro).order_by(Parametro.clave)).all(),
        dias_nombres=utils.DIAS[:5],
        mensaje_ok=request.query_params.get("ok"),
        mensaje_error=request.query_params.get("error"),
    )


def _obtener(session: Session, modelo, clave: str):
    obj = session.get(modelo, clave)
    if obj is None:
        raise HTTPException(404)
    return obj


def _hhmm(v: str) -> str:
    try:
        h, m = v.strip().split(":")
        if not (0 <= int(h) < 24 and 0 <= int(m) < 60):
            raise ValueError
        return f"{int(h):02d}:{int(m):02d}"
    except ValueError:
        raise HTTPException(422, f"Hora no válida: {v}") from None


def _entero(v: str, minimo: int = 0) -> int:
    try:
        n = int(v)
    except ValueError:
        raise HTTPException(422, f"Número no válido: {v}") from None
    if n < minimo:
        raise HTTPException(422, f"Valor demasiado bajo: {v}")
    return n


def _decimal(v: str) -> Decimal:
    try:
        d = Decimal(v.replace(",", "."))
    except InvalidOperation:
        raise HTTPException(422, f"Importe no válido: {v}") from None
    if d < 0:
        raise HTTPException(422, f"Valor negativo: {v}")
    return d


@router.post("/maestros/{seccion}/{clave}")
async def editar(
    seccion: str,
    clave: str,
    request: Request,
    user: Usuario = Depends(auth.require_route("/maestros")),
    session: Session = Depends(get_session),
):
    if seccion not in EDICION:
        raise HTTPException(404)
    if user.rol not in EDICION[seccion]:
        raise HTTPException(403, "Tu rol no puede editar esta tabla.")
    form = {k: str(v) for k, v in (await request.form()).items()}
    cambios: dict[str, list] = {}

    def poner(obj, campo, valor):
        antes = getattr(obj, campo)
        if str(antes) != str(valor):
            cambios[campo] = [str(antes), str(valor)]
            setattr(obj, campo, valor)

    if seccion == "parametros":
        p = _obtener(session, Parametro, clave)
        valor = form.get("valor", "").strip()
        if p.unidad == "HH:MM":
            valor = _hhmm(valor)
        elif "|" in p.unidad:  # valores cerrados (p. ej. fin_ruta = almacen|ultima_parada|punto)
            if valor not in p.unidad.split("|"):
                raise HTTPException(422, f"Valor no válido: {valor}. Opciones: {p.unidad.replace('|', ', ')}")
        elif p.unidad == "grados":  # coordenadas: vacías o con signo
            if valor:
                try:
                    valor = str(Decimal(valor.replace(",", ".")))
                except InvalidOperation:
                    raise HTTPException(422, f"Coordenada no válida: {valor}") from None
        else:
            valor = str(_decimal(valor))
        poner(p, "valor", valor)
    elif seccion == "clientes":
        c = _obtener(session, Cliente, clave)
        poner(c, "ventana_inicio", _hhmm(form["ventana_inicio"]))
        poner(c, "ventana_fin", _hhmm(form["ventana_fin"]))
        if form.get("acceso") not in {"normal", "escaleras", "peatonal"}:
            raise HTTPException(422, "Acceso no válido.")
        poner(c, "acceso", form["acceso"])
        if session.get(Tarifa, form.get("tarifa", "")) is None or session.get(FormaPago, form.get("forma_pago", "")) is None:
            raise HTTPException(422, "Tarifa o forma de pago no válida.")
        poner(c, "tarifa", form["tarifa"])
        poner(c, "forma_pago", form["forma_pago"])
        poner(c, "activo", bool(form.get("activo")))
    elif seccion == "flota":
        v = _obtener(session, Vehiculo, clave)
        poner(v, "capacidad_cajas", _entero(form["capacidad_cajas"], 1))
        poner(v, "etiqueta_dgt", form["etiqueta_dgt"].strip().upper() or v.etiqueta_dgt)
        poner(v, "jornada_inicio", _hhmm(form["jornada_inicio"]))
        poner(v, "jornada_fin", _hhmm(form["jornada_fin"]))
        poner(v, "activo", bool(form.get("activo")))
    elif seccion == "dias":
        z = _obtener(session, Zona, clave)
        nuevos = {int(k[4:]) for k in form if k.startswith("dia_") and k[4:].isdigit() and 0 <= int(k[4:]) <= 4}
        actuales = {zd.dia_semana for zd in session.scalars(select(ZonaDia).where(ZonaDia.zona_codigo == z.codigo))}
        if not nuevos:
            raise HTTPException(422, "Cada zona necesita al menos un día de reparto.")
        for d in actuales - nuevos:
            session.delete(session.get(ZonaDia, (z.codigo, d)))
        for d in nuevos - actuales:
            session.add(ZonaDia(zona_codigo=z.codigo, dia_semana=d))
        if nuevos != actuales:
            cambios["dias"] = [sorted(actuales), sorted(nuevos)]
    elif seccion == "catalogo":
        a = _obtener(session, Articulo, clave)
        poner(a, "precio_base", utils.money(_decimal(form["precio_base"])))
        poner(a, "uds_por_bulto", _entero(form["uds_por_bulto"], 1))
        poner(a, "activo", bool(form.get("activo")))
    elif seccion == "tarifas":
        t = _obtener(session, Tarifa, clave)
        d = _decimal(form["descuento_pct"])
        if d > 100:
            raise HTTPException(422, "Descuento no válido.")
        poner(t, "descuento_pct", d.quantize(Decimal("0.01")))
    elif seccion == "bodegas":
        b = _obtener(session, Bodega, clave)
        poner(b, "descripcion_corta", form.get("descripcion_corta", b.descripcion_corta).strip()[:255])
        poner(b, "activo", bool(form.get("activo")))
    if cambios:
        audit.log(session, user.usuario, "editar_maestro", f"{seccion}:{clave}", cambios=cambios)
    session.commit()
    msg = "Cambios guardados" if cambios else "Sin cambios"
    return RedirectResponse(f"/maestros?seccion={seccion}&ok={msg}", status_code=303)


# ---------------------------------------------------------------------------
# Registro de actividad
# ---------------------------------------------------------------------------


def _actividad_query(usuario: str, accion: str, desde: str = "", hasta: str = ""):
    from datetime import date as _date
    from datetime import datetime as _dt
    from datetime import time as _time

    q = select(RegistroActividad)
    if usuario:
        q = q.where(RegistroActividad.usuario == usuario)
    if accion:
        q = q.where(RegistroActividad.accion.like(f"%{accion}%"))
    try:
        if desde:
            q = q.where(RegistroActividad.fecha >= _dt.combine(_date.fromisoformat(desde), _time.min))
        if hasta:
            q = q.where(RegistroActividad.fecha <= _dt.combine(_date.fromisoformat(hasta), _time.max))
    except ValueError:
        pass
    return q


@router.get("/actividad")
def actividad(
    request: Request,
    usuario: str = "",
    accion: str = "",
    desde: str = "",
    hasta: str = "",
    pagina: int = 1,
    user: Usuario = Depends(auth.require_route("/actividad")),
    session: Session = Depends(get_session),
):
    q = _actividad_query(usuario, accion, desde, hasta)
    request.state.filtro_fechas = (desde, hasta)
    total = session.scalar(select(func.count()).select_from(q.subquery()))
    pagina = max(1, pagina)
    filas = session.scalars(q.order_by(RegistroActividad.id.desc()).offset((pagina - 1) * utils.PAGE_SIZE).limit(utils.PAGE_SIZE)).all()
    usuarios = session.scalars(select(RegistroActividad.usuario).distinct().order_by(RegistroActividad.usuario)).all()
    return render(
        request,
        "interno/actividad.html",
        filas=filas,
        total=total,
        pagina=pagina,
        paginas=max(1, -(-total // utils.PAGE_SIZE)),
        usuarios=usuarios,
        f_usuario=usuario,
        f_accion=accion,
    )


@router.get("/actividad.csv")
def actividad_csv(usuario: str = "", accion: str = "", desde: str = "", hasta: str = "", user: Usuario = Depends(auth.require_route("/actividad")), session: Session = Depends(get_session)):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["id", "fecha", "usuario", "accion", "objeto", "detalle"])
    for r in session.scalars(_actividad_query(usuario, accion, desde, hasta).order_by(RegistroActividad.id)):
        w.writerow([r.id, r.fecha.isoformat(timespec="seconds"), r.usuario, r.accion, r.objeto, r.detalle_json or ""])
    audit.log(session, user.usuario, "exportar", "actividad.csv")
    session.commit()
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="actividad.csv"'})


# ---------------------------------------------------------------------------
# Aviso de sistemas algorítmicos (todos los roles)
# ---------------------------------------------------------------------------


def _markdown_simple(texto: str) -> Markup:
    html = []
    for bloque in texto.strip().split("\n\n"):
        lineas = bloque.strip().splitlines()
        if lineas[0].startswith("# "):
            html.append(f"<h1>{escape(lineas[0][2:])}</h1>")
            lineas = lineas[1:]
        if lineas and all(l[:2].rstrip(".").isdigit() or l[:3].rstrip(".").isdigit() for l in lineas):
            html.append("<ol>" + "".join(f"<li>{escape(l.split('. ', 1)[1] if '. ' in l else l)}</li>" for l in lineas) + "</ol>")
        elif lineas:
            html.append("<p>" + "<br>".join(str(escape(l)) for l in lineas) + "</p>")
    return Markup("".join(html))


@router.get("/aviso-algoritmos")
def aviso_algoritmos(request: Request, user: Usuario = Depends(auth.require_route("/aviso-algoritmos"))):
    path = config.DOCS_DIR / "AVISO_SISTEMAS_ALGORITMICOS.md"
    texto = path.read_text(encoding="utf-8") if path.exists() else "Documento no disponible."
    plantilla = "interno/aviso.html" if user.rol in auth.OFICINA else "interno/aviso_externo.html"
    return render(request, plantilla, contenido=_markdown_simple(texto), aviso="Esta app no registra tu ubicación.")
