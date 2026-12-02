"""Parámetros nuevos de la v4 (sección 17), editables por gerencia en Datos maestros."""

from __future__ import annotations

from sqlalchemy.orm import Session

from . import config
from .models import Parametro

PARAMETROS_V4 = [
    ("penal_caja_fuera_rango_eur", "10", "€/caja", "Supuesto: penalización por caja fuera de 30–35 al día y ruta; solo guía la búsqueda del calendario"),
    ("max_clientes_cambiados", "12", "clientes", "Máximo de clientes a los que una propuesta de calendario cambia el día"),
    ("gps_habilitado", "1", "0/1", "Envío de la ubicación del conductor durante el reparto (requiere texto legal revisado en producción)"),
    ("gps_hora_corte", "16:30", "HH:MM", "Hora a la que se deja de compartir la ubicación automáticamente"),
    ("retraso_aviso_min", "20", "min", "Retraso previsto que dispara el aviso en Rutas en vivo"),
    ("sin_posicion_aviso_min", "10", "min", "Minutos sin posición que disparan el aviso en Rutas en vivo"),
    ("paradas_por_tramo_google", "4", "paradas", "Paradas por enlace de Google Maps (3 intermedias + destino)"),
    ("enlace_conductor_horas", "18", "h", "Caducidad del enlace del conductor"),
]


def asegurar(session: Session) -> int:
    n = 0
    for clave, valor, unidad, desc in PARAMETROS_V4:
        if session.get(Parametro, clave) is None:
            if clave == "gps_habilitado" and config.settings.modo == "produccion":
                valor = "0"
            session.add(Parametro(clave=clave, valor=valor, unidad=unidad, descripcion=desc))
            n += 1
    session.flush()
    return n
