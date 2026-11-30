"""F2 · Historial sintético (sección 7) y patrones de la tabla 6.8."""

from datetime import date, timedelta

from sqlalchemy import func, select

from tresbarricas import history
from tresbarricas.models import Articulo, EntregaHistorica, LineaPedido, Pedido


def _pedidos(session, cliente):
    return session.scalars(
        select(Pedido).where(Pedido.cliente_codigo == cliente, Pedido.estado == "ENTREGADO").order_by(Pedido.creado_en)
    ).all()


def test_26_semanas(session):
    dias = history.dias_historial()
    assert len(dias) == 130
    assert dias[0] == date(2026, 6, 1) and dias[-1] == date(2026, 11, 27)
    fechas = session.execute(select(func.min(EntregaHistorica.fecha), func.max(EntregaHistorica.fecha))).one()
    assert fechas[0] >= date(2026, 6, 1) and fechas[1] == date(2026, 11, 27)
    semanas = {d.isocalendar()[1] for (d,) in session.execute(select(EntregaHistorica.fecha).distinct())}
    assert len(semanas) == 26


def test_una_entrega_por_pedido_historico(session):
    n_ped = session.scalar(select(func.count()).select_from(Pedido).where(Pedido.estado == "ENTREGADO"))
    n_ent = session.scalar(select(func.count()).select_from(EntregaHistorica))
    assert n_ped == n_ent > 1500


def test_c004_sin_pedidos_tras_14_10(session):
    peds = _pedidos(session, "C004")
    assert peds, "C004 debe tener historial"
    assert max(p.creado_en.date() for p in peds) == date(2026, 10, 14)


def test_c017_sin_protos_desde_21_09(session):
    rows = session.execute(
        select(Pedido.creado_en, Articulo.bodega_codigo)
        .join(LineaPedido, LineaPedido.pedido_id == Pedido.id)
        .join(Articulo, Articulo.codigo == LineaPedido.articulo_codigo)
        .where(Pedido.cliente_codigo == "C017", Pedido.estado == "ENTREGADO")
    ).all()
    despues = [b for f, b in rows if f.date() >= date(2026, 9, 21)]
    antes = [b for f, b in rows if f.date() < date(2026, 9, 21)]
    assert despues and "PRO" not in despues
    assert antes.count("PRO") / len(antes) >= 0.10


def test_c024_cliente_nuevo_con_6_pedidos(session):
    peds = _pedidos(session, "C024")
    assert len(peds) == 6
    assert min(p.creado_en.date() for p in peds) >= date(2026, 10, 1)


def test_c011_caida_55(session):
    hoy = date(2026, 11, 30)
    ini8 = hoy - timedelta(days=56)
    peds = _pedidos(session, "C011")
    ult = sum(p.total_cajas for p in peds if p.creado_en.date() >= ini8)
    prev = sum(p.total_cajas for p in peds if ini8 - timedelta(days=56) <= p.creado_en.date() < ini8)
    assert round((ult / prev - 1) * 100) == -55


def test_c012_nunca_tga_ni_qsa(session):
    bodegas = session.scalars(
        select(Articulo.bodega_codigo)
        .join(LineaPedido, LineaPedido.articulo_codigo == Articulo.codigo)
        .join(Pedido, Pedido.id == LineaPedido.pedido_id)
        .where(Pedido.cliente_codigo == "C012")
    ).all()
    assert bodegas and not ({"TGA", "QSA"} & set(bodegas))


def test_canales_y_numeracion(session):
    canales = dict(
        session.execute(
            select(Pedido.canal, func.count()).where(Pedido.estado == "ENTREGADO").group_by(Pedido.canal)
        ).all()
    )
    total = sum(canales.values())
    assert set(canales) == {"telefono", "whatsapp", "email"}
    assert 0.50 < canales["telefono"] / total < 0.60
    primero = session.scalar(select(Pedido.numero).order_by(Pedido.id))
    assert primero == "P26-000001"


def test_cartera_confirmada(session):
    cartera = session.scalars(select(Pedido).where(Pedido.estado == "CONFIRMADO")).all()
    assert cartera
    assert {p.fecha_entrega for p in cartera} <= {date(2026, 12, 1), date(2026, 12, 2)}
    assert not {p.cliente_codigo for p in cartera} & (history.CLIENTES_CON_MENSAJE | {"C004"})


def test_determinista(session):
    from tresbarricas import db, seed

    resumen1 = history.resumen_mensual(session)
    # Segunda generación en una base nueva: mismos totales
    import tempfile
    from pathlib import Path

    tmp = Path(tempfile.mkdtemp()) / "otra.sqlite3"
    db.configure(f"sqlite:///{tmp.as_posix()}")
    seed.seed(reset=True)
    with db.session_scope() as s2:
        history.generate(s2)
        resumen2 = history.resumen_mensual(s2)
    assert resumen1 == resumen2
