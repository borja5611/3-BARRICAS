"""F1 · Modelo de datos y semilla (secciones 5 y 6)."""

from decimal import Decimal

from sqlalchemy import func, select

from tresbarricas import seed
from tresbarricas.models import (
    Articulo,
    Bodega,
    Cliente,
    Parametro,
    Usuario,
    Vehiculo,
    Zona,
    ZonaDia,
)


def _count(session, model):
    return session.scalar(select(func.count()).select_from(model))


def test_semilla_cantidades(session):
    assert _count(session, Bodega) == 12
    assert _count(session, Articulo) == 15
    assert _count(session, Cliente) == 30
    assert _count(session, Zona) == 9
    assert _count(session, ZonaDia) == 16
    assert _count(session, Vehiculo) == 3
    assert _count(session, Parametro) == 17 + 8  # v4 (sección 17): 8 parámetros nuevos
    assert _count(session, Usuario) == 10


def test_semilla_valores_literales(session):
    assert session.get(Bodega, "MOE").nombre == "Moët & Chandon"
    art = session.get(Articulo, "05011")
    assert art.denominacion == "PETIT PITTACUM" and art.uds_por_bulto == 12
    assert art.precio_base == Decimal("6.20")
    assert session.get(Articulo, "30002").activo is False
    c24 = session.get(Cliente, "C024")
    assert c24.alta.isoformat() == "2026-10-01" and c24.tarifa == "T0"
    assert session.get(Cliente, "C005").acepta_avisos is False
    assert session.get(Zona, "CEN").zbe_centro is True
    assert session.get(Vehiculo, "FB").etiqueta_dgt == "C"
    p = session.get(Parametro, "coste_fijo_vehiculo_dia")
    assert p.descripcion == "Seguro, financiación y mantenimiento"
    assert session.get(Parametro, "hora_corte_pedidos").valor == "18:00"
    u = session.get(Usuario, "conductor1")
    assert u.vehiculo_codigo == "FA" and u.rol == "conductor"
    assert session.get(Usuario, "c007").cliente_codigo == "C007"


def test_semilla_idempotente(fresh_db):
    seed.seed(reset=False)
    seed.seed(reset=False)
    from tresbarricas import db

    with db.session_scope() as s:
        assert _count(s, Cliente) == 30
        assert _count(s, Usuario) == 10
        assert _count(s, ZonaDia) == 16


def test_contrasenas_con_sal_por_usuario(session):
    users = session.scalars(select(Usuario)).all()
    salts = {u.password_salt for u in users}
    assert len(salts) == len(users)
    assert all(u.password_hash != "demo1234" for u in users)
