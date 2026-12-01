"""H3 · Base pública y modo de servidor (v4, sección 5)."""

from __future__ import annotations

import json
import subprocess
import sys

from tresbarricas import acceso, red


class _Req:
    def __init__(self, headers):
        self.headers = headers


def test_es_local():
    for u in ("http://localhost:8000", "http://127.0.0.1:8000", "http://0.0.0.0:8000", ""):
        assert red.es_local(u)
    assert not red.es_local("https://abc.trycloudflare.com")
    assert not red.es_local("http://192.168.1.10:8000")


def test_orden_de_resolucion(monkeypatch):
    monkeypatch.setattr(red, "ip_lan", lambda: "192.168.1.50")
    monkeypatch.setenv("BARRICAS_BASE_URL", "https://reparto.example.es/")
    b = red.base_publica()
    assert (b.url, b.origen, b.valida_para_movil) == ("https://reparto.example.es", "entorno", True)
    # una URL local en el entorno se ignora
    monkeypatch.setenv("BARRICAS_BASE_URL", "http://localhost:8000")
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    red.ruta_tunel().parent.mkdir(parents=True, exist_ok=True)
    try:
        red.ruta_tunel().write_text(json.dumps({"url": "https://uno-dos.trycloudflare.com", "pid": p.pid}), encoding="utf-8")
        b = red.base_publica()
        assert (b.origen, b.url, b.https) == ("tunel", "https://uno-dos.trycloudflare.com", True)
    finally:
        p.kill()
        p.wait()
        # túnel cerrado: el fichero se queda con pid 0 (no se borra nada)
        red.ruta_tunel().write_text(json.dumps({"url": "https://uno-dos.trycloudflare.com", "pid": 0}), encoding="utf-8")
    assert red.tunel_activo() is None
    b = red.base_publica(_Req({"x-forwarded-proto": "https", "x-forwarded-host": "panel.example.es"}))
    assert (b.origen, b.url) == ("proxy", "https://panel.example.es")
    b = red.base_publica()
    assert (b.origen, b.url, b.valida_para_movil) == ("lan", "http://192.168.1.50:8000", True)
    assert "misma wifi" in b.aviso
    monkeypatch.setattr(red, "ip_lan", lambda: None)
    b = red.base_publica()
    assert (b.origen, b.valida_para_movil) == ("local", False)


def test_cuadro_de_servir_con_frase_del_firewall(monkeypatch):
    monkeypatch.setattr(red, "ip_lan", lambda: "192.168.1.50")
    t = red.cuadro_servir()
    assert red.FRASE_FIREWALL in t and "http://192.168.1.50:8000/" in t and "/acceso-" in t and "Visor" in t
    assert t.isascii() or "ó" in t  # marco en ASCII: legible en cualquier consola de Windows


def test_tunel_sin_cloudflared(monkeypatch, capsys):
    monkeypatch.setattr(red.shutil, "which", lambda _: None)
    assert red.tunel() == 1
    assert "winget install Cloudflare.cloudflared" in capsys.readouterr().out


def test_ajustes_acceso(login):
    g = login("gerencia")
    r = g.get("/ajustes/acceso")
    assert r.status_code == 200
    for t in ("URL pública", "Túnel", "Dirección del panel", "Visor del conductor", "Enlaces de conductor activos"):
        assert t in r.text
    r = g.post("/ajustes/acceso/visor", data={"url_visor": "http://inseguro.example"}, follow_redirects=True)
    assert "debe empezar por https://" in r.text
    g.post("/ajustes/acceso/visor", data={"url_visor": "https://usuario.github.io/3-barricas-visor/"})
    assert acceso.url_visor() == "https://usuario.github.io/3-barricas-visor"
    assert login("almacen").get("/ajustes/acceso").status_code == 403
    acceso.guardar_url_visor("")
