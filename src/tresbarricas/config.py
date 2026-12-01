"""Configuración de 3-BARRICAS a partir de variables de entorno `BARRICAS_*` y de `.env`."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent.parent
DOCS_DIR = PROJECT_ROOT / "docs"


def _load_dotenv(path: Path) -> None:
    """Carga un `.env` sencillo (CLAVE=valor) sin pisar variables ya definidas."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    ai_provider: str
    anthropic_api_key: str
    anthropic_model: str
    secret_key: str
    sampling_rate: float
    confidence_threshold: float
    notify_provider: str
    demo_today: date
    data_dir: Path
    db_url: str
    solver_seconds: float
    solver_no_improvement: int
    mock_latency_ms: int
    mundo: str = "v3"
    whisper_model: str = "small"
    retencion_audio_dias: int = 30
    webhook_token: str = ""
    google_maps_key: str = ""
    # v4
    secreto_clientes: str = ""
    secreto_enlaces: str = ""
    modo: str = "demo"
    url_visor: str = ""
    portal_cliente: bool = True

    @property
    def seed_dir(self) -> Path:
        # Los CSV semilla son literales y viven siempre en el repositorio.
        return PROJECT_ROOT / "data" / "seed"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def outbox_dir(self) -> Path:
        return self.data_dir / "outbox"

    @property
    def albaranes_demo_dir(self) -> Path:
        return self.data_dir / "albaranes_demo"

    # --- v3 ---
    @property
    def osm_dir(self) -> Path:
        return self.data_dir / "osm"

    @property
    def grafo_dir(self) -> Path:
        """Grafo activo: el de OpenStreetMap si existe; `BARRICAS_GRAFO_DIR` lo fuerza (tests)."""
        forzado = os.environ.get("BARRICAS_GRAFO_DIR")
        return Path(forzado) if forzado else self.osm_dir / "grafo"

    @property
    def motor_dir(self) -> Path:
        return self.data_dir / "motor"

    @property
    def modelos_dir(self) -> Path:
        return self.data_dir / "modelos"

    @property
    def llamadas_dir(self) -> Path:
        return self.data_dir / "llamadas"


def load_settings() -> Settings:
    env = os.environ
    data_dir = Path(env.get("BARRICAS_DATA_DIR") or (PROJECT_ROOT / "data")).resolve()
    mundo = (env.get("BARRICAS_MUNDO", "v3") or "v3").lower()
    fichero_db = "tresbarricas_v3.sqlite3" if mundo == "v3" else "tresbarricas.sqlite3"
    db_url = env.get("BARRICAS_DB_URL") or f"sqlite:///{(data_dir / fichero_db).as_posix()}"
    from . import secretos

    sec = secretos.cargar(data_dir)
    return Settings(
        ai_provider=env.get("BARRICAS_AI_PROVIDER", "mock") or "mock",
        anthropic_api_key=env.get("ANTHROPIC_API_KEY", ""),
        anthropic_model=env.get("BARRICAS_ANTHROPIC_MODEL", "claude-haiku-5-5") or "claude-haiku-5-5",
        secret_key=sec["secret_key"],
        sampling_rate=float(env.get("BARRICAS_SAMPLING_RATE", "0.10") or 0.10),
        confidence_threshold=float(env.get("BARRICAS_CONFIDENCE_THRESHOLD", "0.80") or 0.80),
        notify_provider=env.get("BARRICAS_NOTIFY_PROVIDER", "outbox") or "outbox",
        demo_today=date.fromisoformat(env.get("BARRICAS_DEMO_TODAY", "2026-11-30") or "2026-11-30"),
        data_dir=data_dir,
        db_url=db_url,
        solver_seconds=float(env.get("BARRICAS_SOLVER_SECONDS", "10") or 10),
        solver_no_improvement=int(env.get("BARRICAS_SOLVER_NO_IMPROVEMENT", "2000") or 2000),
        mock_latency_ms=int(env.get("BARRICAS_MOCK_LATENCY_MS", "400") or 400),
        mundo=mundo,
        whisper_model=env.get("BARRICAS_WHISPER_MODEL", "small") or "small",
        retencion_audio_dias=int(env.get("BARRICAS_RETENCION_AUDIO_DIAS", "30") or 30),
        webhook_token=env.get("BARRICAS_WEBHOOK_TOKEN", "") or "",
        google_maps_key=env.get("BARRICAS_GOOGLE_MAPS_KEY", "") or "",
        secreto_clientes=sec["secreto_clientes"],
        secreto_enlaces=sec["secreto_enlaces"],
        modo=(env.get("BARRICAS_MODO", "demo") or "demo").lower(),
        url_visor=(env.get("BARRICAS_URL_VISOR", "") or "").rstrip("/"),
        portal_cliente=(env.get("BARRICAS_PORTAL_CLIENTE", "1") or "1") not in {"0", "no", "false"},
    )


settings = load_settings()


def reload_settings() -> Settings:
    """Vuelve a leer el entorno (usado por los tests)."""
    global settings
    settings = load_settings()
    return settings


def get_settings() -> Settings:
    return settings


def today() -> date:
    """«Hoy» de la demo (`BARRICAS_DEMO_TODAY`)."""
    return settings.demo_today


def now() -> datetime:
    """Fecha de la demo con la hora real del reloj local (zona Europe/Madrid del equipo)."""
    wall = datetime.now()
    return datetime.combine(settings.demo_today, wall.time().replace(microsecond=0))
