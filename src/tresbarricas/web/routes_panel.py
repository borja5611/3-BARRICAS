"""Armazón del panel v4: buscador global (3.4), copias de seguridad (10.8) y secciones nuevas del menú."""

from __future__ import annotations

import unicodedata

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, auth, config, copias
from ..db import get_session
from ..models import Cliente, Pedido, Usuario, Zona
from . import permisos
from .templating import render

router = APIRouter()

MAX_POR_GRUPO = 8


def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes (unicodedata), para buscar «Andalucia» y encontrar «Andalucía»."""
    t = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


ACCIONES = [
    ("Nuevo pedido", "/pedidos?nuevo=1", "/pedidos", ("administracion", "gerencia", "almacen")),
    ("Subir llamada", "/llamadas/subir", "/llamadas/subir", ("administracion",)),
    ("Generar plan de mañana", "/rutas/planificar?generar=1", "/rutas/planificar", ("almacen",)),
    ("Abrir replay de hoy", "/rutas/mapa", "/rutas/mapa", ("almacen", "gerencia")),
]


def buscar(session: Session, rol: str, q: str) -> dict:
    nq = normalizar(q.strip())
    grupos = []
    if permisos.puede(rol, "/clientes-360") or permisos.puede(rol, "/pedidos"):
        zonas = {z.codigo: z.nombre for z in session.scalars(select(Zona))}
        destino_ficha = permisos.puede(rol, "/clientes-360")
        res = []
        for c in session.scalars(select(Cliente).order_by(Cliente.codigo)):
            municipio = zonas.get(c.zona_codigo, "")
            if nq in normalizar(f"{c.codigo} {c.nombre} {municipio}"):
                url = f"/clientes-360/{c.codigo}" if destino_ficha else f"/pedidos?cliente={c.codigo}"
                res.append({"texto": f"{c.codigo} · {c.nombre}", "detalle": municipio, "url": url})
                if len(res) >= MAX_POR_GRUPO:
                    break
        grupos.append({"titulo": "Clientes", "resultados": res})
    if permisos.puede(rol, "/pedidos"):
        nombres = {c.codigo: c.nombre for c in session.scalars(select(Cliente))}
        res = []
        for p in session.scalars(select(Pedido).where(Pedido.estado != "BORRADOR").order_by(Pedido.id.desc()).limit(4000)):
            nombre = nombres.get(p.cliente_codigo, p.cliente_codigo)
            if nq in normalizar(f"{p.numero} {p.cliente_codigo} {nombre}"):
                fecha = p.fecha_entrega.strftime("%d/%m/%Y") if p.fecha_entrega else ""
                res.append({"texto": f"{p.numero} · {nombre}", "detalle": f"Entrega {fecha} · {p.estado.replace('_', ' ').lower()}", "url": f"/pedidos/{p.numero}"})
                if len(res) >= MAX_POR_GRUPO:
                    break
        grupos.append({"titulo": "Pedidos", "resultados": res})
    paginas = []
    for _g, items in permisos.menu(rol):
        for s in items:
            if nq in normalizar(f"{s.nombre} {s.grupo} {s.url}"):
                paginas.append({"texto": s.nombre, "detalle": s.grupo, "url": s.url})
    grupos.append({"titulo": "Páginas", "resultados": paginas[:MAX_POR_GRUPO]})
    acciones = [
        {"texto": t, "detalle": "Acción", "url": u}
        for t, u, base, roles in ACCIONES
        if rol in roles and permisos.puede(rol, base) and nq in normalizar(t)
    ]
    grupos.append({"titulo": "Acciones", "resultados": acciones[:MAX_POR_GRUPO]})
    return {"q": q, "grupos": grupos}


@router.get("/api/buscar")
def api_buscar(q: str = "", user: Usuario = Depends(auth.require_route_api("/api/buscar")), session: Session = Depends(get_session)):
    if len(q.strip()) < 2:
        return JSONResponse({"q": q, "grupos": [], "error": "Escribe al menos 2 caracteres."})
    return JSONResponse(buscar(session, user.rol, q))


# ---------------------------------------------------------------------------
# Copias de seguridad (10.8): lista, «Hacer copia ahora» e instrucción de restauración manual
# ---------------------------------------------------------------------------


@router.get("/ajustes/copias")
def ajustes_copias(request: Request, user: Usuario = Depends(auth.require_route("/ajustes/copias"))):
    lista = copias.listar()
    return render(request, "interno/ajustes_copias.html", copias=lista, tamano=copias.tamano_legible,
                  base=copias.ruta_de_url(config.settings.db_url), dir_copias=copias.dir_copias(),
                  mensaje_ok=request.query_params.get("ok"))


@router.post("/ajustes/copias")
def hacer_copia(request: Request, user: Usuario = Depends(auth.require_route("/ajustes/copias")), session: Session = Depends(get_session)):
    destino = copias.copia_base("manual", copias.ruta_de_url(config.settings.db_url), motor=True)
    audit.log(session, user.usuario, "copia_seguridad", str(destino.name if destino else "sin_base"))
    session.commit()
    return RedirectResponse("/ajustes/copias?ok=Copia hecha", status_code=303)


# ---------------------------------------------------------------------------
# Secciones del menú que se completan en fases posteriores
# ---------------------------------------------------------------------------


def _pendiente(request: Request, url: str, fase: str):
    sec = permisos.seccion(url)
    return render(request, "interno/pendiente.html", nombre=sec.nombre if sec else url, fase=fase)


_PENDIENTES = {
    "/rutas/vivo": "H7",
    "/almacen/carga": "H8",
    "/ajustes/usuarios": "H2",
    "/ajustes/acceso": "H3",
    "/ajustes/flota": "H8",
    "/cuenta/seguridad": "H2",
    "/rutas/replay": "H4",
    "/rutas/cierre": "H6",
}


def _registrar_pendiente(url: str, fase: str) -> None:
    def vista(request: Request, user: Usuario = Depends(auth.require_seccion(url))):
        return _pendiente(request, url, fase)

    router.add_api_route(url, vista, methods=["GET"], name=f"pendiente_{url}")


for _url, _fase in _PENDIENTES.items():
    _registrar_pendiente(_url, _fase)


@router.get("/rutas/planificar")
def planificar(request: Request, fecha: str = "", user: Usuario = Depends(auth.require_route("/rutas/planificar")), session: Session = Depends(get_session)):
    """Hasta H8, el planificador es el organizador del día de la v3."""
    from .routes_v3_organizar import manana

    return manana(request, fecha, user, session)


__all__ = ["router", "buscar", "normalizar", "_pendiente", "Form"]
