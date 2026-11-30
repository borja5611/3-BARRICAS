"""Proveedores de envío. Por defecto, bandeja de salida local: ningún mensaje sale de la máquina."""

from __future__ import annotations

import json

from .. import config
from ..models import Notificacion


class OutboxProvider:
    """Guarda cada aviso como JSON en data/outbox/{fecha}/{id}.json. No envía nada."""

    nombre = "outbox"

    def send(self, n: Notificacion) -> None:
        carpeta = config.settings.outbox_dir / n.creada_en.date().isoformat()
        carpeta.mkdir(parents=True, exist_ok=True)
        payload = {
            "id": n.id,
            "cliente": n.cliente_codigo,
            "canal": n.canal,
            "plantilla": n.plantilla,
            "categoria_meta": n.categoria_meta,
            "texto": n.texto,
            "creada_en": n.creada_en.isoformat(timespec="seconds"),
            "estado": n.estado,
            "relacion": n.relacion,
            "simulado": True,
        }
        (carpeta / f"{n.id}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


class WhatsAppCloudProvider:
    """Plantillas utility aprobadas por Meta; activar solo con consentimiento y revisión legal."""

    nombre = "whatsapp_cloud"

    def send(self, n: Notificacion) -> None:  # pragma: no cover
        raise NotImplementedError(
            "Plantillas utility aprobadas por Meta; activar solo con consentimiento y revisión legal"
        )


def get_provider():
    # Aunque se configure otro valor, el prototipo nunca envía mensajes reales.
    return OutboxProvider()
