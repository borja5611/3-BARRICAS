"""H0 · Seguridad de datos: bloqueo entre comandos, copias de seguridad y secretos (v4, sección 2)."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tresbarricas import bloqueo, config, copias, db

ROOT = Path(__file__).resolve().parent.parent


def _escribir_estado(pid: int) -> Path:
    f = bloqueo.ruta_estado()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"pid": pid, "ciclo": 3, "etapa": "E4", "latido": time.time()}), encoding="utf-8")
    return f


@pytest.fixture()
def proceso_entrenar():
    """Proceso vivo cuya línea de comandos contiene «entrenar» (simula el entrenador)."""
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "entrenar"])
    try:
        yield p
    finally:
        p.kill()
        p.wait()
        if bloqueo.ruta_estado().exists():
            bloqueo.ruta_estado().unlink()


def test_bloqueo_con_pid_vivo(proceso_entrenar):
    _escribir_estado(proceso_entrenar.pid)
    info = bloqueo.entrenamiento_activo()
    assert info is not None and info.pid == proceso_entrenar.pid and info.etapa == "E4"
    puede, _ = bloqueo.comprobar_comando("mundo-v3", [], entrada=lambda _: "")
    assert not puede
    puede, _ = bloqueo.comprobar_comando("organizar", [])
    assert puede  # no es destructivo
    puede, resto = bloqueo.comprobar_comando("seed", ["--forzar"], entrada=lambda _: "SI")
    assert puede and resto == []
    puede, _ = bloqueo.comprobar_comando("seed", ["--forzar"], entrada=lambda _: "si")
    assert not puede  # hay que escribir SI exactamente


def test_bloqueo_con_pid_muerto():
    p = subprocess.Popen([sys.executable, "-c", "pass", "entrenar"])
    p.wait()
    _escribir_estado(p.pid)
    try:
        assert not bloqueo.pid_vivo(p.pid)
        assert bloqueo.entrenamiento_activo() is None
        assert bloqueo.comprobar_comando("mundo-v3", [])[0]
    finally:
        bloqueo.ruta_estado().unlink()


def test_proceso_vivo_que_no_entrena_no_bloquea():
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        _escribir_estado(p.pid)
        assert bloqueo.entrenamiento_activo() is None
    finally:
        p.kill()
        p.wait()
        bloqueo.ruta_estado().unlink()


def test_tasks_se_niega_con_codigo_2(proceso_entrenar):
    _escribir_estado(proceso_entrenar.pid)
    env = {**__import__("os").environ, "BARRICAS_DATA_DIR": str(config.settings.data_dir)}
    r = subprocess.run([sys.executable, str(ROOT / "tasks.py"), "mundo-v3"], capture_output=True, text=True,
                       env=env, timeout=120, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
    assert r.returncode == 2
    assert "entrenamiento en marcha" in r.stdout
    r = subprocess.run([sys.executable, str(ROOT / "tasks.py"), "entrenar", "--horas", "1"], capture_output=True,
                       text=True, env=env, timeout=120, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
    assert r.returncode == 2 and "Ya hay un entrenamiento" in r.stdout


def test_copia_base_consistente(tmp_path):
    base = tmp_path / "b.sqlite3"
    con = sqlite3.connect(base)
    con.execute("create table t(x)")
    con.execute("insert into t values (42)")
    con.commit()
    destino = copias.copia_base("prueba", base, motor=False)
    con.close()
    assert destino is not None and destino.parent == copias.dir_copias()
    assert "_prueba_b" in destino.name
    assert sqlite3.connect(destino).execute("select x from t").fetchone() == (42,)
    assert any(c.ruta == destino for c in copias.listar())


def test_mundo_v3_con_base_existente_deja_copia_y_no_borra(tmp_path, monkeypatch, mini_mundo_grafo_dir):
    from tresbarricas import world_v3

    base = tmp_path / "mundo.sqlite3"
    con = sqlite3.connect(base)
    con.execute("create table marca(x)")
    con.execute("insert into marca values ('dato que no se puede perder')")
    con.commit()
    con.close()
    monkeypatch.setenv("BARRICAS_DB_URL", f"sqlite:///{base.as_posix()}")
    config.reload_settings()
    antes = set(copias.dir_copias().glob("*_mundo-v3_mundo*.sqlite3")) if copias.dir_copias().exists() else set()
    try:
        copia = world_v3.preparar_base(reset=True)
        db.get_engine().dispose()
    finally:
        monkeypatch.undo()
        config.reload_settings()
    nuevas = set(copias.dir_copias().glob("*_mundo-v3_mundo*.sqlite3")) - antes
    assert copia is not None and copia in nuevas
    assert sqlite3.connect(copia).execute("select x from marca").fetchone() == ("dato que no se puede perder",)
    # La base nueva existe y ya no tiene la tabla vieja (se recreó aparte, la vieja no se borró)
    tablas = {r[0] for r in sqlite3.connect(base).execute("select name from sqlite_master where type='table'")}
    assert "marca" not in tablas and "plan_v3" in tablas


def test_secretos_generados_y_guardados():
    f = config.settings.data_dir / "secretos.json"
    assert f.exists()
    datos = json.loads(f.read_text(encoding="utf-8"))
    assert len(datos["secret_key"]) >= 48 and datos["secreto_clientes"] and datos["secreto_enlaces"]
    assert config.settings.secret_key == datos["secret_key"] != "cambia-esto-en-local"
    assert len({datos["secret_key"], datos["secreto_clientes"], datos["secreto_enlaces"]}) == 3


def test_gitignore_protege_copias_y_secretos():
    gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for p in ("data/copias/", "data/secretos.json", "data/acceso.json", "data/tunel.json"):
        assert p in gi
