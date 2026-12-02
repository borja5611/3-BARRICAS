"""Fixtures comunes: base de datos temporal sembrada una vez y copiada por test. Sin red."""

from __future__ import annotations

import itertools
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="tresbarricas_tests_"))
os.environ["BARRICAS_DATA_DIR"] = str(_TMP / "data")
os.environ["BARRICAS_DB_URL"] = f"sqlite:///{(_TMP / 'template.sqlite3').as_posix()}"
os.environ["BARRICAS_AI_PROVIDER"] = "mock"
os.environ["BARRICAS_NOTIFY_PROVIDER"] = "outbox"
os.environ["BARRICAS_DEMO_TODAY"] = "2026-11-30"
os.environ["BARRICAS_MOCK_LATENCY_MS"] = "0"
os.environ["BARRICAS_SOLVER_SECONDS"] = "3"
os.environ["BARRICAS_SOLVER_NO_IMPROVEMENT"] = "300"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["BARRICAS_VIGILAR_LLAMADAS"] = "0"
os.environ["BARRICAS_ORGANIZAR_AUTO"] = "0"
os.environ["BARRICAS_WEBHOOK_TOKEN"] = "token-de-prueba"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from tresbarricas import config, db  # noqa: E402

config.reload_settings()
TEMPLATE = _TMP / "template.sqlite3"
_counter = itertools.count()


def _build_template() -> Path:
    from tresbarricas import seed

    db.configure(f"sqlite:///{TEMPLATE.as_posix()}")
    seed.seed(reset=True)
    try:
        from tresbarricas import history
    except ImportError:  # pragma: no cover - fases tempranas
        history = None
    if history is not None and hasattr(history, "generate"):
        with db.session_scope() as s:
            history.generate(s)
    db.get_engine().dispose()
    return TEMPLATE


@pytest.fixture(scope="session")
def template_db() -> Path:
    return _build_template()


@pytest.fixture()
def fresh_db(template_db) -> Path:
    """Copia limpia de la base sembrada para cada test."""
    target = _TMP / f"test_{next(_counter)}.sqlite3"
    shutil.copyfile(template_db, target)
    db.configure(f"sqlite:///{target.as_posix()}")
    yield target
    db.get_engine().dispose()


@pytest.fixture()
def session(fresh_db):
    s = db.new_session()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture()
def client(fresh_db):
    from tresbarricas.web.app import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def anon_client(client):
    return client


def url_panel() -> str:
    """Entrada del equipo por la ruta secreta (v4, 4.2): /login ya no existe."""
    from tresbarricas import acceso

    return acceso.url_panel()


def do_login(client: TestClient, usuario: str, password: str = "demo1234"):
    url = "/clientes" if usuario.startswith("c0") else url_panel()  # v4: área de clientes en /clientes
    return client.post(url, data={"usuario": usuario, "password": password}, follow_redirects=False)


@pytest.fixture()
def login(client):
    def _login(usuario: str, password: str = "demo1234"):
        client.cookies.clear()
        r = do_login(client, usuario, password)
        assert r.status_code == 303, r.text
        return client

    return _login


@pytest.fixture(scope="session")
def albaranes_demo() -> Path:
    """Genera una vez los albaranes sintéticos en el directorio de datos temporal."""
    from tresbarricas.delivery.documents import synthetic

    out = config.settings.albaranes_demo_dir
    if not (out / "ALB-0021.png").exists():
        synthetic.generar(out)
    return out


# ---------------------------------------------------------------------------
# v3: mini-mapa de prueba (sección 6.6). Ningún test usa red.
# ---------------------------------------------------------------------------

MINI_PBF = Path(__file__).resolve().parent / "data" / "mini.osm.pbf"


@pytest.fixture(scope="session")
def mini_grafo_dir() -> Path:
    from tresbarricas.geo import build_graph

    salida = _TMP / "mini_grafo"
    if not (salida / "aristas.npz").exists():
        build_graph.construir(MINI_PBF, salida, progreso=False)
    return salida


@pytest.fixture(scope="session")
def mini_grafo(mini_grafo_dir):
    from tresbarricas.geo import grafo

    return grafo.cargar(mini_grafo_dir)


# ---------------------------------------------------------------------------
# v3: mini-mundo (rejilla sintética que cubre los 15 municipios + mundo v3 con 2 semanas de historia)
# ---------------------------------------------------------------------------

MINI_MUNDO_SEMANAS = 2
MUNDO_TEMPLATE = _TMP / "mundo_v3_template.sqlite3"


@pytest.fixture(scope="session")
def mini_mundo_grafo_dir() -> Path:
    from tresbarricas.geo import sintetico

    d = _TMP / "grafo_sintetico"
    if not (d / "aristas.npz").exists():
        sintetico.construir(d)
    os.environ["BARRICAS_GRAFO_DIR"] = str(d)
    return d


@pytest.fixture(scope="session")
def mundo_template(mini_mundo_grafo_dir) -> Path:
    from tresbarricas import world_v3
    from tresbarricas.geo import grafo

    db.configure(f"sqlite:///{MUNDO_TEMPLATE.as_posix()}")
    db.drop_all()
    db.create_all()
    with db.session_scope() as s:
        world_v3.generar(s, grafo.cargar(mini_mundo_grafo_dir), semanas=MINI_MUNDO_SEMANAS)
    db.get_engine().dispose()
    return MUNDO_TEMPLATE


@pytest.fixture()
def mundo_db(mundo_template) -> Path:
    target = _TMP / f"mundo_{next(_counter)}.sqlite3"
    shutil.copyfile(mundo_template, target)
    db.configure(f"sqlite:///{target.as_posix()}")
    yield target
    db.get_engine().dispose()


@pytest.fixture()
def mundo(mundo_db):
    s = db.new_session()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture()
def mundo_client(mundo_db):
    from tresbarricas.web.app import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def mundo_login(mundo_client):
    def _login(usuario: str, password: str = "demo1234"):
        mundo_client.cookies.clear()
        r = do_login(mundo_client, usuario, password)
        assert r.status_code == 303, r.text
        return mundo_client

    return _login


MUNDO_ENTRENO_TEMPLATE = _TMP / "mundo_entreno_template.sqlite3"


@pytest.fixture(scope="session")
def mundo_entreno_template(mini_mundo_grafo_dir) -> Path:
    """Mini-mundo con 6 semanas de historia para el entrenador (G10)."""
    from tresbarricas import world_v3
    from tresbarricas.geo import grafo

    db.configure(f"sqlite:///{MUNDO_ENTRENO_TEMPLATE.as_posix()}")
    db.drop_all()
    db.create_all()
    with db.session_scope() as s:
        world_v3.generar(s, grafo.cargar(mini_mundo_grafo_dir), semanas=6)
    db.get_engine().dispose()
    return MUNDO_ENTRENO_TEMPLATE


@pytest.fixture()
def mundo_entreno(mundo_entreno_template):
    target = _TMP / f"entreno_{next(_counter)}.sqlite3"
    shutil.copyfile(mundo_entreno_template, target)
    db.configure(f"sqlite:///{target.as_posix()}")
    s = db.new_session()
    try:
        yield s
    finally:
        s.close()
        db.get_engine().dispose()
