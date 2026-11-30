"""Reglas deterministas R01–R13 sobre el JSON normalizado. Ninguna llama a la IA."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from difflib import SequenceMatcher

from sqlalchemy.orm import Session

from ... import utils
from ...models import Articulo, Cliente
from ...orders.common import precio_para
from .normalize import comparable


@dataclass
class Hallazgo:
    regla: str
    categoria: str
    severidad: str
    campo: str
    mensaje: str
    valor_leido: str | None = None
    valor_esperado: str | None = None

    def dict(self) -> dict:
        return asdict(self)


def _s(v) -> str | None:
    return None if v is None else str(v)


def _entero_positivo(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def evaluar(
    session: Session,
    data: dict,
    recibido_en: datetime,
    umbral: float,
) -> tuple[list[Hallazgo], bool]:
    """Devuelve (hallazgos, propuesta_abono)."""
    out: list[Hallazgo] = []

    # R13 primero: si salta, no se ejecutan las demás
    if data.get("calidad_imagen") != "suficiente" or data.get("tipo_documento") != "albaran":
        out.append(
            Hallazgo(
                "R13",
                "DOCUMENTO_REVISION",
                "bloqueante",
                "documento",
                "Imagen insuficiente o documento no reconocido: pedir nueva captura",
                f"{data.get('tipo_documento')}/{data.get('calidad_imagen')}",
                "albaran/suficiente",
            )
        )
        return out, False

    cab = data.get("cabecera") or {}
    lineas = data.get("lineas") or []

    # R01
    if not cab.get("numero"):
        out.append(Hallazgo("R01", "CAMPO_AUSENTE", "bloqueante", "cabecera.numero", "No se encuentra el número de albarán"))

    # R02
    fecha = cab.get("fecha")
    if not fecha:
        out.append(Hallazgo("R02", "CAMPO_AUSENTE", "bloqueante", "cabecera.fecha", "Fecha ausente o imposible: (vacía)"))
    else:
        try:
            f = date.fromisoformat(fecha)
            ref = recibido_en.date()
            if f > ref + timedelta(days=1) or f < ref - timedelta(days=60):
                raise ValueError
        except ValueError:
            out.append(
                Hallazgo("R02", "FORMATO_INCORRECTO", "bloqueante", "cabecera.fecha", f"Fecha ausente o imposible: {fecha}", _s(fecha))
            )

    # R03
    cliente = session.get(Cliente, cab.get("cliente")) if cab.get("cliente") else None
    if cliente is None or not cliente.activo:
        out.append(
            Hallazgo(
                "R03",
                "DATO_NO_CONCORDANTE",
                "bloqueante",
                "cabecera.cliente",
                f"El cliente {cab.get('cliente')} no existe o está inactivo",
                _s(cab.get("cliente")),
            )
        )
        cliente = None

    linea_ok: list[bool] = []
    for i, linea in enumerate(lineas):
        n = i + 1
        ok = True
        cod = linea.get("cod")
        art = None
        # R04
        if cod is None:
            out.append(
                Hallazgo("R04", "CAMPO_AUSENTE", "bloqueante", f"lineas[{i}].cod", f"Línea {n}: código (vacío) no está en el catálogo")
            )
            ok = False
        else:
            art = session.get(Articulo, cod)
            if art is None or not art.activo:
                out.append(
                    Hallazgo(
                        "R04",
                        "DATO_NO_CONCORDANTE",
                        "bloqueante",
                        f"lineas[{i}].cod",
                        f"Línea {n}: código {cod} no está en el catálogo",
                        _s(cod),
                    )
                )
                ok = False
                art = None
        # R05
        if art is not None:
            sim = SequenceMatcher(None, comparable(linea.get("art")), comparable(art.denominacion)).ratio()
            if sim < 0.80:
                out.append(
                    Hallazgo(
                        "R05",
                        "DATO_NO_CONCORDANTE",
                        "aviso",
                        f"lineas[{i}].art",
                        f"Línea {n}: la denominación no corresponde al código",
                        _s(linea.get("art")),
                        art.denominacion,
                    )
                )
        bultos, uds = linea.get("bultos"), linea.get("uds")
        # R07
        cantidades_ok = _entero_positivo(bultos) and _entero_positivo(uds)
        if not cantidades_ok:
            out.append(
                Hallazgo(
                    "R07",
                    "FORMATO_INCORRECTO",
                    "bloqueante",
                    f"lineas[{i}].bultos",
                    f"Línea {n}: cantidades no válidas",
                    f"{bultos}/{uds}",
                )
            )
            ok = False
        # R06
        if art is not None and cantidades_ok and uds != bultos * art.uds_por_bulto:
            out.append(
                Hallazgo(
                    "R06",
                    "DATO_NO_CONCORDANTE",
                    "bloqueante",
                    f"lineas[{i}].uds",
                    f"Línea {n}: {uds} uds no cuadran con {bultos} bultos de {art.uds_por_bulto}",
                    _s(uds),
                    _s(bultos * art.uds_por_bulto),
                )
            )
            ok = False
        linea_ok.append(ok)

    # R08
    if cliente is not None and cab.get("forma_pago") and cab.get("forma_pago") != cliente.forma_pago:
        out.append(
            Hallazgo(
                "R08",
                "DATO_NO_CONCORDANTE",
                "aviso",
                "cabecera.forma_pago",
                f"Forma de pago {cab.get('forma_pago')} distinta de la ficha ({cliente.forma_pago}): avisar a administración",
                cab.get("forma_pago"),
                cliente.forma_pago,
            )
        )

    # R09 (solo si todas las líneas son válidas: si no, el total no es comprobable)
    importe = (data.get("totales") or {}).get("importe")
    if importe is not None and lineas and all(linea_ok):
        calculado = Decimal("0")
        for linea in lineas:
            art = session.get(Articulo, linea["cod"])
            pu = precio_para(session, cliente, art)
            calculado += utils.money(pu * int(linea["uds"]))
        if abs(Decimal(str(importe)) - calculado) > Decimal("0.02"):
            out.append(
                Hallazgo(
                    "R09",
                    "DATO_NO_CONCORDANTE",
                    "bloqueante",
                    "totales.importe",
                    f"Los totales no cuadran: leído {utils.num_es(importe, 2)}, calculado {utils.num_es(calculado, 2)}",
                    _s(importe),
                    _s(calculado),
                )
            )

    # R10
    if not (data.get("firma") or {}).get("presente"):
        out.append(Hallazgo("R10", "INFORMACION_INCOMPLETA", "bloqueante", "firma.presente", "Falta la firma del cliente"))

    # R11
    propuesta_abono = False
    for texto in data.get("anotaciones") or []:
        propuesta_abono = True
        out.append(
            Hallazgo(
                "R11",
                "INFORMACION_INCOMPLETA",
                "aviso",
                "anotaciones",
                f'Anotación manuscrita: "{texto}". Se propone abono',
                texto,
            )
        )

    # R12
    for campo, c in sorted((data.get("confianza") or {}).items()):
        if c is not None and float(c) < umbral:
            out.append(
                Hallazgo(
                    "R12",
                    "INFORMACION_INCOMPLETA",
                    "bloqueante",
                    campo,
                    f"Lectura dudosa en {campo} (confianza {utils.num_es(c, 2)})",
                    _s(c),
                )
            )
    return out, propuesta_abono
