"""Carga de datos semilla (sección 6). Idempotente.

Uso: python -m tresbarricas.seed [--reset]
"""

from __future__ import annotations

import argparse
import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy.orm import Session

from . import config, db
from .auth import hash_password
from .models import (
    Articulo,
    Bodega,
    Cliente,
    FormaPago,
    Parametro,
    Tarifa,
    Usuario,
    Vehiculo,
    Zona,
    ZonaDia,
)

DEMO_PASSWORD = "demo1234"


def _bool(v: str) -> bool:
    return str(v).strip().lower() in {"true", "1", "si", "sí", "yes"}


def read_csv(name: str) -> list[dict[str, str]]:
    path: Path = config.settings.seed_dir / name
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        rows = []
        for raw in reader:
            if not raw:
                continue
            # La última columna puede contener comas sin comillas (p. ej. parametros.csv).
            if len(raw) > len(header):
                raw = raw[: len(header) - 1] + [",".join(raw[len(header) - 1 :])]
            rows.append(dict(zip(header, raw, strict=False)))
        return rows


def load_masters(session: Session, solo: set[str] | None = None) -> dict[str, int]:
    """Carga los CSV semilla. `solo` limita las tablas (el mundo v3 no carga clientes ni zonas de la v2)."""
    counts: dict[str, int] = {}

    def incluir(nombre: str) -> bool:
        return solo is None or nombre in solo

    if incluir("zona"):
        rows = read_csv("zonas.csv")
        for r in rows:
            session.merge(
                Zona(
                    codigo=r["codigo"],
                    nombre=r["nombre"],
                    lat=float(r["lat"]),
                    lon=float(r["lon"]),
                    urbana=_bool(r["urbana"]),
                    zbe_centro=_bool(r["zbe_centro"]),
                )
            )
        counts["zona"] = len(rows)

    if incluir("zona_dia"):
        rows = read_csv("zona_dia.csv")
        for r in rows:
            session.merge(ZonaDia(zona_codigo=r["zona_codigo"], dia_semana=int(r["dia_semana"])))
        counts["zona_dia"] = len(rows)

    if incluir("tarifa"):
        rows = read_csv("tarifas.csv")
        for r in rows:
            session.merge(
                Tarifa(codigo=r["codigo"], descripcion=r["descripcion"], descuento_pct=Decimal(r["descuento_pct"]))
            )
        counts["tarifa"] = len(rows)

    if incluir("forma_pago"):
        rows = read_csv("formas_pago.csv")
        for r in rows:
            session.merge(FormaPago(codigo=r["codigo"], descripcion=r["descripcion"]))
        counts["forma_pago"] = len(rows)

    if incluir("bodega"):
        rows = read_csv("bodegas.csv")
        for r in rows:
            session.merge(
                Bodega(
                    codigo=r["codigo"],
                    nombre=r["nombre"],
                    origen=r["origen"],
                    descripcion_corta=r["descripcion_corta"],
                    exclusiva_madrid=r["exclusiva_madrid"],
                    orden=int(r["orden"]),
                    activo=_bool(r["activo"]),
                )
            )
        counts["bodega"] = len(rows)
    session.flush()

    if incluir("articulo"):
        rows = read_csv("catalogo.csv")
        for r in rows:
            session.merge(
                Articulo(
                    codigo=r["codigo"],
                    bodega_codigo=r["bodega_codigo"],
                    denominacion=r["denominacion"],
                    tipo=r["tipo"],
                    uds_por_bulto=int(r["uds_por_bulto"]),
                    precio_base=Decimal(r["precio_base"]),
                    iva=Decimal(r["iva"]),
                    activo=_bool(r["activo"]),
                )
            )
        counts["articulo"] = len(rows)
    session.flush()

    if incluir("cliente"):
        rows = read_csv("clientes.csv")
        for r in rows:
            session.merge(
                Cliente(
                    codigo=r["codigo"],
                    nombre=r["nombre"],
                    tipo=r["tipo"],
                    zona_codigo=r["zona_codigo"],
                    lat=float(r["lat"]),
                    lon=float(r["lon"]),
                    ventana_inicio=r["ventana_inicio"],
                    ventana_fin=r["ventana_fin"],
                    cajas_media=int(r["cajas_media"]),
                    prob_pedido=float(r["prob_pedido"]),
                    acceso=r["acceso"],
                    forma_pago=r["forma_pago"],
                    tarifa=r["tarifa"],
                    telefono_whatsapp=r["telefono_whatsapp"],
                    email=r["email"],
                    alta=date.fromisoformat(r["alta"]),
                    acepta_avisos=_bool(r["acepta_avisos"]),
                    activo=_bool(r["activo"]),
                )
            )
        counts["cliente"] = len(rows)

    if incluir("vehiculo"):
        rows = read_csv("flota.csv")
        for r in rows:
            session.merge(
                Vehiculo(
                    codigo=r["codigo"],
                    nombre=r["nombre"],
                    capacidad_cajas=int(r["capacidad_cajas"]),
                    etiqueta_dgt=r["etiqueta_dgt"],
                    jornada_inicio=r["jornada_inicio"],
                    jornada_fin=r["jornada_fin"],
                    hipotetico=_bool(r["hipotetico"]),
                    activo=_bool(r["activo"]),
                )
            )
        counts["vehiculo"] = len(rows)

    if incluir("parametro"):
        rows = read_csv("parametros.csv")
        for r in rows:
            session.merge(
                Parametro(clave=r["clave"], valor=r["valor"], unidad=r["unidad"], descripcion=r["descripcion"])
            )
        counts["parametro"] = len(rows)
    session.flush()

    if incluir("usuario"):
        rows = read_csv("usuarios.csv")
        for r in rows:
            existing = session.get(Usuario, r["usuario"])
            if existing is None:
                pw_hash, salt = hash_password(DEMO_PASSWORD)
                session.add(
                    Usuario(
                        usuario=r["usuario"],
                        nombre=r["nombre"],
                        rol=r["rol"],
                        cliente_codigo=r["cliente_codigo"] or None,
                        vehiculo_codigo=r["vehiculo_codigo"] or None,
                        password_hash=pw_hash,
                        password_salt=salt,
                    )
                )
            else:
                existing.nombre = r["nombre"]
                existing.rol = r["rol"]
                existing.cliente_codigo = r["cliente_codigo"] or None
                existing.vehiculo_codigo = r["vehiculo_codigo"] or None
        counts["usuario"] = len(rows)
    session.flush()
    return counts


def seed(reset: bool = False) -> dict[str, int]:
    if reset:
        # v4 (2.3): la base vieja se aparta a data/copias/ antes de recrearla; nunca se borra.
        from . import config, copias

        db.get_engine().dispose()
        copia, renombrada = copias.retirar_base("seed", copias.ruta_de_url(config.settings.db_url))
        db.configure()
        if copia is not None and not renombrada:
            db.drop_all()
    db.create_all()
    with db.session_scope() as session:
        counts = load_masters(session)
        from . import parametros_v4

        parametros_v4.asegurar(session)
    return counts


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Carga los datos semilla de 3-BARRICAS")
    parser.add_argument("--reset", action="store_true", help="Borra y recrea las tablas de la base local")
    args = parser.parse_args(argv)
    counts = seed(reset=args.reset)
    print("Semilla cargada:", ", ".join(f"{k}={v}" for k, v in counts.items()))


if __name__ == "__main__":
    main()
