"""Entrenador de larga duración (11.2): `python tasks.py entrenar --horas N [--reanudar] [--nucleos N]`.

- Ciclos E1–E6 hasta agotar las horas; cada ciclo guarda un punto de control en
  `data/motor/checkpoints/<marca>/` (modelos `.joblib`, calendario `.json`, métricas) y `--reanudar` sigue
  desde el último (calendario en curso, temperatura del recocido y nº de ciclo).
- Evita que Windows se suspenda mientras entrena (`SetThreadExecutionState`); lo restaura al terminar o con Ctrl+C.
- Registro línea a línea en `data/motor/entrenamiento.jsonl`.
- `--nucleos`: por defecto nº de núcleos − 1 (`ProcessPoolExecutor` para resolver días simulados).
- Al final de cada ciclo, si el aspirante mejora con significación (E6), se crea una `version_motor` en
  estado `aspirante`. **Nunca se promueve sola**: lo decide la gerencia en /motor.
- v4: latido cada 60 s desde un hilo (`entrenando.json` con pid, sesión, inicio, latido, ciclo, etapa y
  progreso de la etapa), registro con sesión y hora, `--hasta-estancar` y `--noche` (sección 11).
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from .. import config, db
from . import etapas

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def dir_motor() -> Path:
    return config.settings.motor_dir


def ruta_registro() -> Path:
    return dir_motor() / "entrenamiento.jsonl"


def ruta_bloqueo() -> Path:
    return dir_motor() / "entrenando.json"


def dir_checkpoints() -> Path:
    return dir_motor() / "checkpoints"


def _mantener_despierto(activo: bool) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        estado = (ES_CONTINUOUS | ES_SYSTEM_REQUIRED) if activo else ES_CONTINUOUS
        ctypes.windll.kernel32.SetThreadExecutionState(estado)
    except Exception:  # noqa: BLE001 - sin efecto si no se puede
        pass


MB_POR_PROCESO = 400


def memoria_libre_mb() -> float | None:
    """Memoria virtual libre (Windows, `GlobalMemoryStatusEx`); None en otros sistemas."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        class Estado(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        e = Estado()
        e.dwLength = ctypes.sizeof(Estado)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e))
        return min(e.ullAvailPhys, e.ullAvailPageFile) / 2**20
    except Exception:  # noqa: BLE001
        return None


