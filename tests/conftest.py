"""Fixtures comunes: base de datos temporal, sin red."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="tresbarricas_tests_"))
os.environ["BARRICAS_DATA_DIR"] = str(_TMP / "data")
os.environ["BARRICAS_DB_URL"] = f"sqlite:///{(_TMP / 'base.sqlite3').as_posix()}"
os.environ["BARRICAS_AI_PROVIDER"] = "mock"
os.environ["BARRICAS_NOTIFY_PROVIDER"] = "outbox"
os.environ["BARRICAS_DEMO_TODAY"] = "2026-11-30"
os.environ["ANTHROPIC_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture()
def client():
    from tresbarricas.web.app import app

    with TestClient(app) as c:
        yield c
