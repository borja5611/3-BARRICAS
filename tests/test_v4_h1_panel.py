"""H1 · Armazón del panel: tabla única de permisos, página 403, menú por rol y buscador (v4, sección 3)."""

from __future__ import annotations

import re

from tresbarricas import auth
from tresbarricas.web import permisos

USUARIO_POR_ROL = {"gerencia": "gerencia", "administracion": "admin", "almacen": "almacen", "comercial": "comercial"}


def _rutas_app():
    from tresbarricas.web.app import app

    out = []

    def walk(routes):
        for r in routes:
            if hasattr(r, "original_router"):
                walk(r.original_router.routes)
            elif hasattr(r, "methods"):
                out.append((r.path, sorted(r.methods or [])))

    walk(app.router.routes)
    return out


def test_toda_ruta_de_equipo_esta_en_la_tabla(client):
    sin_cubrir = []
    for path, _ in _rutas_app():
        if path in permisos.PUBLICAS_EXACTAS or path.startswith(permisos.PUBLICAS_PREFIJOS):
            continue
        if permisos.seccion_de(path) is None:
            sin_cubrir.append(path)
    assert not sin_cubrir, f"Rutas de equipo fuera de la tabla PERMISOS: {sin_cubrir}"


def test_route_roles_sale_de_la_tabla_y_coincide_con_la_matriz():
    assert auth.ROUTE_ROLES == permisos.route_roles()
    esperado = {
        "/inicio": {"gerencia", "administracion", "almacen", "comercial"},
        "/pedidos/bandeja": {"administracion"},
        "/rutas/planificar": {"almacen", "gerencia"},
        "/rutas/vivo": {"almacen", "gerencia", "administracion"},
        "/clientes-360": {"gerencia", "comercial"},
        "/exportacion": {"administracion"},
        "/avisos": {"administracion", "almacen"},
        "/motor": {"gerencia"},
        "/ajustes/flota": {"gerencia", "almacen"},
        "/ajustes/copias": {"gerencia"},
        "/maestros": {"gerencia", "almacen", "administracion"},
    }
    for url, roles in esperado.items():
        assert set(auth.ROUTE_ROLES[url]) == roles, url


def test_pagina_403_con_textos_exactos(login):
    r = login("comercial").get("/motor")
    assert r.status_code == 403
    t = r.text
    assert "No tienes acceso a esta sección" in t
    assert "Has intentado abrir <strong>Motor de rutas</strong>." in t
    assert "Esta sección es para: Gerencia." in t
    assert "Has entrado como <strong>comercial</strong> (Comercial)." in t
    assert "Si necesitas acceso, pídeselo a gerencia o entra con un usuario que lo tenga." in t
    assert "Volver al centro de mando" in t and "Cambiar de usuario" in t
    assert 'class="lateral"' in t  # dentro del armazón, con barra lateral


def test_403_en_json_para_api(login):
    c = login("almacen")
    r = c.get("/indicadores", headers={"Accept": "application/json"})
    assert r.status_code == 403
    assert r.json() == {"error": "sin_permiso", "seccion": "Indicadores", "roles": ["gerencia"], "tu_rol": "almacen"}
    r = login("conductor1").get("/api/buscar?q=ca")
    assert r.status_code == 403 and r.json()["error"] == "sin_permiso"


def _enlaces_menu(html: str) -> list[str]:
    lateral = html.split('class="lateral"', 1)[1].split("</aside>", 1)[0]
    return re.findall(r'href="([^"]+)"', lateral)


def test_menu_de_cada_rol_sin_nada_que_de_403(login):
    for rol, usuario in USUARIO_POR_ROL.items():
        c = login(usuario)
        enlaces = _enlaces_menu(c.get("/inicio").text)
        visibles = {s.url for _, items in permisos.menu(rol) for s in items}
        assert set(enlaces) - {"/inicio"} <= visibles | {"/inicio"}
        for url in enlaces:
            assert c.get(url).status_code != 403, (rol, url)
        # y lo que no puede abrir no aparece
        for s in permisos.PERMISOS:
            if s.grupo and rol not in s.roles:
                assert f'href="{s.url}"' not in c.get("/inicio").text.split('class="lateral"', 1)[1].split("</aside>", 1)[0], (rol, s.url)


