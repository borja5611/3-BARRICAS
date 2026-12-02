"""Modelo de datos de 3-BARRICAS (contrato de la sección 5).

Los nombres de tabla y columna del dominio están en español, tal como fija la especificación.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

Money = Numeric(12, 2)

# ---------------------------------------------------------------------------
# Estados (enums como cadenas)
# ---------------------------------------------------------------------------

PEDIDO_ESTADOS = [
    "BORRADOR",
    "RECIBIDO",
    "PENDIENTE_CONFIRMACION",
    "CONFIRMADO",
    "PLANIFICADO",
    "EN_RUTA",
    "ENTREGADO",
    "ENTREGADO_CON_INCIDENCIA",
    "NO_ENTREGADO",
    "RECHAZADO",
]
PEDIDO_CANALES = ["portal", "whatsapp", "audio", "email", "telefono", "comercial"]

DOCUMENTO_ESTADOS = [
    "RECIBIDO",
    "EXTRAIDO",
    "ERROR_EXTRACCION",
    "VALIDADO_AUTOMATICO",
    "EN_MUESTREO",
    "PENDIENTE_REVISION",
    "CONFIRMADO",
    "CORREGIDO",
    "RECHAZADO",
]
CATEGORIAS_INCIDENCIA = {
    "CAMPO_AUSENTE": "Campo ausente",
    "FORMATO_INCORRECTO": "Formato incorrecto",
    "DATO_NO_CONCORDANTE": "Dato no concordante",
    "INFORMACION_INCOMPLETA": "Información incompleta",
    "DOCUMENTO_REVISION": "Documento que requiere revisión",
}

# ---------------------------------------------------------------------------
# 5.1 Maestros
# ---------------------------------------------------------------------------


class Bodega(Base):
    __tablename__ = "bodega"
    codigo: Mapped[str] = mapped_column(String(8), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    origen: Mapped[str] = mapped_column(String(120))
    descripcion_corta: Mapped[str] = mapped_column(String(255))
    exclusiva_madrid: Mapped[str] = mapped_column(String(32), default="por_confirmar")
    orden: Mapped[int] = mapped_column(Integer)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)

    articulos: Mapped[list[Articulo]] = relationship(back_populates="bodega")


class Zona(Base):
    __tablename__ = "zona"
    codigo: Mapped[str] = mapped_column(String(8), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    urbana: Mapped[bool] = mapped_column(Boolean)
    zbe_centro: Mapped[bool] = mapped_column(Boolean)


class ZonaDia(Base):
    __tablename__ = "zona_dia"
    zona_codigo: Mapped[str] = mapped_column(ForeignKey("zona.codigo"), primary_key=True)
    dia_semana: Mapped[int] = mapped_column(Integer, primary_key=True)


class Tarifa(Base):
    __tablename__ = "tarifa"
    codigo: Mapped[str] = mapped_column(String(8), primary_key=True)
    descripcion: Mapped[str] = mapped_column(String(120))
    descuento_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))


class FormaPago(Base):
    __tablename__ = "forma_pago"
    codigo: Mapped[str] = mapped_column(String(16), primary_key=True)
    descripcion: Mapped[str] = mapped_column(String(120))


class Cliente(Base):
    __tablename__ = "cliente"
    codigo: Mapped[str] = mapped_column(String(8), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(160))
    tipo: Mapped[str] = mapped_column(String(32))
    zona_codigo: Mapped[str] = mapped_column(ForeignKey("zona.codigo"))
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    ventana_inicio: Mapped[str] = mapped_column(String(5))
    ventana_fin: Mapped[str] = mapped_column(String(5))
    cajas_media: Mapped[int] = mapped_column(Integer)
    prob_pedido: Mapped[float] = mapped_column(Float)
    acceso: Mapped[str] = mapped_column(String(16))
    forma_pago: Mapped[str] = mapped_column(ForeignKey("forma_pago.codigo"))
    tarifa: Mapped[str] = mapped_column(ForeignKey("tarifa.codigo"))
    telefono_whatsapp: Mapped[str] = mapped_column(String(32))
    email: Mapped[str] = mapped_column(String(160))
    alta: Mapped[date] = mapped_column(Date)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    acepta_avisos: Mapped[bool] = mapped_column(Boolean, default=False)

    zona: Mapped[Zona] = relationship()
    tarifa_obj: Mapped[Tarifa] = relationship(foreign_keys=[tarifa])


class Articulo(Base):
    __tablename__ = "articulo"
    codigo: Mapped[str] = mapped_column(String(5), primary_key=True)
    bodega_codigo: Mapped[str] = mapped_column(ForeignKey("bodega.codigo"))
    denominacion: Mapped[str] = mapped_column(String(160))
    tipo: Mapped[str] = mapped_column(String(16))
    uds_por_bulto: Mapped[int] = mapped_column(Integer)
    precio_base: Mapped[Decimal] = mapped_column(Money)
    iva: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    activo: Mapped[bool] = mapped_column(Boolean, default=True)

    bodega: Mapped[Bodega] = relationship(back_populates="articulos")


class Vehiculo(Base):
    __tablename__ = "vehiculo"
    codigo: Mapped[str] = mapped_column(String(8), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    capacidad_cajas: Mapped[int] = mapped_column(Integer)
    etiqueta_dgt: Mapped[str] = mapped_column(String(8))
    jornada_inicio: Mapped[str] = mapped_column(String(5))
    jornada_fin: Mapped[str] = mapped_column(String(5))
    hipotetico: Mapped[bool] = mapped_column(Boolean, default=False)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    # v4 (H8, 10.6): documentación del vehículo (sin métricas por conductor)
    matricula: Mapped[str] = mapped_column(String(16), default="", server_default="")
    itv_hasta: Mapped[date | None] = mapped_column(Date, nullable=True)
    seguro_hasta: Mapped[date | None] = mapped_column(Date, nullable=True)


class Parametro(Base):
    __tablename__ = "parametro"
    clave: Mapped[str] = mapped_column(String(64), primary_key=True)
    valor: Mapped[str] = mapped_column(String(64))
    unidad: Mapped[str] = mapped_column(String(32))
    descripcion: Mapped[str] = mapped_column(String(255))


class Usuario(Base):
    __tablename__ = "usuario"
    usuario: Mapped[str] = mapped_column(String(32), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(160))
    rol: Mapped[str] = mapped_column(String(32))
    cliente_codigo: Mapped[str | None] = mapped_column(ForeignKey("cliente.codigo"), nullable=True)
    vehiculo_codigo: Mapped[str | None] = mapped_column(ForeignKey("vehiculo.codigo"), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    password_salt: Mapped[str] = mapped_column(String(64))
    # v4 (H2): doble factor, baja lógica, cambio obligatorio de clave y último acceso
    activo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    totp_secreto: Mapped[str | None] = mapped_column(String(255), nullable=True)
    totp_activo: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    totp_recuperacion: Mapped[list | None] = mapped_column(JSON, nullable=True)
    debe_cambiar_clave: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    ultimo_acceso: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class IntentoLogin(Base):
    """v4 (4.3): intentos de entrada al panel para limitar fallos por IP y usuario."""

    __tablename__ = "intento_login"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, index=True)
    ip: Mapped[str] = mapped_column(String(64))
    usuario: Mapped[str] = mapped_column(String(64))
    ok: Mapped[bool] = mapped_column(Boolean, default=False)
    motivo: Mapped[str] = mapped_column(String(32), default="")


# ---------------------------------------------------------------------------
# 5.2 Comercial y pedidos
# ---------------------------------------------------------------------------


class MensajeEntrante(Base):
    __tablename__ = "mensaje_entrante"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    canal: Mapped[str] = mapped_column(String(16))
    remitente: Mapped[str] = mapped_column(String(160))
    recibido_en: Mapped[datetime] = mapped_column(DateTime)
    texto: Mapped[str] = mapped_column(Text)
    adjunto: Mapped[str | None] = mapped_column(String(255), nullable=True)
    estado: Mapped[str] = mapped_column(String(16), default="nuevo")
    interpretacion_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    pedido_id: Mapped[int | None] = mapped_column(ForeignKey("pedido.id"), nullable=True)


class Pedido(Base):
    __tablename__ = "pedido"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    numero: Mapped[str] = mapped_column(String(16), unique=True)
    cliente_codigo: Mapped[str] = mapped_column(ForeignKey("cliente.codigo"))
    canal: Mapped[str] = mapped_column(String(16))
    mensaje_id: Mapped[int | None] = mapped_column(
        ForeignKey("mensaje_entrante.id", use_alter=True), nullable=True
    )
    creado_en: Mapped[datetime] = mapped_column(DateTime)
    fecha_entrega: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    estado: Mapped[str] = mapped_column(String(32), index=True)
    urgente: Mapped[bool] = mapped_column(Boolean, default=False)
    total_cajas: Mapped[int] = mapped_column(Integer, default=0)
    importe_base: Mapped[Decimal] = mapped_column(Money, default=Decimal("0.00"))
    confirmado_por: Mapped[str | None] = mapped_column(String(32), nullable=True)
    confirmado_en: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    observaciones: Mapped[str] = mapped_column(Text, default="")

    cliente: Mapped[Cliente] = relationship()
    lineas: Mapped[list[LineaPedido]] = relationship(
        back_populates="pedido", cascade="all, delete-orphan", order_by="LineaPedido.id"
    )


class LineaPedido(Base):
    __tablename__ = "linea_pedido"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedido.id"), index=True)
    articulo_codigo: Mapped[str] = mapped_column(ForeignKey("articulo.codigo"))
    bultos: Mapped[int] = mapped_column(Integer)
    unidades: Mapped[int] = mapped_column(Integer)
    precio_unidad: Mapped[Decimal] = mapped_column(Money)
    importe: Mapped[Decimal] = mapped_column(Money)

    pedido: Mapped[Pedido] = relationship(back_populates="lineas")
    articulo: Mapped[Articulo] = relationship()


class IncidenciaPedido(Base):
    __tablename__ = "incidencia_pedido"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pedido_id: Mapped[int | None] = mapped_column(ForeignKey("pedido.id"), nullable=True)
    mensaje_id: Mapped[int | None] = mapped_column(ForeignKey("mensaje_entrante.id"), nullable=True)
    regla: Mapped[str] = mapped_column(String(16))
    severidad: Mapped[str] = mapped_column(String(16))
    mensaje: Mapped[str] = mapped_column(Text)
    estado: Mapped[str] = mapped_column(String(16), default="abierta")
    resuelta_por: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resuelta_en: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AltaCliente(Base):
    __tablename__ = "alta_cliente"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fecha: Mapped[datetime] = mapped_column(DateTime)
    nombre_local: Mapped[str] = mapped_column(String(160))
    tipo: Mapped[str] = mapped_column(String(32))
    contacto: Mapped[str] = mapped_column(String(160))
    telefono: Mapped[str] = mapped_column(String(32))
    email: Mapped[str] = mapped_column(String(160))
    direccion: Mapped[str] = mapped_column(String(255))
    municipio: Mapped[str] = mapped_column(String(120))
    mensaje: Mapped[str] = mapped_column(Text, default="")
    acepta_privacidad: Mapped[bool] = mapped_column(Boolean)
    estado: Mapped[str] = mapped_column(String(16), default="nueva")
    asignada_a: Mapped[str | None] = mapped_column(String(32), nullable=True)


class TareaComercial(Base):
    __tablename__ = "tarea_comercial"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cliente_codigo: Mapped[str | None] = mapped_column(String(8), nullable=True)
    tipo: Mapped[str] = mapped_column(String(16))
    motivo: Mapped[str] = mapped_column(Text)
    creada_en: Mapped[datetime] = mapped_column(DateTime)
    estado: Mapped[str] = mapped_column(String(16), default="abierta")
    responsable: Mapped[str] = mapped_column(String(32), default="comercial")
    nota: Mapped[str] = mapped_column(Text, default="")


# ---------------------------------------------------------------------------
# 5.3 Entrega y documentos
# ---------------------------------------------------------------------------


class PlanReparto(Base):
    __tablename__ = "plan_reparto"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fecha: Mapped[date] = mapped_column(Date, index=True)
    escenario_id: Mapped[int | None] = mapped_column(ForeignKey("escenario.id"), nullable=True)
    estado: Mapped[str] = mapped_column(String(16), default="borrador")
    aprobado_por: Mapped[str | None] = mapped_column(String(32), nullable=True)
    aprobado_en: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    paradas: Mapped[list[Parada]] = relationship(
        back_populates="plan",
        cascade="all, delete-orphan",
        order_by="(Parada.vehiculo_codigo, Parada.vuelta, Parada.orden)",
    )


class Parada(Base):
    __tablename__ = "parada"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan_reparto.id"), index=True)
    vehiculo_codigo: Mapped[str | None] = mapped_column(String(8), nullable=True)
    vuelta: Mapped[int] = mapped_column(Integer, default=1)
    orden: Mapped[int] = mapped_column(Integer, default=0)
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedido.id"))
    cliente_codigo: Mapped[str] = mapped_column(ForeignKey("cliente.codigo"))
    llegada_prevista: Mapped[str | None] = mapped_column(String(5), nullable=True)
    franja_aviso_inicio: Mapped[str | None] = mapped_column(String(5), nullable=True)
    franja_aviso_fin: Mapped[str | None] = mapped_column(String(5), nullable=True)
    estado: Mapped[str] = mapped_column(String(32), default="pendiente")
    llegada_real: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    salida_real: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    plan: Mapped[PlanReparto] = relationship(back_populates="paradas")
    pedido: Mapped[Pedido] = relationship()
    cliente: Mapped[Cliente] = relationship()


class Entrega(Base):
    __tablename__ = "entrega"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    parada_id: Mapped[int] = mapped_column(ForeignKey("parada.id"), index=True)
    receptor_nombre: Mapped[str] = mapped_column(String(160))
    firma_png: Mapped[str] = mapped_column(String(255))
    foto: Mapped[str | None] = mapped_column(String(255), nullable=True)
    cajas_entregadas: Mapped[int] = mapped_column(Integer)
    observaciones: Mapped[str] = mapped_column(Text, default="")
    incidencia: Mapped[str] = mapped_column(String(16), default="ninguna")
    registrada_por: Mapped[str] = mapped_column(String(32))
    registrada_en: Mapped[datetime] = mapped_column(DateTime)

    parada: Mapped[Parada] = relationship()


class Documento(Base):
    __tablename__ = "documento"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fichero: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    origen: Mapped[str] = mapped_column(String(16))
    recibido_en: Mapped[datetime] = mapped_column(DateTime)
    estado: Mapped[str] = mapped_column(String(32), index=True)
    proveedor_ia: Mapped[str] = mapped_column(String(32))
    extraccion_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    normalizado_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    confianza_media: Mapped[float | None] = mapped_column(Float, nullable=True)
    tiempo_proceso_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    en_muestreo: Mapped[bool] = mapped_column(Boolean, default=False)
    cerrado_por: Mapped[str | None] = mapped_column(String(32), nullable=True)
    cerrado_en: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    incidencias: Mapped[list[Incidencia]] = relationship(
        back_populates="documento", cascade="all, delete-orphan", order_by="Incidencia.id"
    )
    correcciones: Mapped[list[Correccion]] = relationship(
        cascade="all, delete-orphan", order_by="Correccion.id"
    )


class Incidencia(Base):
    __tablename__ = "incidencia"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    documento_id: Mapped[int] = mapped_column(ForeignKey("documento.id"), index=True)
    regla: Mapped[str] = mapped_column(String(4))
    categoria: Mapped[str] = mapped_column(String(32))
    severidad: Mapped[str] = mapped_column(String(16))
    campo: Mapped[str] = mapped_column(String(64))
    mensaje: Mapped[str] = mapped_column(Text)
    valor_leido: Mapped[str | None] = mapped_column(String(255), nullable=True)
    valor_esperado: Mapped[str | None] = mapped_column(String(255), nullable=True)
    estado: Mapped[str] = mapped_column(String(16), default="abierta")
    resuelta_por: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resuelta_en: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolucion: Mapped[str | None] = mapped_column(String(255), nullable=True)

    documento: Mapped[Documento] = relationship(back_populates="incidencias")


class Correccion(Base):
    __tablename__ = "correccion"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    documento_id: Mapped[int] = mapped_column(ForeignKey("documento.id"), index=True)
    campo: Mapped[str] = mapped_column(String(64))
    valor_anterior: Mapped[str | None] = mapped_column(String(255), nullable=True)
    valor_nuevo: Mapped[str | None] = mapped_column(String(255), nullable=True)
    usuario: Mapped[str] = mapped_column(String(32))
    fecha: Mapped[datetime] = mapped_column(DateTime)


class AlbaranValidado(Base):
    __tablename__ = "albaran_validado"
    documento_id: Mapped[int] = mapped_column(ForeignKey("documento.id"), primary_key=True)
    numero: Mapped[str] = mapped_column(String(32))
    fecha: Mapped[date | None] = mapped_column(Date, nullable=True)
    cliente_codigo: Mapped[str | None] = mapped_column(String(8), nullable=True)
    forma_pago: Mapped[str | None] = mapped_column(String(16), nullable=True)
    total_bultos: Mapped[int] = mapped_column(Integer)
    total_unidades: Mapped[int] = mapped_column(Integer)
    importe_base: Mapped[Decimal] = mapped_column(Money)
    firma_presente: Mapped[bool] = mapped_column(Boolean)
    propuesta_abono: Mapped[bool] = mapped_column(Boolean, default=False)
    validado_por: Mapped[str] = mapped_column(String(32))
    validado_en: Mapped[datetime] = mapped_column(DateTime)


class LineaValidada(Base):
    __tablename__ = "linea_validada"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    documento_id: Mapped[int] = mapped_column(ForeignKey("documento.id"), index=True)
    orden: Mapped[int] = mapped_column(Integer)
    articulo_codigo: Mapped[str | None] = mapped_column(String(5), nullable=True)
    denominacion: Mapped[str | None] = mapped_column(String(160), nullable=True)
    bultos: Mapped[int] = mapped_column(Integer)
    unidades: Mapped[int] = mapped_column(Integer)
    precio_unidad: Mapped[Decimal] = mapped_column(Money)
    importe: Mapped[Decimal] = mapped_column(Money)


# ---------------------------------------------------------------------------
# 5.4 Logística e historial
# ---------------------------------------------------------------------------


class EntregaHistorica(Base):
    __tablename__ = "entrega_historica"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fecha: Mapped[date] = mapped_column(Date, index=True)
    cliente_codigo: Mapped[str] = mapped_column(String(8), index=True)
    vehiculo_codigo: Mapped[str] = mapped_column(String(8))
    cajas: Mapped[int] = mapped_column(Integer)
    llegada: Mapped[str] = mapped_column(String(5))
    minutos_servicio: Mapped[float] = mapped_column(Float)
    km_tramo: Mapped[float] = mapped_column(Float)
    incidencia: Mapped[str | None] = mapped_column(String(32), nullable=True)


class Escenario(Base):
    __tablename__ = "escenario"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    tipo: Mapped[str] = mapped_column(String(32))
    fecha_inicio: Mapped[date] = mapped_column(Date)
    dias: Mapped[int] = mapped_column(Integer)
    factor_demanda: Mapped[float] = mapped_column(Float)
    vehiculos: Mapped[list] = mapped_column(JSON)
    creado_por: Mapped[str] = mapped_column(String(32))
    creado_en: Mapped[datetime] = mapped_column(DateTime)
    resultado_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    estado: Mapped[str] = mapped_column(String(32), default="calculado")
    aprobado_por: Mapped[str | None] = mapped_column(String(32), nullable=True)
    aprobado_en: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


# ---------------------------------------------------------------------------
# 5.5 Avisos y gobernanza
# ---------------------------------------------------------------------------


class Notificacion(Base):
    __tablename__ = "notificacion"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cliente_codigo: Mapped[str | None] = mapped_column(String(8), nullable=True, index=True)
    canal: Mapped[str] = mapped_column(String(16), default="whatsapp")
    plantilla: Mapped[str] = mapped_column(String(16))
    categoria_meta: Mapped[str] = mapped_column(String(16), default="utility")
    texto: Mapped[str] = mapped_column(Text)
    creada_en: Mapped[datetime] = mapped_column(DateTime)
    estado: Mapped[str] = mapped_column(String(32))
    relacion: Mapped[str] = mapped_column(String(64), default="")


class RegistroActividad(Base):
    __tablename__ = "registro_actividad"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fecha: Mapped[datetime] = mapped_column(DateTime, index=True)
    usuario: Mapped[str] = mapped_column(String(32))
    accion: Mapped[str] = mapped_column(String(64))
    objeto: Mapped[str] = mapped_column(String(128))
    detalle_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class ConsultaAsistente(Base):
    __tablename__ = "consulta_asistente"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fecha: Mapped[datetime] = mapped_column(DateTime)
    usuario: Mapped[str] = mapped_column(String(32))
    pregunta: Mapped[str] = mapped_column(Text)
    herramientas_usadas: Mapped[list | None] = mapped_column(JSON, nullable=True)
    respuesta: Mapped[str] = mapped_column(Text)
    proveedor: Mapped[str] = mapped_column(String(32))


# ---------------------------------------------------------------------------
# v3 · Motor de rutas con IA (sección 5 de la v3: únicas tablas nuevas)
# ---------------------------------------------------------------------------


class RutaPlantilla(Base):
    __tablename__ = "ruta_plantilla"
    codigo: Mapped[str] = mapped_column(String(16), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(120))
    vehiculo_codigo: Mapped[str] = mapped_column(String(8))
    conductor_usuario: Mapped[str] = mapped_column(String(32))
    activa: Mapped[bool] = mapped_column(Boolean, default=True)


class ClienteDia(Base):
    __tablename__ = "cliente_dia"
    cliente_codigo: Mapped[str] = mapped_column(String(8), primary_key=True)
    dia_semana: Mapped[int] = mapped_column(Integer, primary_key=True)
    ruta_codigo: Mapped[str] = mapped_column(String(16))
    origen: Mapped[str] = mapped_column(String(8), default="manual")  # manual | motor
    version_calendario: Mapped[int] = mapped_column(Integer, default=1)


class NodoCliente(Base):
    __tablename__ = "nodo_cliente"
    cliente_codigo: Mapped[str] = mapped_column(String(8), primary_key=True)
    nodo_osm: Mapped[int] = mapped_column(Integer)  # int64 en SQLite
    lat_snap: Mapped[float] = mapped_column(Float)
    lon_snap: Mapped[float] = mapped_column(Float)
    distancia_snap_m: Mapped[float] = mapped_column(Float)


class PlanV3(Base):
    __tablename__ = "plan_v3"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fecha: Mapped[date] = mapped_column(Date, index=True)
    ruta_codigo: Mapped[str] = mapped_column(String(16), index=True)
    version_motor: Mapped[str] = mapped_column(String(64))
    salida: Mapped[str] = mapped_column(String(5))
    fin_tipo: Mapped[str] = mapped_column(String(16))  # almacen | ultima_parada | punto
    estado: Mapped[str] = mapped_column(String(16), default="borrador")  # borrador | aprobado | en_curso | cerrado
    kpis_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    geometria_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    orden_carga_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    aprobado_por: Mapped[str | None] = mapped_column(String(32), nullable=True)
    aprobado_en: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # v4: el estado de ejecución reutiliza `estado` (en_curso = en ruta, cerrado = terminado)
    salida_real_ts: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    paradas: Mapped[list[ParadaV3]] = relationship(back_populates="plan", cascade="all, delete-orphan", order_by="ParadaV3.orden")


class ParadaV3(Base):
    __tablename__ = "parada_v3"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan_v3.id"), index=True)
    orden: Mapped[int] = mapped_column(Integer)
    pedido_id: Mapped[int | None] = mapped_column(ForeignKey("pedido.id"), nullable=True)
    cliente_codigo: Mapped[str] = mapped_column(String(8))
    cajas: Mapped[int] = mapped_column(Integer)
    llegada_prevista: Mapped[str] = mapped_column(String(5))
    salida_prevista: Mapped[str] = mapped_column(String(5))
    ventana_ok: Mapped[bool] = mapped_column(Boolean, default=True)
    minutos_aparcar: Mapped[float] = mapped_column(Float)
    minutos_servicio: Mapped[float] = mapped_column(Float)
    llegada_real: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # v4: llegada_real_ts
    salida_real: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    estado: Mapped[str] = mapped_column(String(32), default="pendiente")  # pendiente|en_curso|entregada|parcial|no_entregada
    # v4 (H6, 8.1): ejecución en ruta desde el móvil
    entregada_ts: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cajas_entregadas: Mapped[int | None] = mapped_column(Integer, nullable=True)
    motivo_no_entrega: Mapped[str | None] = mapped_column(String(32), nullable=True)
    origen_marca: Mapped[str | None] = mapped_column(String(16), nullable=True)  # token|conductor|oficina|cierre_qr
    marca_ts_cliente: Mapped[str | None] = mapped_column(String(40), nullable=True)  # idempotencia (parada, ts_cliente)
    foto_entrega: Mapped[str | None] = mapped_column(String(255), nullable=True)

    plan: Mapped[PlanV3] = relationship(back_populates="paradas")


class TramoReal(Base):
    __tablename__ = "tramo_real"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fecha: Mapped[date] = mapped_column(Date, index=True)
    ruta_codigo: Mapped[str] = mapped_column(String(16))
    desde: Mapped[str] = mapped_column(String(8))  # cliente o ALG
    hasta: Mapped[str] = mapped_column(String(8))
    salida_real: Mapped[datetime] = mapped_column(DateTime)
    llegada_real: Mapped[datetime] = mapped_column(DateTime)
    minutos_previstos: Mapped[float] = mapped_column(Float)
    minutos_reales: Mapped[float] = mapped_column(Float)
    km_previstos: Mapped[float] = mapped_column(Float)
    franja: Mapped[int] = mapped_column(Integer)
    # v4 (11.9): procedencia del tramo y perfil con el que se calculó el previsto
    origen: Mapped[str] = mapped_column(String(16), default="sintetico", server_default="sintetico")  # sintetico|entrega|gps|anulado
    perfil_ref: Mapped[str] = mapped_column(String(80), default="", server_default="")


class OrdenHabitual(Base):
    __tablename__ = "orden_habitual"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fecha: Mapped[date] = mapped_column(Date, index=True)
    ruta_codigo: Mapped[str] = mapped_column(String(16))
    secuencia_json: Mapped[list] = mapped_column(JSON)
    registrado_por: Mapped[str] = mapped_column(String(32))


class Llamada(Base):
    __tablename__ = "llamada"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fichero: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    origen: Mapped[str] = mapped_column(String(16))  # carpeta | subida | webhook
    telefono: Mapped[str | None] = mapped_column(String(32), nullable=True)
    recibida_en: Mapped[datetime] = mapped_column(DateTime)
    duracion_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    transcripcion: Mapped[str | None] = mapped_column(Text, nullable=True)
    segmentos_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    clasificacion: Mapped[str | None] = mapped_column(String(16), nullable=True)  # pedido | consulta | queja | otro
    mensaje_id: Mapped[int | None] = mapped_column(ForeignKey("mensaje_entrante.id"), nullable=True)
    estado: Mapped[str] = mapped_column(String(16), default="nueva")  # nueva | transcrita | interpretada | error


class VersionMotor(Base):
    __tablename__ = "version_motor"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nombre: Mapped[str] = mapped_column(String(64))
    creada_en: Mapped[datetime] = mapped_column(DateTime)
    componentes_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    metricas_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    estado: Mapped[str] = mapped_column(String(16), default="aspirante")  # aspirante | campeon | retirado
    promovida_por: Mapped[str | None] = mapped_column(String(32), nullable=True)
    promovida_en: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Prospecto(Base):
    __tablename__ = "prospecto"
    osm_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(200))
    tipo: Mapped[str] = mapped_column(String(32))
    cocina: Mapped[str] = mapped_column(String(120), default="")
    municipio: Mapped[str] = mapped_column(String(120), default="")
    direccion: Mapped[str] = mapped_column(String(255), default="")
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    web: Mapped[str] = mapped_column(String(255), default="")
    telefono_publico: Mapped[str] = mapped_column(String(64), default="")
    horario: Mapped[str] = mapped_column(String(255), default="")
    puntuacion: Mapped[float] = mapped_column(Float, default=0.0)
    ruta_sugerida: Mapped[str | None] = mapped_column(String(16), nullable=True)
    dia_sugerido: Mapped[int | None] = mapped_column(Integer, nullable=True)
    desvio_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    estado: Mapped[str] = mapped_column(String(16), default="nuevo")  # nuevo | contactado | descartado | cliente
    nota: Mapped[str] = mapped_column(Text, default="")


# ---------------------------------------------------------------------------
# v4 · Panel, QR del conductor, entregas y GPS (sección 18: tablas nuevas)
# ---------------------------------------------------------------------------


class EnlaceConductor(Base):
    """Enlace firmado del conductor (7.5). Se guarda el SHA-256 del token, nunca el token."""

    __tablename__ = "enlace_conductor"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan_v3.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), index=True)
    creado_ts: Mapped[float] = mapped_column(Float)
    caduca_ts: Mapped[float] = mapped_column(Float)
    revocado_ts: Mapped[float | None] = mapped_column(Float, nullable=True)
    creado_por: Mapped[str] = mapped_column(String(32))
    ultimo_uso_ts: Mapped[float | None] = mapped_column(Float, nullable=True)
    prueba: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")


class PosicionGps(Base):
    """Posición del vehículo durante el reparto (9.2). Asociada al plan y al vehículo, nunca a una persona."""

    __tablename__ = "posicion_gps"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan_v3.id"), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime, index=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    precision_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    velocidad_kmh: Mapped[float | None] = mapped_column(Float, nullable=True)
    rumbo: Mapped[float | None] = mapped_column(Float, nullable=True)
    simulada: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")  # traza de demo (H13)


class CargaParada(Base):
    """Casilla «cargado» de cada parada en la preparación de la carga (10.4)."""

    __tablename__ = "carga_parada"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plan_v3.id"), index=True)
    parada_id: Mapped[int] = mapped_column(ForeignKey("parada_v3.id"), unique=True)
    cargado_ts: Mapped[datetime] = mapped_column(DateTime)
    usuario: Mapped[str] = mapped_column(String(32))
    anulado_ts: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # desmarcada (no se borra)


class EnlaceCliente(Base):
    """Enlace de acceso de un solo uso al área de clientes (13): se guarda el SHA-256, nunca el token."""

    __tablename__ = "enlace_cliente"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(160), index=True)
    usuario: Mapped[str | None] = mapped_column(String(32), nullable=True)
    token_hash: Mapped[str] = mapped_column(String(64), index=True)
    creado_ts: Mapped[float] = mapped_column(Float)
    usado_ts: Mapped[float | None] = mapped_column(Float, nullable=True)
