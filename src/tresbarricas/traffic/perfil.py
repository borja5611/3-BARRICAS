"""Franjas de 15 min y perfiles de tráfico (7.1–7.2).

Factor f ∈ (0, 1] que multiplica la velocidad libre de cada arista según su grupo (rápida, principal,
local), su anillo (A0–A3), el tipo de día y la franja de 15 min (96 franjas; 0 = 00:00).

El perfil por defecto es un **supuesto ilustrativo** (tabla 7.2, literal) que se sustituye por el perfil
aprendido de los datos abiertos de Madrid (7.3) y por la corrección con tramos reales (7.4).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np

from .. import config

N_FRANJAS = 96
TIPOS_DIA = ["laborable", "sabado", "festivo"]
GRUPOS = ["rapida", "principal", "local"]
ANILLOS = ["A0", "A1", "A2", "A3"]
VERSION_DEFECTO = "trafico-defecto"

# Bandas de la tabla 7.2: (inicio, fin) en franjas de 15 min
BANDAS = [(24, 28), (28, 32), (32, 38), (38, 44), (44, 54), (54, 60), (60, 68)]
TABLA_7_2 = {
    ("rapida", "A0"): [0.85, 0.60, 0.45, 0.65, 0.75, 0.65, 0.70, 0.90],
    ("rapida", "A1"): [0.90, 0.65, 0.50, 0.70, 0.80, 0.70, 0.75, 0.95],
    ("rapida", "A2"): [0.95, 0.70, 0.60, 0.80, 0.85, 0.80, 0.80, 1.00],
    ("rapida", "A3"): [1.00, 0.85, 0.80, 0.90, 0.95, 0.90, 0.90, 1.00],
    ("principal", "A0"): [0.80, 0.60, 0.50, 0.60, 0.60, 0.55, 0.60, 0.85],
    ("principal", "A1"): [0.85, 0.65, 0.55, 0.65, 0.65, 0.60, 0.65, 0.90],
    ("principal", "A2"): [0.90, 0.75, 0.65, 0.75, 0.75, 0.70, 0.75, 0.95],
    ("principal", "A3"): [0.95, 0.85, 0.80, 0.85, 0.85, 0.80, 0.85, 1.00],
    ("local", "A0"): [0.85, 0.70, 0.60, 0.65, 0.65, 0.60, 0.65, 0.90],
    ("local", "A1"): [0.90, 0.75, 0.65, 0.70, 0.70, 0.65, 0.70, 0.95],
    ("local", "A2"): [0.95, 0.80, 0.75, 0.80, 0.80, 0.75, 0.80, 1.00],
    ("local", "A3"): [1.00, 0.90, 0.85, 0.90, 0.90, 0.85, 0.90, 1.00],
}
# Festivos nacionales de fecha fija (los domingos también cuentan como festivo)
FESTIVOS_FIJOS = {(1, 1), (1, 6), (5, 1), (8, 15), (10, 12), (11, 1), (12, 6), (12, 8), (12, 25)}


def franja_de_minuto(minuto: float) -> int:
    return int(max(0, min(N_FRANJAS - 1, minuto // 15)))


def hhmm_franja(franja: int) -> str:
    m = franja * 15
    return f"{m // 60:02d}:{m % 60:02d}"


def tipo_dia(d: date) -> str:
    if d.weekday() == 6 or (d.month, d.day) in FESTIVOS_FIJOS:
        return "festivo"
    if d.weekday() == 5:
        return "sabado"
    return "laborable"


@dataclass
class Perfil:
    version: str
    # factores[tipo, grupo, anillo, franja]
    factores: np.ndarray
    fuente: str = "Supuesto ilustrativo (tabla 7.2)"
    atribucion: str = ""
    muestras: np.ndarray | None = None  # nº de muestras por celda (perfil Madrid)
    puntos: int = 0
    extra: dict = field(default_factory=dict)

    def tabla(self, tipo: str = "laborable") -> np.ndarray:
        """grupo × anillo × franja para un tipo de día."""
        return self.factores[TIPOS_DIA.index(tipo)]

    def factor(self, grupo: int, anillo: int, franja: int, tipo: str = "laborable") -> float:
        return float(self.factores[TIPOS_DIA.index(tipo), grupo, anillo, franja])

    def factores_aristas(self, grupo: np.ndarray, anillo: np.ndarray, franja: int, tipo: str = "laborable") -> np.ndarray:
        return self.tabla(tipo)[:, :, franja][grupo.astype(np.int64), anillo.astype(np.int64)]

    def celdas_con_datos(self) -> int:
        return int((self.muestras > 0).sum()) if self.muestras is not None else 0

    def to_json(self) -> dict:
        celdas = {
            t: {g: {a: [round(float(x), 4) for x in self.factores[ti, gi, ai]] for ai, a in enumerate(ANILLOS)} for gi, g in enumerate(GRUPOS)}
            for ti, t in enumerate(TIPOS_DIA)
        }
        out = {"version": self.version, "fuente": self.fuente, "atribucion": self.atribucion, "franjas": N_FRANJAS, "celdas": celdas, "puntos": self.puntos, **self.extra}
        if self.muestras is not None:
            out["muestras"] = {
                t: {g: {a: [int(x) for x in self.muestras[ti, gi, ai]] for ai, a in enumerate(ANILLOS)} for gi, g in enumerate(GRUPOS)}
                for ti, t in enumerate(TIPOS_DIA)
            }
        return out

    @classmethod
    def from_json(cls, data: dict) -> Perfil:
        f = np.zeros((3, 3, 4, N_FRANJAS))
        m = None
        for ti, t in enumerate(TIPOS_DIA):
            for gi, g in enumerate(GRUPOS):
                for ai, a in enumerate(ANILLOS):
                    f[ti, gi, ai] = data["celdas"][t][g][a]
        if "muestras" in data:
            m = np.zeros((3, 3, 4, N_FRANJAS), dtype=np.int64)
            for ti, t in enumerate(TIPOS_DIA):
                for gi, g in enumerate(GRUPOS):
                    for ai, a in enumerate(ANILLOS):
                        m[ti, gi, ai] = data["muestras"][t][g][a]
        extra = {k: v for k, v in data.items() if k not in {"version", "fuente", "atribucion", "franjas", "celdas", "muestras", "puntos"}}
        return cls(data["version"], f, data.get("fuente", ""), data.get("atribucion", ""), m, int(data.get("puntos", 0)), extra)


def perfil_defecto() -> Perfil:
    f = np.ones((3, 3, 4, N_FRANJAS))
    lab = f[0]
    for gi, g in enumerate(GRUPOS):
        for ai, a in enumerate(ANILLOS):
            valores = TABLA_7_2[(g, a)]
            lab[gi, ai, :] = valores[-1]  # resto
            for (ini, fin), v in zip(BANDAS, valores[:-1], strict=True):
                lab[gi, ai, ini:fin] = v
    f[1] = np.minimum(1.0, lab + 0.15)  # sábado
    f[2] = 1.0  # festivo
    return Perfil(VERSION_DEFECTO, f)


def dir_trafico() -> Path:
    return config.settings.motor_dir / "trafico"


def huella(perfil: Perfil) -> str:
    """Hash corto (8) de los factores del perfil: identifica un perfil aunque compartan mes (v4, 11.14)."""
    import hashlib

    return hashlib.sha256(np.round(np.asarray(perfil.factores, dtype=float), 4).tobytes()).hexdigest()[:8]


def guardar(perfil: Perfil, nombre: str | None = None) -> Path:
    d = dir_trafico()
    d.mkdir(parents=True, exist_ok=True)
    path = d / (nombre or f"{perfil.version.replace('trafico-', 'perfil_')}.json")
    path.write_text(json.dumps(perfil.to_json(), ensure_ascii=False), encoding="utf-8")
    return path


def guardar_versionado(perfil: Perfil, etiqueta: str) -> Path:
    """`perfil_madrid_<AAAAMM>_<hash8>.json`; nunca sobrescribe: si ya existe el mismo, se reutiliza (11.14).
    La versión del perfil pasa a ser `trafico-madrid-<AAAAMM>-<hash8>`. El campeón no cambia: un perfil nuevo
    solo entra a través de un aspirante y su promoción."""
    h = huella(perfil)
    perfil.version = f"trafico-madrid-{etiqueta}-{h}"
    path = dir_trafico() / f"perfil_madrid_{etiqueta}_{h}.json"
    if path.exists():
        return path
    return guardar(perfil, path.name)


def fichero_de_version(version: str) -> Path | None:
    """Fichero de un perfil por su versión (`trafico-madrid-202610` o `trafico-madrid-202610-ab12cd34`)."""
    if not version or not version.startswith("trafico-madrid-"):
        return None
    resto = version.removeprefix("trafico-madrid-").replace("-", "_")
    f = dir_trafico() / f"perfil_madrid_{resto}.json"
    return f if f.exists() else None


def guardar_defecto() -> Path:
    return guardar(perfil_defecto(), "perfil_defecto.json")


def cargar(path: Path) -> Perfil:
    return Perfil.from_json(json.loads(path.read_text(encoding="utf-8")))


def perfil_activo() -> Perfil:
    """El perfil Madrid más reciente si existe; si no, el perfil por defecto (sección 7)."""
    d = dir_trafico()
    madrid = sorted(d.glob("perfil_madrid_*.json")) if d.exists() else []
    if madrid:
        try:
            return cargar(madrid[-1])
        except (OSError, KeyError, ValueError):  # pragma: no cover - fichero dañado
            pass
    return perfil_defecto()
