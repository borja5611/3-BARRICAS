"""Datos del armazón del panel (v4, sección 3.1): contadores del menú, campana de avisos y pie.

Se calculan con una sesión propia y nunca rompen la página: si falla una consulta, el contador no aparece.
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select

from .. import __version__, config, db
from . import permisos


def _contar(session, modelo, *condiciones) -> int:
    return int(session.scalar(select(func.count()).select_from(modelo).where(*condiciones)) or 0)


def contadores(session, rol: str) -> dict[str, int]:
    from ..models import AltaCliente, Llamada, MensajeEntrante, Pedido, TareaComercial

    out: dict[str, int] = {}
    pasos = {
        "pedidos_validar": lambda: _contar(session, Pedido, Pedido.estado.in_(["RECIBIDO", "PENDIENTE_CONFIRMACION"])),
        "bandeja": lambda: _contar(session, MensajeEntrante, MensajeEntrante.estado.in_(["nuevo", "interpretado"])),
        "llamadas_revisar": lambda: _contar(session, Llamada, Llamada.estado.in_(["nueva", "transcrita", "interpretada"]), Llamada.mensaje_id.is_(None))
        + _contar(session, MensajeEntrante, MensajeEntrante.canal == "audio", MensajeEntrante.estado.in_(["nuevo", "interpretado"])),
        "tareas": lambda: _contar(session, TareaComercial, TareaComercial.estado == "abierta"),
        "altas": lambda: _contar(session, AltaCliente, AltaCliente.estado == "nueva"),
    }
    visibles = {s.contador for s in permisos.PERMISOS if s.contador and rol in s.roles}
    for clave, fn in pasos.items():
        if clave not in visibles:
            continue
        try:
            out[clave] = fn()
        except Exception:  # noqa: BLE001 - tabla ausente en bases antiguas
            session.rollback()
    return out


def avisos(session, rol: str, cont: dict[str, int]) -> list[dict]:
    """Avisos de la campana: (gravedad, texto, enlace). Solo los que el rol puede abrir."""
    out: list[dict] = []

    def add(gravedad: str, texto: str, url: str) -> None:
        if permisos.puede(rol, url.split("?")[0]):
            out.append({"gravedad": gravedad, "texto": texto, "url": url})

    if cont.get("pedidos_validar"):
        add("aviso", f"{cont['pedidos_validar']} pedidos por validar", "/pedidos?estado=PENDIENTE_CONFIRMACION")
    if cont.get("bandeja"):
        add("info", f"{cont['bandeja']} mensajes sin convertir en la bandeja", "/pedidos/bandeja")
    if cont.get("llamadas_revisar"):
        add("info", f"{cont['llamadas_revisar']} llamadas por revisar", "/llamadas")
    if cont.get("altas"):
        add("info", f"{cont['altas']} altas nuevas desde la web", "/altas")
    try:
        from ..models import IncidenciaPedido, PlanV3

        n = _contar(session, IncidenciaPedido, IncidenciaPedido.estado == "abierta")
        if n:
            add("error", f"{n} incidencias abiertas", "/pedidos?estado=ENTREGADO_CON_INCIDENCIA")
        manana = _siguiente_laborable(config.today())
        if not _contar(session, PlanV3, PlanV3.fecha == manana):
            add("aviso", f"Sin plan de reparto para el {manana:%d/%m}", f"/rutas/planificar?fecha={manana.isoformat()}")
        from ..models import Vehiculo

        limite = config.today() + timedelta(days=30)
        for v in session.scalars(select(Vehiculo).where(Vehiculo.activo.is_(True))):
            for campo, nombre in (("itv_hasta", "ITV"), ("seguro_hasta", "seguro")):
                f = getattr(v, campo, None)
                if f is not None and f <= limite:
                    add("aviso" if f >= config.today() else "error", f"{nombre} de {v.nombre} vence el {f:%d/%m/%Y}", "/ajustes/flota")
    except Exception:  # noqa: BLE001
        session.rollback()
    if rol == "gerencia":
        try:
            from ..models import VersionMotor

            if _contar(session, VersionMotor, VersionMotor.estado == "aspirante"):
                add("info", "Hay un aspirante del motor pendiente de revisar", "/motor")
        except Exception:  # noqa: BLE001
            session.rollback()
    return out


def _siguiente_laborable(d: date) -> date:
    d = d + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def version_campeona(session) -> str:
    try:
        from ..models import VersionMotor

        v = session.scalar(select(VersionMotor).where(VersionMotor.estado == "campeon").order_by(VersionMotor.id.desc()))
        return v.nombre if v else "—"
    except Exception:  # noqa: BLE001
        session.rollback()
        return "—"


def contexto(user, path: str) -> dict:
    """Contexto del armazón para un usuario de oficina."""
    rol = user.rol
    sec = permisos.seccion_de(path)
    migas = [("Inicio", "/inicio")]
    if sec is not None and sec.url != "/inicio":
        if sec.grupo:
            migas.append((sec.grupo, None))
        migas.append((sec.nombre, sec.url if sec.url != path else None))
    cont: dict[str, int] = {}
    avs: list[dict] = []
    campeona = "—"
    s = db.new_session()
    try:
        cont = contadores(s, rol)
        avs = avisos(s, rol, cont)
        if rol in ("gerencia", "administracion") and not getattr(user, "totp_activo", False):
            avs.insert(0, {"gravedad": "info", "texto": "Recomendado: activa el doble factor de tu cuenta", "url": "/cuenta/seguridad"})
        campeona = version_campeona(s)
    except Exception:  # noqa: BLE001 - el armazón nunca rompe la página
        pass
    finally:
        s.close()
    hoy = config.today()
    return {
        "menu": permisos.menu(rol),
        "barra_movil": permisos.barra_movil(rol),
        "nombre_corto": permisos.NOMBRE_CORTO,
        "seccion": sec,
        "migas": migas,
        "contadores": cont,
        "avisos_panel": avs,
        "version_app": __version__,
        "version_motor": campeona,
        "modo": config.settings.modo,
        "fecha_hoy": hoy,
        "fecha_manana": _siguiente_laborable(hoy),
    }