def limitar_por_memoria(nucleos: int) -> int:
    """Núcleos − 1 por defecto, pero sin pedir más procesos de los que caben en la memoria libre."""
    libre = memoria_libre_mb()
    if libre is None:
        return nucleos
    return max(1, min(nucleos, int(libre * 0.7 // MB_POR_PROCESO)))


SESION: str | None = None
LATIDO_S = 60
VIVO_S = 5 * 60
CICLOS_ESTANCADO = 3
MENSAJE_ESTANCADO = "Sin margen de mejora con los datos actuales; vuelve a entrenar cuando haya datos nuevos"


def _registrar(linea: dict) -> None:
    ruta_registro().parent.mkdir(parents=True, exist_ok=True)
    linea = {"sesion": SESION, "ts": datetime.now().isoformat(timespec="seconds"), **linea}
    with ruta_registro().open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(linea, ensure_ascii=False, default=str) + "\n")


class Latido:
    """Escribe `entrenando.json` cada 60 s y al cambiar de etapa (11.15)."""

    def __init__(self, base: dict):
        self.estado = dict(base)
        self.ciclo_obj = None
        self._parar = threading.Event()
        self._hilo = threading.Thread(target=self._bucle, daemon=True)

    def escribir(self, **cambios) -> None:
        self.estado.update(cambios)
        prog = getattr(self.ciclo_obj, "progreso", None)
        if prog is not None:
            self.estado["progreso_etapa"] = round(float(prog), 3)
        self.estado["latido"] = time.time()
        try:
            ruta_bloqueo().write_text(json.dumps(self.estado), encoding="utf-8")
        except OSError:
            pass

    def _bucle(self) -> None:
        while not self._parar.wait(LATIDO_S):
            self.escribir()

    def iniciar(self) -> None:
        self.escribir()
        self._hilo.start()

    def parar(self) -> None:
        self._parar.set()


def leer_registro() -> list[dict]:
    if not ruta_registro().exists():
        return []
    out = []
    for linea in ruta_registro().read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(linea))
        except ValueError:
            continue
    return out


def ultimo_checkpoint() -> Path | None:
    d = dir_checkpoints()
    if not d.exists():
        return None
    cands = sorted(p for p in d.iterdir() if (p / "estado.json").exists())
    return cands[-1] if cands else None


def estado_entrenador() -> dict:
    """Para /motor (11.15): «en marcha» si el PID vive y el latido tiene menos de 5 min; «colgado» si vive con el
    latido viejo; «parado» si no hay proceso."""
    from .. import bloqueo

    b = ruta_bloqueo()
    if b.exists():
        try:
            info = json.loads(b.read_text(encoding="utf-8"))
            vivo = bloqueo.pid_vivo(int(info.get("pid", 0)))
            reciente = time.time() - float(info.get("latido", 0)) < VIVO_S
            situacion = "en marcha" if (vivo and reciente) else ("colgado" if vivo else "parado")
            fin = float(info["inicio"]) + float(info["horas"]) * 3600
            return {**info, "situacion": situacion, "en_marcha": situacion == "en marcha",
                    "horas_hechas": round((time.time() - float(info["inicio"])) / 3600, 2),
                    "horas_restantes": max(0.0, round((fin - time.time()) / 3600, 2))}
        except (ValueError, KeyError, OSError):
            pass
    return {"en_marcha": False, "situacion": "parado"}


def _fin_noche(ahora: datetime) -> datetime:
    """Siguiente 07:00 (el modo --noche entrena de 22:00 a 07:00)."""
    fin = ahora.replace(hour=7, minute=0, second=0, microsecond=0)
    return fin if ahora < fin else fin + timedelta(days=1)


def entrenar(horas: float, reanudar: bool = False, nucleos: int = 0, cfg: etapas.ConfigEntreno | None = None, red: bool = True,
             max_ciclos: int | None = None, hasta_estancar: bool = False, noche: bool = False, espera=time.sleep) -> dict:
    global SESION
    from .. import bloqueo

    otro = bloqueo.entrenamiento_activo(excluir_pid=os.getpid())
    if otro is not None:
        print(f"Ya hay un entrenamiento en marcha (PID {otro.pid}). No se lanza otro.", flush=True)
        raise SystemExit(2)
    cfg = cfg or etapas.ConfigEntreno()
    pedidos = nucleos or max(1, (os.cpu_count() or 2) - 1)
    nucleos = limitar_por_memoria(pedidos)
    if nucleos < pedidos:
        print(f"Se usan {nucleos} procesos de {pedidos}: no hay memoria libre para más (unos {MB_POR_PROCESO} MB por proceso).", flush=True)
    estado: dict = {"ciclo": 0}
    if reanudar and (cp := ultimo_checkpoint()) is not None:
        estado = json.loads((cp / "estado.json").read_text(encoding="utf-8"))
        print(f"Reanudando desde {cp.name} (ciclo {estado.get('ciclo', 0)})", flush=True)
    if noche:
        ahora = datetime.now()
        if 7 <= ahora.hour < 22:
            inicio_noche = ahora.replace(hour=22, minute=0, second=0, microsecond=0)
            print(f"Modo noche: el entrenamiento empezará a las 22:00 ({(inicio_noche - ahora).seconds // 60} min).", flush=True)
            espera((inicio_noche - ahora).total_seconds())
    inicio = time.time()
    limite_s = horas * 3600
    if noche:
        limite_s = min(limite_s, (_fin_noche(datetime.now()) - datetime.now()).total_seconds())
    SESION = datetime.now().strftime("%Y%m%d-%H%M%S")
    modo = "--noche" if noche else ("--hasta-estancar" if hasta_estancar else "--horas")
    dir_motor().mkdir(parents=True, exist_ok=True)
    _mantener_despierto(True)
    latido = Latido({"pid": os.getpid(), "sesion": SESION, "inicio": inicio, "horas": round(limite_s / 3600, 3), "ciclo": estado.get("ciclo", 0),
                     "etapa": "inicio", "progreso_etapa": 0.0, "modo": modo})
    latido.iniciar()
    ciclos = 0
    estancados = 0
    resumen: dict = {}
    motivo_fin = "horas agotadas"
    try:
        while True:
            estado["ciclo"] = int(estado.get("ciclo", 0)) + 1
            n = estado["ciclo"]
            ahora = datetime.now()
            dir_ciclo = dir_checkpoints() / f"{ahora:%Y%m%d-%H%M%S}-c{n:04d}"
            dir_ciclo.mkdir(parents=True, exist_ok=True)
            executor = None
            if nucleos > 1:
                from concurrent.futures import ProcessPoolExecutor

                executor = ProcessPoolExecutor(max_workers=nucleos)
            ciclo = etapas.Ciclo(numero=n, dir=dir_ciclo, cfg=cfg, nucleos=nucleos, red=red, limite=inicio + limite_s, executor=executor)
            latido.ciclo_obj = ciclo
            latido.escribir(ciclo=n, etapa="E1")
            print(f"Ciclo {n}", flush=True)
            with db.session_scope() as s:
                dias = etapas.dias_historia(s)
                reservadas = etapas.semanas_reservadas(dias, cfg.semanas_reservadas)
                pasos = [
                    ("E1", lambda: etapas.e1_trafico(s, ciclo)),
                    ("E2", lambda: etapas.e2_tramos(s, ciclo, reservadas)),
                    ("E3", lambda: etapas.e3_demanda(s, ciclo, reservadas)),
                    ("base", lambda: _base(s, ciclo)),
                    ("E4", lambda: etapas.e4_calendario(s, ciclo, estado)),
                    ("E5", lambda: etapas.e5_optimizador(s, ciclo)),
                    ("E6", lambda: etapas.e6_evaluacion(s, ciclo, reservadas, ahora)),
                ]
                for nombre, fn in pasos:
                    t0 = datetime.now()
                    ciclo.progreso = 0.0
                    latido.escribir(etapa=nombre)
                    metricas = fn()
                    ciclo.metricas[nombre] = metricas
                    if nombre != "base":
                        _registrar({"ciclo": n, "etapa": nombre, "inicio": t0.isoformat(timespec="seconds"), "fin": datetime.now().isoformat(timespec="seconds"), "metricas": metricas})
                        print(f"  {nombre}: {json.dumps(metricas, ensure_ascii=False, default=str)[:300]}", flush=True)
            if executor is not None:
                executor.shutdown(wait=True, cancel_futures=True)
            (dir_ciclo / "metricas.json").write_text(json.dumps(ciclo.metricas, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
            (dir_ciclo / "estado.json").write_text(json.dumps(estado, ensure_ascii=False, default=str), encoding="utf-8")
            resumen = ciclo.metricas
            ciclos += 1
            # 11.18: tres ciclos seguidos sin aspirante y sin mejorar el mejor calendario conocido → parar
            sin_aspirante = not (ciclo.metricas.get("E6") or {}).get("aspirante_creado")
            sin_mejora_e4 = not (ciclo.metricas.get("E4") or {}).get("mejora_conocido")
            estancados = estancados + 1 if (sin_aspirante and sin_mejora_e4) else 0
            if hasta_estancar and estancados >= CICLOS_ESTANCADO:
                motivo_fin = "estancado"
                print(MENSAJE_ESTANCADO, flush=True)
                _registrar({"ciclo": n, "etapa": "fin", "metricas": {"motivo": MENSAJE_ESTANCADO}})
                break
            if max_ciclos is not None and ciclos >= max_ciclos:
                motivo_fin = "ciclos"
                break
            if time.time() - inicio >= limite_s:
                break
    except KeyboardInterrupt:
        motivo_fin = "interrumpido"
        print("Entrenamiento interrumpido (Ctrl+C). El último punto de control queda guardado.", flush=True)
    finally:
        latido.parar()
        _mantener_despierto(False)
        if ruta_bloqueo().exists():
            ruta_bloqueo().unlink()  # fichero de estado en vivo (no son datos)
    print(f"Entrenamiento terminado: {ciclos} ciclos en {(time.time() - inicio) / 3600:.2f} h", flush=True)
    return {"ciclos": ciclos, "ultimo": resumen, "motivo": motivo_fin, "sesion": SESION}


def _base(session, ciclo: etapas.Ciclo) -> dict:
    ciclo.base = etapas.construir_base(session, ciclo.correccion)
    return {"clientes": len(ciclo.base.clientes)}
