"""Enlaces firmados del conductor (v4, sección 7.5, capa B).

Token `itsdangerous.URLSafeTimedSerializer` con `secreto_enlaces`, sal `conductor-v4` y carga
`{plan_id, ruta, fecha, vehiculo, e}` (`e` = id del enlace). Caduca a las `enlace_conductor_horas` (18).
En `enlace_conductor` se guarda el SHA-256 del token, nunca el token: el servidor puede volver a firmarlo
con la marca de tiempo guardada (`creado_ts`) para mostrar el QR otra vez, y quien no tenga el secreto no.
Token inválido, caducado, revocado o manipulado → `None` (la ruta responde 404 neutro).
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from datetime import datetime

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from itsdangerous.timed import TimestampSigner
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, config, utils
from ..models import EnlaceConductor, PlanV3, RutaPlantilla

SAL = "conductor-v4"


class _FirmaFija(TimestampSigner):
    """Firmante con marca de tiempo fija (la de creación), para poder reproducir el mismo token."""

    instante: int = 0

    def get_timestamp(self) -> int:
        return self.instante or int(time.time())


def _serializador(instante: int | None = None) -> URLSafeTimedSerializer:
    class Firma(_FirmaFija):
        pass

    Firma.instante = int(instante or 0)
    return URLSafeTimedSerializer(config.settings.secreto_enlaces, salt=SAL, signer=Firma)


def huella(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def horas(session: Session) -> float:
    return float(utils.param(session, "enlace_conductor_horas", "18") or 18)


def _carga(plan: PlanV3, enlace_id: int, session: Session) -> dict:
    rp = session.get(RutaPlantilla, plan.ruta_codigo)
    return {"plan_id": plan.id, "ruta": plan.ruta_codigo, "fecha": plan.fecha.isoformat(), "vehiculo": rp.vehiculo_codigo if rp else "", "e": enlace_id}


def token_de(session: Session, enlace: EnlaceConductor) -> str:
    plan = session.get(PlanV3, enlace.plan_id)
    return _serializador(int(enlace.creado_ts)).dumps(_carga(plan, enlace.id, session))


def crear(session: Session, plan: PlanV3, usuario: str, minutos: float | None = None, prueba: bool = False) -> tuple[EnlaceConductor, str]:
    ahora = int(time.time())
    duracion = (minutos * 60) if minutos else horas(session) * 3600
    e = EnlaceConductor(plan_id=plan.id, token_hash="", creado_ts=ahora, caduca_ts=ahora + duracion, creado_por=usuario, prueba=prueba)
    session.add(e)
    session.flush()
    token = token_de(session, e)
    e.token_hash = huella(token)
    audit.log(session, usuario, "crear_enlace_conductor", f"plan_v3:{plan.id}", enlace=e.id, prueba=prueba)
    session.flush()
    return e, token


def vigente(session: Session, plan: PlanV3) -> EnlaceConductor | None:
    ahora = time.time()
    return session.scalar(
        select(EnlaceConductor).where(EnlaceConductor.plan_id == plan.id, EnlaceConductor.revocado_ts.is_(None),
                                      EnlaceConductor.caduca_ts > ahora, EnlaceConductor.prueba.is_(False))
        .order_by(EnlaceConductor.id.desc())
    )


def token_vigente(session: Session, plan: PlanV3) -> str | None:
    e = vigente(session, plan)
    return token_de(session, e) if e else None


def validar(session: Session, token: str, marcar_uso: bool = True) -> tuple[PlanV3, EnlaceConductor] | None:
    try:
        datos = _serializador().loads(token, max_age=int(48 * 3600))
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(datos, dict):
        return None
    e = session.get(EnlaceConductor, int(datos.get("e", 0) or 0))
    if e is None or e.token_hash != huella(token) or e.revocado_ts is not None or time.time() > e.caduca_ts:
        return None
    plan = session.get(PlanV3, e.plan_id)
    if plan is None or plan.id != datos.get("plan_id"):
        return None
    if marcar_uso:
        e.ultimo_uso_ts = time.time()
        session.flush()
    return plan, e


def revocar(session: Session, enlace_id: int, usuario: str) -> bool:
    e = session.get(EnlaceConductor, enlace_id)
    if e is None or e.revocado_ts is not None:
        return False
    e.revocado_ts = time.time()
    audit.log(session, usuario, "revocar_enlace_conductor", f"plan_v3:{e.plan_id}", enlace=e.id)
    session.flush()
    return True


def revocar_plan(session: Session, plan: PlanV3, usuario: str) -> int:
    n = 0
    for e in session.scalars(select(EnlaceConductor).where(EnlaceConductor.plan_id == plan.id, EnlaceConductor.revocado_ts.is_(None))):
        n += int(revocar(session, e.id, usuario))
    return n


@dataclass
class Fila:
    id: int
    ruta: str
    fecha: str
    creado: str
    caduca: str
    ultimo_uso: str | None
    prueba: bool


def _f(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts).strftime("%d/%m %H:%M") if ts else None


def activos(session: Session) -> list[Fila]:
    ahora = time.time()
    out = []
    for e in session.scalars(select(EnlaceConductor).where(EnlaceConductor.revocado_ts.is_(None), EnlaceConductor.caduca_ts > ahora).order_by(EnlaceConductor.id.desc())):
        p = session.get(PlanV3, e.plan_id)
        out.append(Fila(e.id, p.ruta_codigo if p else "?", p.fecha.strftime("%d/%m/%Y") if p else "", _f(e.creado_ts) or "", _f(e.caduca_ts) or "", _f(e.ultimo_uso_ts), e.prueba))
    return out
