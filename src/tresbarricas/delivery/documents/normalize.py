"""Normalización previa a las reglas (v1, 8.4). Cada cambio queda en `_normalizaciones`."""

from __future__ import annotations

import copy
import re
from datetime import datetime

from ... import utils


def norm_codigo(valor):
    if valor is None:
        return None
    s = re.sub(r"[\s.\-]", "", str(valor))
    if not s:
        return None
    if not s.isdigit():
        cand = s.replace("O", "0").replace("o", "0").replace("I", "1").replace("l", "1").replace("S", "5")
        if cand.isdigit() and len(cand) <= 5:
            s = cand
    if s.isdigit() and len(s) < 5:
        s = s.zfill(5)
    return s


def norm_denominacion(valor):
    if valor is None:
        return None
    return re.sub(r"\s+", " ", str(valor)).strip().upper()


def comparable(valor: str | None) -> str:
    """Mayúsculas sin tildes para comparar denominaciones."""
    return utils.sin_tildes(norm_denominacion(valor) or "")


def norm_cantidad(valor):
    if valor is None:
        return None
    if isinstance(valor, str):
        v = valor.strip().replace(",", ".")
        try:
            valor = float(v)
        except ValueError:
            return valor
    if isinstance(valor, float) and valor.is_integer():
        return int(valor)
    return valor


def norm_cliente(valor):
    if valor is None:
        return None
    return re.sub(r"\s+", "", str(valor)).upper() or None


def norm_forma_pago(valor):
    if valor is None:
        return None
    s = str(valor).strip().upper()
    m = re.fullmatch(r"(?:GIRO|G)[\s\-]*(30|60)", s)
    if m:
        return f"GIRO-{m.group(1)}"
    return s


def norm_fecha(valor):
    if valor is None:
        return None
    s = str(valor).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return s  # se deja tal cual; R02 lo marcará


def norm_importe(valor):
    if valor is None:
        return None
    if isinstance(valor, str):
        try:
            valor = float(valor.strip().replace(".", "").replace(",", ".") if "," in valor else valor.strip())
        except ValueError:
            return valor
    return round(float(valor), 2)


def normalizar(extraccion: dict) -> dict:
    data = copy.deepcopy(extraccion)
    cambios: list[dict] = []

    def apply(path: str, antes, despues):
        if antes != despues:
            cambios.append({"campo": path, "antes": antes, "despues": despues})
        return despues

    cab = data.setdefault("cabecera", {})
    cab["cliente"] = apply("cabecera.cliente", cab.get("cliente"), norm_cliente(cab.get("cliente")))
    cab["forma_pago"] = apply("cabecera.forma_pago", cab.get("forma_pago"), norm_forma_pago(cab.get("forma_pago")))
    cab["fecha"] = apply("cabecera.fecha", cab.get("fecha"), norm_fecha(cab.get("fecha")))
    if cab.get("numero") is not None:
        cab["numero"] = apply("cabecera.numero", cab.get("numero"), str(cab["numero"]).strip() or None)
    for i, linea in enumerate(data.get("lineas", [])):
        linea["cod"] = apply(f"lineas[{i}].cod", linea.get("cod"), norm_codigo(linea.get("cod")))
        linea["art"] = apply(f"lineas[{i}].art", linea.get("art"), norm_denominacion(linea.get("art")))
        linea["bultos"] = apply(f"lineas[{i}].bultos", linea.get("bultos"), norm_cantidad(linea.get("bultos")))
        linea["uds"] = apply(f"lineas[{i}].uds", linea.get("uds"), norm_cantidad(linea.get("uds")))
    tot = data.setdefault("totales", {})
    tot["importe"] = apply("totales.importe", tot.get("importe"), norm_importe(tot.get("importe")))
    # Solo se muestran las normalizaciones con efecto real (no las de tipo float→int idénticas)
    data["_normalizaciones"] = [
        c for c in cambios if not (isinstance(c["antes"], (int, float)) and c["antes"] == c["despues"])
    ]
    return data
