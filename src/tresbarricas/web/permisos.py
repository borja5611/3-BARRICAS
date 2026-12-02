"""Tabla única de permisos del panel (v4, sección 3.2).

La usan el menú lateral y la barra inferior móvil, las dependencias de FastAPI (a través de
`auth.ROUTE_ROLES`, que se deriva de aquí), la pantalla «No tienes acceso a esta sección» y el buscador.
Un test comprueba que **toda** ruta de equipo de la app está cubierta por una entrada de esta tabla.

Roles: gerencia (G), administracion (A), almacen (Al), comercial (C), conductor (Co), cliente.
"""

from __future__ import annotations

from dataclasses import dataclass

G, A, AL, C, CO, CLI = "gerencia", "administracion", "almacen", "comercial", "conductor", "cliente"
OFICINA = (G, A, AL, C)
TODOS = (G, A, AL, C, CO, CLI)

ROL_NOMBRE = {
    G: "Gerencia",
    A: "Administración",
    AL: "Almacén",
    C: "Comercial",
    CO: "Conductor",
    CLI: "Cliente",
}


@dataclass(frozen=True)
class Seccion:
    url: str
    nombre: str
    roles: tuple[str, ...]
    grupo: str | None = None  # None: fuera del menú
    icono: str = "punto"
    contador: str | None = None  # clave del contador de pendientes
    pagina: bool = True  # responde a GET con una página (el test de gobernanza la recorre)
    descripcion: str = ""


GRUPOS = ["Hoy", "Operación", "Comercial", "Documentos", "Análisis", "Ajustes"]

PERMISOS: list[Seccion] = [
    # --- Hoy
    Seccion("/inicio", "Centro de mando", OFICINA, "Hoy", "inicio", descripcion="Lo importante del día de un vistazo"),
    # --- Operación
    Seccion("/pedidos", "Pedidos", (G, A, AL), "Operación", "pedidos", "pedidos_validar"),
    Seccion("/pedidos/bandeja", "Bandeja", (A,), "Operación", "bandeja", "bandeja",
            descripcion="Mensajes y llamadas convertidos en pedido"),
    Seccion("/llamadas", "Llamadas", (A, G), "Operación", "llamadas", "llamadas_revisar"),
    Seccion("/rutas/planificar", "Planificador de rutas", (AL, G), "Operación", "planificar"),
    Seccion("/rutas/vivo", "Rutas en vivo", (AL, G, A), "Operación", "vivo"),
    Seccion("/rutas/mapa", "Replay y mapa", (AL, G), "Operación", "replay"),
    Seccion("/rutas/comparar", "Comparar con el conductor", (AL, G, CO), "Operación", "comparar"),
    Seccion("/rutas/pantalla", "Pantalla de la nave", (AL, G), "Operación", "pantalla"),
    Seccion("/almacen/carga", "Preparación y carga", (AL, G), "Operación", "carga"),
    # --- Comercial
    Seccion("/clientes-360", "Clientes", (G, C), "Comercial", "clientes"),
    Seccion("/clientes/tareas", "Tareas", (G, C), "Comercial", "tareas", "tareas"),
    Seccion("/altas", "Altas", (A, C), "Comercial", "altas", "altas"),
    Seccion("/captacion", "Captación", (G, C), "Comercial", "captacion"),
    # --- Documentos
    Seccion("/documentos", "Albaranes", (A, G), "Documentos", "documentos"),
    Seccion("/muestreo", "Muestreo", (A, G), "Documentos", "muestreo"),
    Seccion("/exportacion", "Exportación", (A,), "Documentos", "exportacion"),
    Seccion("/avisos", "Avisos a clientes", (A, AL), "Documentos", "avisos"),
    # --- Análisis
    Seccion("/indicadores", "Indicadores", (G,), "Análisis", "indicadores"),
    Seccion("/motor", "Motor de rutas", (G,), "Análisis", "motor"),
    Seccion("/asistente", "Asistente", OFICINA, "Análisis", "asistente"),
    # --- Ajustes
    Seccion("/ajustes/usuarios", "Usuarios", (G,), "Ajustes", "usuarios"),
    Seccion("/ajustes/acceso", "Acceso y enlaces", (G,), "Ajustes", "acceso"),
    Seccion("/ajustes/flota", "Flota y conductores", (G, AL), "Ajustes", "flota"),
    Seccion("/maestros", "Datos maestros", (G, AL, A), "Ajustes", "maestros"),
    Seccion("/actividad", "Registro de actividad", (G,), "Ajustes", "actividad"),
    Seccion("/ajustes/copias", "Copias de seguridad", (G,), "Ajustes", "copias"),
    Seccion("/aviso-algoritmos", "Aviso de algoritmos", TODOS, "Ajustes", "aviso"),
    # --- Fuera del menú (siguen protegidas por esta misma tabla)
    Seccion("/cuenta/seguridad", "Seguridad de la cuenta", OFICINA),
    Seccion("/rutas/manana", "Organizar el día", (AL, G)),
    Seccion("/rutas/replay", "Replay a pantalla completa", (AL, G)),
    Seccion("/rutas/hoja", "Hoja impresa de la ruta", (AL, G), pagina=False),
    Seccion("/rutas/cierre", "Cierre de ruta por QR", (AL, A, G)),
    Seccion("/rutas/plan", "Planes de ruta", (G, AL, CO), pagina=False),
    Seccion("/rutas/plan_v3", "Planes de ruta", (AL,), pagina=False),
    Seccion("/rutas/escenarios", "Escenarios (antiguo)", (G, AL), pagina=False),
    Seccion("/rutas/modelo", "Modelo de tiempos (antiguo)", (AL,), pagina=False),
    Seccion("/rutas/qr.png", "Código QR del conductor", (G, AL), pagina=False),
    Seccion("/rutas/qr", "Código QR del conductor", (G, AL), pagina=False),
    Seccion("/motor/validar", "Validar el motor", (G,)),
    Seccion("/llamadas/subir", "Subir una llamada", (A,)),
    Seccion("/llamadas/aviso", "Locución de llamadas", (A, G)),
    Seccion("/llamadas/retencion", "Retención de audios", (A, G)),
    Seccion("/documentos/subir", "Subir albaranes", (A, G)),
    Seccion("/actividad.csv", "Registro de actividad (CSV)", (G,), pagina=False),
    Seccion("/captacion.csv", "Captación (CSV)", (G, C), pagina=False),
    Seccion("/v2/rutas/plan", "Plan de la versión 2", (AL, G)),
    Seccion("/v2/rutas/escenarios", "Escenarios de la versión 2", (G, AL)),
    Seccion("/v2/rutas/modelo", "Modelo de tiempos de la versión 2", (AL,)),
    Seccion("/api/buscar", "Buscador", OFICINA, pagina=False),
    Seccion("/api/pedidos", "Pedidos", (G, A, AL), pagina=False),
    Seccion("/api/panel", "Avisos del panel", OFICINA, pagina=False),
    Seccion("/api/rutas", "Datos de rutas", (G, AL, A, C), pagina=False),
    Seccion("/conductor", "App del conductor", (CO,)),
    Seccion("/portal", "Portal del cliente", (CLI,)),
]

