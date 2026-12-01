"""F14 · Gobernanza: rutas por rol (200/403), maestros, actividad, altas, inicio y aviso de algoritmos."""

from datetime import datetime

from sqlalchemy import select

from tresbarricas import auth
from tresbarricas.models import AltaCliente, Cliente, Parametro, RegistroActividad, Vehiculo, ZonaDia

USUARIO_POR_ROL = {
    "gerencia": "gerencia",
    "administracion": "admin",
    "almacen": "almacen",
    "comercial": "comercial",
    "conductor": "conductor1",
    "cliente": "c007",
}
EXTRA = {
    "/pedidos/P26-000001": ["gerencia", "administracion", "almacen"],
    "/clientes-360/C004": ["gerencia", "comercial"],
    "/maestros?seccion=parametros": ["gerencia", "almacen", "administracion"],
    "/actividad.csv": ["gerencia"],
}


def test_todas_las_rutas_200_con_rol_correcto_y_403_con_incorrecto(login):
    rutas = {**auth.ROUTE_ROLES, **EXTRA}
    for rol, usuario in USUARIO_POR_ROL.items():
        c = login(usuario)
        for ruta, roles in rutas.items():
            r = c.get(ruta, follow_redirects=False)
            # v4: sin sesión de equipo (la cookie de cliente no lo es) el panel responde 404 neutro
            esperado = 200 if rol in roles else (404 if rol == "cliente" else 403)
            assert r.status_code == esperado, (rol, ruta, r.status_code)


def test_pie_en_pantallas_internas(login):
    c = login("gerencia")
    for ruta in ["/inicio", "/pedidos", "/indicadores", "/actividad", "/maestros"]:
        assert "Prototipo con datos ficticios · La IA propone, una persona decide" in c.get(ruta).text


def test_inicio_panel(login):
    r = login("admin").get("/inicio")
    for t in ["Pedidos pendientes", "Plan de mañana", "Entregas de hoy", "Albaranes en revisión", "Clientes en riesgo", "Altas nuevas"]:
        assert t in r.text


def test_maestros_edicion_por_rol(login, session):
    g = login("gerencia")
    r = g.post("/maestros/parametros/coste_km", data={"valor": "0,30"}, follow_redirects=True)
    assert "Cambios guardados" in r.text
    session.expire_all()
    assert session.get(Parametro, "coste_km").valor == "0.30"
    assert g.post("/maestros/clientes/C001", data={}).status_code == 403
    a = login("almacen")
    form = {"ventana_inicio": "08:30", "ventana_fin": "11:00", "acceso": "peatonal", "tarifa": "T1", "forma_pago": "GIRO-30", "activo": "1"}
    assert "Cambios guardados" in a.post("/maestros/clientes/C001", data=form, follow_redirects=True).text
    session.expire_all()
    assert session.get(Cliente, "C001").ventana_inicio == "08:30"
    assert a.post("/maestros/clientes/C001", data={**form, "ventana_fin": "25:00"}).status_code == 422
    a.post("/maestros/flota/FB", data={"capacidad_cajas": "32", "etiqueta_dgt": "C", "jornada_inicio": "07:00", "jornada_fin": "15:00", "activo": "1"})
    session.expire_all()
    assert session.get(Vehiculo, "FB").capacidad_cajas == 32
    a.post("/maestros/dias/ALH", data={"dia_3": "1"})
    session.expire_all()
    assert {zd.dia_semana for zd in session.scalars(select(ZonaDia).where(ZonaDia.zona_codigo == "ALH"))} == {3}
    assert a.post("/maestros/dias/ALH", data={}).status_code == 422
    assert a.post("/maestros/parametros/coste_km", data={"valor": "1"}).status_code == 403
    ad = login("admin")
    ad.post("/maestros/catalogo/05011", data={"precio_base": "6,50", "uds_por_bulto": "12", "activo": "1"})
    ad.post("/maestros/tarifas/T2", data={"descuento_pct": "9"})
    ad.post("/maestros/bodegas/PRO", data={"descripcion_corta": "Ribera del Duero", "activo": "1"})
    ediciones = session.scalars(select(RegistroActividad).where(RegistroActividad.accion == "editar_maestro")).all()
    assert {e.objeto for e in ediciones} >= {"parametros:coste_km", "clientes:C001", "flota:FB", "dias:ALH", "catalogo:05011", "tarifas:T2", "bodegas:PRO"}
    assert all(e.detalle_json["cambios"] for e in ediciones)


def test_actividad_filtro_y_csv(login):
    c = login("gerencia")
    r = c.get("/actividad?usuario=gerencia&accion=login")
    assert r.status_code == 200 and "login" in r.text
    r = c.get("/actividad.csv")
    assert r.headers["content-type"].startswith("text/csv") and "fecha;usuario;accion" in r.text


def test_altas(login, session):
    session.add(AltaCliente(fecha=datetime(2026, 11, 30, 9), nombre_local="Bar X", tipo="bar", contacto="X", telefono="1", email="x@demo.invalid", direccion="C", municipio="M", acepta_privacidad=True))
    session.commit()
    a = session.scalars(select(AltaCliente)).one()
    c = login("comercial")
    assert "Bar X" in c.get("/altas").text
    assert "Solicitud contactada" in c.post(f"/altas/{a.id}", data={"estado": "contactada"}, follow_redirects=True).text
    c.post(f"/altas/{a.id}", data={"estado": "convertida"})
    assert c.post(f"/altas/{a.id}", data={"estado": "descartada"}).status_code == 409


def test_aviso_algoritmos_para_todos(login):
    for u in USUARIO_POR_ROL.values():
        r = login(u).get("/aviso-algoritmos")
        assert r.status_code == 200
        assert "Información sobre sistemas algorítmicos (borrador para revisión jurídica)" in r.text
        assert "no registra su ubicación" in r.text


def test_error_404_y_generico(login):
    r = login("gerencia").get("/no-existe")
    assert r.status_code == 404 and "Página no encontrada" in r.text
