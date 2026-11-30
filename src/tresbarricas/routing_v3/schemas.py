"""Contrato de salida del optimizador v3 (`PlanV3`, sección 8.2)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ParadaPlan(BaseModel):
    orden: int
    vuelta: int = 1
    cliente: str
    nombre: str
    pedidos: list[int] = Field(default_factory=list)
    numeros: list[str] = Field(default_factory=list)
    cajas: int
    lat: float
    lon: float
    llegada: str  # hora prevista de llegada (HH:MM)
    inicio: str  # inicio del servicio (tras esperar si llega antes de la ventana)
    salida: str
    llegada_min: float
    ventana: str
    ventana_dura: bool
    ventana_ok: bool
    estado_ventana: str  # verde | ambar | rojo
    retraso_min: float = 0.0
    espera_min: float = 0.0
    minutos_aparcar: float
    minutos_servicio: float
    posicion_carga: int  # 1 = fondo de la furgoneta
    zbe: bool = False


class TramoPlan(BaseModel):
    desde: str
    hasta: str
    salida: str
    llegada: str
    minutos: float
    km: float
    franja: int
    coords: list[list[float]] = Field(default_factory=list)  # [[lon, lat], …]
    factores: list[float] = Field(default_factory=list)  # factor de tráfico por segmento de `coords`


class KpisPlan(BaseModel):
    km: float
    horas_conduccion: float
    horas_totales: float
    cajas: int
    paradas: int
    litros: float
    co2_kg: float
    coste_eur: float
    pct_ventanas: float | None
    minutos_espera: float
    minutos_retraso: float
    fin: str
    recarga: bool
    pasadas: int


class PlanV3Out(BaseModel):
    fecha: str
    ruta: str
    vehiculo: str
    vehiculo_nombre: str
    etiqueta: str
    capacidad: int
    salida: str
    fin_tipo: str
    version_motor: str
    perfil_trafico: str
    grafo: str
    grafo_sintetico: bool = False
    paradas: list[ParadaPlan] = Field(default_factory=list)
    tramos: list[TramoPlan] = Field(default_factory=list)
    kpis: KpisPlan
    orden_carga: list[list[str]] = Field(default_factory=list)  # por vuelta, del fondo a la puerta
    avisos: list[str] = Field(default_factory=list)
    no_servibles: list[dict] = Field(default_factory=list)
    aplazados: list[dict] = Field(default_factory=list)
    pasadas: list[dict] = Field(default_factory=list)
    algete: list[float] = Field(default_factory=list)  # [lat, lon]
    fin_punto: list[float] | None = None