def test_barra_inferior_movil_por_rol(login):
    esperado = {
        "gerencia": ["/inicio", "/pedidos", "/rutas/vivo", "/clientes-360"],
        "administracion": ["/inicio", "/pedidos", "/pedidos/bandeja", "/llamadas"],
        "almacen": ["/inicio", "/rutas/planificar", "/almacen/carga", "/rutas/vivo"],
        "comercial": ["/inicio", "/clientes-360", "/clientes/tareas", "/captacion"],
    }
    for rol, usuario in USUARIO_POR_ROL.items():
        html = login(usuario).get("/inicio").text
        barra = html.split('class="barra-inferior"', 1)[1].split("</nav>", 1)[0]
        assert re.findall(r'href="([^"]+)"', barra) == esperado[rol]
        assert "Más" in barra


def test_armazon_barra_superior_y_pie(login):
    t = login("gerencia").get("/pedidos").text
    for texto in ("Buscar clientes, pedidos, páginas", "Seguridad de la cuenta", "Cerrar sesión", "Aviso de sistemas algorítmicos",
                  "modo demo", 'name="fecha"', "Migas de pan"):
        assert texto in t, texto
    assert "viewport-fit=cover" in t


def test_buscador_filtrado_por_rol_y_sin_tildes(login):
    g = login("gerencia").get("/api/buscar?q=c00").json()
    grupos = {x["titulo"]: x["resultados"] for x in g["grupos"]}
    assert grupos["Clientes"] and len(grupos["Clientes"]) <= 8
    assert all(r["url"].startswith("/clientes-360/") for r in grupos["Clientes"])
    c = login("comercial").get("/api/buscar?q=p26").json()
    assert "Pedidos" not in {x["titulo"] for x in c["grupos"]}
    a = login("almacen").get("/api/buscar?q=c00").json()
    assert all(r["url"].startswith("/pedidos?cliente=") for r in {x["titulo"]: x["resultados"] for x in a["grupos"]}["Clientes"])
    # Páginas: el comercial no encuentra «Motor de rutas»
    assert not {x["titulo"]: x["resultados"] for x in login("comercial").get("/api/buscar?q=motor").json()["grupos"]}["Páginas"]
    assert {x["titulo"]: x["resultados"] for x in login("gerencia").get("/api/buscar?q=MOTOR").json()["grupos"]}["Páginas"]
    # sin tildes: «captacion» encuentra «Captación»
    assert any(r["texto"] == "Captación" for x in login("gerencia").get("/api/buscar?q=captacion").json()["grupos"] for r in x["resultados"])
    assert login("gerencia").get("/api/buscar?q=a").json()["grupos"] == []


def test_acciones_del_buscador_por_rol(login):
    acc = lambda u, q: {r["texto"] for x in login(u).get(f"/api/buscar?q={q}").json()["grupos"] if x["titulo"] == "Acciones" for r in x["resultados"]}
    assert "Subir llamada" in acc("admin", "llamada") and "Subir llamada" not in acc("almacen", "llamada")
    assert "Generar plan de mañana" in acc("almacen", "plan")


def test_clientes_360_y_redirecciones(login):
    g = login("gerencia")
    assert g.get("/clientes-360").status_code == 200
    r = g.get("/clientes", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/clientes-360"
    r = g.get("/clientes/C004", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/clientes-360/C004"
    assert g.get("/clientes/tareas").status_code == 200


def test_copias_de_seguridad_en_ajustes(login):
    g = login("gerencia")
    assert "Restaurar una copia" in g.get("/ajustes/copias").text
    r = g.post("/ajustes/copias", follow_redirects=True)
    assert "Copia hecha" in r.text
    assert login("almacen").get("/ajustes/copias").status_code == 403
