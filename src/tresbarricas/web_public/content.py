"""Contenido de la web pública: datos reales de la empresa, bodegas, zonas, SEO y altas."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, config, utils
from ..models import AltaCliente, Articulo, Bodega, TareaComercial, Zona, ZonaDia

# Datos públicos y reales de la empresa (regla 0.5)
EMPRESA = {
    "razon_social": "3BARRICAS, S.A.",
    "direccion": "C/ Rafael Pillado Mourelle 6, 28110 Algete (Madrid)",
    "calle": "C/ Rafael Pillado Mourelle 6",
    "cp": "28110",
    "localidad": "Algete",
    "provincia": "Madrid",
    "telefono": "91 628 74 84",
    "telefono_e164": "+34916287484",
    "email": "info@3barricas.es",
}

TIPOS_LOCAL = [
    ("bar", "Bar"),
    ("restaurante", "Restaurante"),
    ("hotel", "Hotel"),
    ("cafeteria", "Cafetería"),
    ("vinoteca", "Vinoteca"),
    ("otro", "Otro"),
]
TIPOS_VINO = [
    ("tinto", "Tinto"),
    ("blanco", "Blanco"),
    ("rosado", "Rosado"),
    ("espumoso", "Espumoso"),
    ("generoso", "Generoso"),
]


def slug(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", utils.norm_texto(texto)).strip("-")


@dataclass
class BodegaVista:
    codigo: str
    nombre: str
    origen: str
    descripcion_corta: str
    referencias: int

    @property
    def url(self) -> str:
        return f"/bodegas/{self.codigo.lower()}"


def bodegas(session: Session) -> list[BodegaVista]:
    refs = dict(
        session.execute(
            select(Articulo.bodega_codigo, func.count())
            .where(Articulo.activo.is_(True))
            .group_by(Articulo.bodega_codigo)
        ).all()
    )
    out = []
    for b in session.scalars(select(Bodega).where(Bodega.activo.is_(True)).order_by(Bodega.orden)):
        out.append(BodegaVista(b.codigo, b.nombre, b.origen, b.descripcion_corta, refs.get(b.codigo, 0)))
    return out


def buscar_bodega(session: Session, clave: str) -> Bodega | None:
    clave = clave.lower()
    for b in session.scalars(select(Bodega).where(Bodega.activo.is_(True))):
        if b.codigo.lower() == clave or slug(b.nombre) == clave:
            return b
    return None


def articulos(session: Session, bodega: str | None = None, tipo: str | None = None) -> list[Articulo]:
    q = select(Articulo).join(Bodega).where(Articulo.activo.is_(True), Bodega.activo.is_(True))
    if bodega:
        q = q.where(Articulo.bodega_codigo == bodega.upper())
    if tipo:
        q = q.where(Articulo.tipo == tipo)
    return list(session.scalars(q.order_by(Bodega.orden, Articulo.denominacion)))


def zonas_servidas(session: Session) -> list[dict]:
    dias: dict[str, list[int]] = {}
    for zd in session.scalars(select(ZonaDia).order_by(ZonaDia.dia_semana)):
        dias.setdefault(zd.zona_codigo, []).append(zd.dia_semana)
    out = []
    for z in session.scalars(select(Zona).order_by(Zona.nombre)):
        if z.codigo not in dias:
            continue
        out.append({"nombre": z.nombre, "dias": " y ".join(utils.DIAS[d] for d in dias[z.codigo])})
    return out


def json_ld(base_url: str) -> str:
    data = {
        "@context": "https://schema.org",
        "@type": "WholesaleStore",
        "name": EMPRESA["razon_social"],
        "description": "Distribuidor de vino y champagne para hostelería desde Algete",
        "url": base_url.rstrip("/") + "/",
        "telephone": EMPRESA["telefono_e164"],
        "email": EMPRESA["email"],
        "address": {
            "@type": "PostalAddress",
            "streetAddress": EMPRESA["calle"],
            "postalCode": EMPRESA["cp"],
            "addressLocality": EMPRESA["localidad"],
            "addressRegion": EMPRESA["provincia"],
            "addressCountry": "ES",
        },
        "areaServed": "Comunidad de Madrid",
    }
    return json.dumps(data, ensure_ascii=False)


def sitemap_urls(session: Session) -> list[str]:
    urls = ["/", "/bodegas", "/catalogo", "/hazte-cliente", "/contacto", "/privacidad", "/aviso-legal", "/cookies"]
    urls += [b.url for b in bodegas(session)]
    return urls


def crear_alta(session: Session, datos: dict) -> AltaCliente:
    ahora = config.now()
    alta = AltaCliente(
        fecha=ahora,
        nombre_local=datos["nombre_local"].strip(),
        tipo=datos["tipo"],
        contacto=datos["contacto"].strip(),
        telefono=datos["telefono"].strip(),
        email=datos["email"].strip(),
        direccion=datos["direccion"].strip(),
        municipio=datos["municipio"].strip(),
        mensaje=(datos.get("mensaje") or "").strip(),
        acepta_privacidad=True,
        estado="nueva",
        asignada_a="comercial",
    )
    session.add(alta)
    session.flush()
    session.add(
        TareaComercial(
            cliente_codigo=None,
            tipo="alta",
            motivo=f"Solicitud de alta #{alta.id}: {alta.nombre_local} ({alta.municipio}). Llamar en 1 día laborable.",
            creada_en=ahora,
            estado="abierta",
            responsable="comercial",
        )
    )
    audit.log(session, "web", "crear_alta_cliente", f"alta_cliente:{alta.id}", origen=datos.get("origen", "web"))
    return alta
