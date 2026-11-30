"""M1 · Web pública (sin login). Sin precios, sin cookies de analítica, sin JavaScript obligatorio."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import PlainTextResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import Articulo, Bodega
from ..web_public import content
from ..web_public.images import imagen_producto
from .templating import render

router = APIRouter()

EDAD_COOKIE = "edad_ok"
EDAD_MAX_AGE = 30 * 24 * 3600


def _edad_ok(request: Request) -> bool:
    return request.cookies.get(EDAD_COOKIE) == "1"


def _page(request: Request, name: str, titulo: str, descripcion: str, status_code: int = 200, **ctx):
    return render(
        request,
        name,
        status_code=status_code,
        seo_title=titulo,
        seo_description=descripcion,
        edad_ok=_edad_ok(request),
        edad_rechazada=request.cookies.get(EDAD_COOKIE) == "0",
        empresa=content.EMPRESA,
        json_ld=content.json_ld(str(request.base_url)),
        **ctx,
    )


@router.post("/edad")
def edad(respuesta: str = Form(...), volver: str = Form("/")):
    destino = volver if volver.startswith("/") and not volver.startswith("//") else "/"
    resp = RedirectResponse(destino, status_code=303)
    if respuesta == "si":
        resp.set_cookie(EDAD_COOKIE, "1", max_age=EDAD_MAX_AGE, httponly=True, samesite="lax")
    else:
        resp.set_cookie(EDAD_COOKIE, "0", httponly=True, samesite="lax")
    return resp


@router.get("/")
def home(request: Request, session: Session = Depends(get_session)):
    return _page(
        request,
        "public/home.html",
        "3BARRICAS · Distribuidor de vino y champagne para hostelería en Madrid",
        "Grandes bodegas servidas en tu local en toda la Comunidad de Madrid. Distribuidor de vino y champagne "
        "para hostelería desde Algete. Pide antes de las 18:00.",
        bodegas=content.bodegas(session),
        zonas=content.zonas_servidas(session),
    )


@router.get("/bodegas")
def bodegas(request: Request, session: Session = Depends(get_session)):
    return _page(
        request,
        "public/bodegas.html",
        "Bodegas que distribuimos en Madrid · 3BARRICAS",
        "Protos, Terras Gauda, Pittacum, Moët & Chandon y más bodegas para hostelería en la Comunidad de Madrid.",
        bodegas=content.bodegas(session),
    )


@router.get("/bodegas/{clave}")
def bodega(clave: str, request: Request, session: Session = Depends(get_session)):
    b = content.buscar_bodega(session, clave)
    if b is None:
        raise HTTPException(404)
    return _page(
        request,
        "public/bodega.html",
        f"{b.nombre} ({b.origen}) para hostelería en Madrid · 3BARRICAS",
        f"{b.nombre}: {b.descripcion_corta}. Referencias disponibles para bares, restaurantes y hoteles de Madrid.",
        bodega=b,
        canonical=f"/bodegas/{b.codigo.lower()}",
        articulos=content.articulos(session, bodega=b.codigo),
    )


@router.get("/catalogo")
def catalogo(request: Request, bodega: str = "", tipo: str = "", session: Session = Depends(get_session)):
    return _page(
        request,
        "public/catalogo.html",
        "Catálogo de vinos para hostelería · 3BARRICAS",
        "Catálogo de vinos tintos, blancos, generosos y champagne para hostelería en Madrid. Solicita tu tarifa.",
        articulos=content.articulos(session, bodega=bodega or None, tipo=tipo or None),
        bodegas=content.bodegas(session),
        tipos=content.TIPOS_VINO,
        f_bodega=bodega,
        f_tipo=tipo,
    )


@router.get("/hazte-cliente")
def hazte_cliente_form(request: Request):
    return _page(
        request,
        "public/hazte_cliente.html",
        "Hazte cliente · 3BARRICAS",
        "Solicita el alta como cliente de 3BARRICAS y recibe tu tarifa para hostelería en Madrid.",
        tipos=content.TIPOS_LOCAL,
        datos={},
    )


@router.post("/hazte-cliente")
def hazte_cliente(
    request: Request,
    nombre_local: str = Form(""),
    tipo: str = Form(""),
    contacto: str = Form(""),
    telefono: str = Form(""),
    email: str = Form(""),
    direccion: str = Form(""),
    municipio: str = Form(""),
    mensaje: str = Form(""),
    acepta_privacidad: str = Form(""),
    session: Session = Depends(get_session),
):
    datos = {
        "nombre_local": nombre_local,
        "tipo": tipo,
        "contacto": contacto,
        "telefono": telefono,
        "email": email,
        "direccion": direccion,
        "municipio": municipio,
        "mensaje": mensaje,
    }
    errores = []
    obligatorios = ["nombre_local", "tipo", "contacto", "telefono", "email", "direccion", "municipio"]
    if any(not (datos[k] or "").strip() for k in obligatorios):
        errores.append("Completa todos los campos obligatorios.")
    if tipo and tipo not in dict(content.TIPOS_LOCAL):
        errores.append("Tipo de local no válido.")
    if not acepta_privacidad:
        errores.append("Debes aceptar la política de privacidad.")
    if errores:
        return _page(
            request,
            "public/hazte_cliente.html",
            "Hazte cliente · 3BARRICAS",
            "Solicita el alta como cliente de 3BARRICAS.",
            status_code=422,
            tipos=content.TIPOS_LOCAL,
            datos=datos,
            errores=errores,
        )
    content.crear_alta(session, datos)
    session.commit()
    return _page(
        request,
        "public/gracias.html",
        "Solicitud recibida · 3BARRICAS",
        "Hemos recibido tu solicitud de alta.",
    )


@router.get("/contacto")
def contacto(request: Request):
    return _page(
        request,
        "public/contacto.html",
        "Contacto · 3BARRICAS · Algete (Madrid)",
        "Contacta con 3BARRICAS: C/ Rafael Pillado Mourelle 6, 28110 Algete (Madrid). Tel. 91 628 74 84.",
    )


LEGALES = {
    "privacidad": ("Política de privacidad", "public/legal_privacidad.html"),
    "aviso-legal": ("Aviso legal", "public/legal_aviso.html"),
    "cookies": ("Política de cookies", "public/legal_cookies.html"),
}


def _legal(clave: str):
    titulo, plantilla = LEGALES[clave]

    def view(request: Request):
        return _page(request, plantilla, f"{titulo} · 3BARRICAS", f"{titulo} de 3BARRICAS, S.A.", titulo_legal=titulo)

    return view


for _clave in LEGALES:
    router.add_api_route(f"/{_clave}", _legal(_clave), methods=["GET"])


@router.get("/robots.txt", response_class=PlainTextResponse)
def robots(request: Request):
    base = str(request.base_url).rstrip("/")
    lineas = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /portal",
        "Disallow: /conductor",
        "Disallow: /login",
        "Disallow: /inicio",
        f"Sitemap: {base}/sitemap.xml",
    ]
    return "\n".join(lineas) + "\n"


@router.get("/sitemap.xml")
def sitemap(request: Request, session: Session = Depends(get_session)):
    base = str(request.base_url).rstrip("/")
    items = "".join(f"<url><loc>{base}{u}</loc></url>" for u in content.sitemap_urls(session))
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>'
    )
    return Response(xml, media_type="application/xml")


@router.get("/img/productos/{codigo}.webp")
def img_producto(codigo: str, session: Session = Depends(get_session)):
    art = session.get(Articulo, codigo)
    if art is None:
        raise HTTPException(404)
    b = session.get(Bodega, art.bodega_codigo)
    data = imagen_producto(art.codigo, b.nombre if b else "", art.denominacion, art.tipo)
    return Response(data, media_type="image/webp", headers={"Cache-Control": "public, max-age=86400"})