# Barra inferior móvil (3.2): 4 accesos + «Más»
BARRA_MOVIL = {
    G: ["/inicio", "/pedidos", "/rutas/vivo", "/clientes-360"],
    A: ["/inicio", "/pedidos", "/pedidos/bandeja", "/llamadas"],
    AL: ["/inicio", "/rutas/planificar", "/almacen/carga", "/rutas/vivo"],
    C: ["/inicio", "/clientes-360", "/clientes/tareas", "/captacion"],
}

NOMBRE_CORTO = {
    "/inicio": "Inicio", "/pedidos": "Pedidos", "/rutas/vivo": "Vivo", "/clientes-360": "Clientes",
    "/pedidos/bandeja": "Bandeja", "/llamadas": "Llamadas", "/rutas/planificar": "Planificar",
    "/almacen/carga": "Carga", "/clientes/tareas": "Tareas", "/captacion": "Captación",
}

_POR_URL = {s.url: s for s in PERMISOS}


def seccion(url: str) -> Seccion | None:
    return _POR_URL.get(url)


def seccion_de(path: str) -> Seccion | None:
    """Sección que cubre una ruta: coincidencia exacta o el prefijo más largo («/pedidos/P26-1» → Pedidos)."""
    if path in _POR_URL:
        return _POR_URL[path]
    mejor = None
    for s in PERMISOS:
        if path.startswith(s.url + "/") or path.startswith(s.url + "."):
            if mejor is None or len(s.url) > len(mejor.url):
                mejor = s
    return mejor


def roles_de(path: str) -> tuple[str, ...]:
    s = seccion_de(path)
    return s.roles if s else ()


def puede(rol: str | None, path: str) -> bool:
    return bool(rol) and rol in roles_de(path)


def route_roles() -> dict[str, list[str]]:
    """Páginas con su lista de roles (compatibilidad con `auth.ROUTE_ROLES`)."""
    return {s.url: list(s.roles) for s in PERMISOS if s.pagina}


def menu(rol: str) -> list[tuple[str, list[Seccion]]]:
    """Grupos del menú lateral con las secciones que el rol puede abrir (el menú oculta lo demás)."""
    out = []
    for g in GRUPOS:
        items = [s for s in PERMISOS if s.grupo == g and rol in s.roles]
        if items:
            out.append((g, items))
    return out


def barra_movil(rol: str) -> list[Seccion]:
    return [_POR_URL[u] for u in BARRA_MOVIL.get(rol, []) if rol in _POR_URL[u].roles]


def roles_texto(roles) -> str:
    nombres = [ROL_NOMBRE.get(r, r) for r in roles if r not in (CO, CLI) or len(roles) <= 2]
    if not nombres:
        nombres = [ROL_NOMBRE.get(r, r) for r in roles]
    if len(nombres) == 1:
        return nombres[0]
    return ", ".join(nombres[:-1]) + " y " + nombres[-1]


# Rutas que no son de equipo (públicas, área de clientes, enlaces firmados, técnicas)
PUBLICAS_EXACTAS = {
    "/", "/bodegas", "/catalogo", "/hazte-cliente", "/contacto", "/privacidad", "/aviso-legal", "/cookies",
    "/robots.txt", "/sitemap.xml", "/edad", "/salud", "/sw.js", "/login", "/logout", "/portal/login",
    "/api/llamadas/webhook", "/clientes", "/admin", "/panel", "/administrator", "/wp-admin", "/wp-login.php", "/acceso",
    "/{ruta}",  # entrada por la ruta secreta (solo responde a la vigente)
}
PUBLICAS_PREFIJOS = ("/static", "/img/", "/bodegas/", "/c/", "/visor", "/clientes/", "/conductor/manifest", "/portal/manifest")
