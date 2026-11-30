"""Validación opcional de tiempos con un proveedor de tráfico (6.5). Solo en /motor/validar.

`GoogleRoutesProvider` (Routes API, `computeRoutes` con `routingPreference=TRAFFIC_AWARE`) se activa con
`BARRICAS_GOOGLE_MAPS_KEY`. Envía coordenadas a Google: con clientes reales, la página exige confirmarlo.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol

from .. import config

URL_ROUTES = "https://routes.googleapis.com/directions/v2:computeRoutes"


class TrafficProvider(Protocol):
    def leg_minutes(self, origen: tuple[float, float], destino: tuple[float, float], salida: datetime) -> float: ...


class GoogleRoutesProvider:
    def __init__(self, clave: str | None = None):
        self.clave = clave or config.settings.google_maps_key
        if not self.clave:
            raise ValueError("Falta BARRICAS_GOOGLE_MAPS_KEY")

    def leg_minutes(self, origen: tuple[float, float], destino: tuple[float, float], salida: datetime) -> float:  # pragma: no cover - red
        import httpx

        cuerpo = {
            "origin": {"location": {"latLng": {"latitude": origen[0], "longitude": origen[1]}}},
            "destination": {"location": {"latLng": {"latitude": destino[0], "longitude": destino[1]}}},
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_AWARE",
            "departureTime": salida.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        r = httpx.post(URL_ROUTES, json=cuerpo, timeout=30, headers={"X-Goog-Api-Key": self.clave, "X-Goog-FieldMask": "routes.duration,routes.distanceMeters"})
        r.raise_for_status()
        dur = r.json()["routes"][0]["duration"]  # «123s»
        return float(dur.rstrip("s")) / 60
