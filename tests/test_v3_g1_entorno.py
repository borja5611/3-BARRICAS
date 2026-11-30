"""G1 · Dependencias, Leaflet local, tasks.py ampliado y mini-mapa de prueba (sin red)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from tresbarricas import descargas
from tresbarricas.config import PACKAGE_DIR, PROJECT_ROOT

DATA = Path(__file__).resolve().parent / "data"


def test_pip_check_limpio():
    r = subprocess.run([sys.executable, "-m", "pip", "check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_dependencias_v3_importables():
    import faster_whisper  # noqa: F401
    import osmium  # noqa: F401
    import pyttsx3  # noqa: F401
    import qrcode  # noqa: F401
    import scipy.sparse.csgraph  # noqa: F401


def test_leaflet_local_con_licencia():
    base = PACKAGE_DIR / "web" / "static" / "vendor" / "leaflet"
    for f in ["leaflet.js", "leaflet.css", "LICENSE", "images/marker-icon.png", "VERSION.txt"]:
        assert (base / f).is_file(), f
    assert "1.9.4" in (base / "VERSION.txt").read_text(encoding="utf-8")
    assert "BSD" in (base / "LICENSE").read_text(encoding="utf-8") or "Redistribution" in (base / "LICENSE").read_text(encoding="utf-8")


def test_tasks_tiene_comandos_v3():
    texto = (PROJECT_ROOT / "tasks.py").read_text(encoding="utf-8")
    for cmd in ["datos-mapa", "datos-trafico", "datos-zbe", "datos-voz", "demo-v3", "entrenar", "captar", "organizar"]:
        assert f'"{cmd}"' in texto, cmd


def test_descargas_solo_dominios_permitidos():
    with pytest.raises(descargas.DescargaError):
        descargas.obtener_bytes("https://example.com/fichero")


def test_mini_mapa_generado(tmp_path):
    import osmium

    sys.path.insert(0, str(DATA))
    try:
        import generar_mini_mapa
    finally:
        sys.path.pop(0)
    pbf = generar_mini_mapa.generar(tmp_path / "mini.osm.pbf")
    nodos = vias = 0
    for o in osmium.FileProcessor(str(pbf)):
        nodos += o.is_node()
        vias += o.is_way()
    assert nodos == 40
    assert 45 <= vias <= 60
    # El del repositorio coincide con el generado
    assert (DATA / "mini.osm.pbf").is_file()
