"""H5 · La ruta en el móvil del conductor con un solo QR (v4, sección 7)."""

from __future__ import annotations

import csv
import json
import time
import zlib
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from tresbarricas import acceso, config, red
from tresbarricas.models import EnlaceConductor
from tresbarricas.routing_v3 import enlaces, planes, qr_conductor

DIA = date(2026, 12, 1)
VISOR = "https://usuario.github.io/3-barricas-visor"


def _aprobado(mundo):
    p = planes.calcular(mundo, DIA, "NORTE", "almacen", segundos=1.0)
    planes.aprobar(mundo, p, "almacen")
    mundo.commit()
    return p


def _token(mundo, plan):
    return enlaces.token_vigente(mundo, plan)


def test_compresion_ida_y_vuelta():
    d = {"v": 1, "f": "2026-12-01", "r": "NORTE", "s": "07:40", "a": [40.59321, -3.50287],
         "p": [[1, "Rest. Ejemplo", 40.54012, -3.61234, "09:10", 4, "09:00-12:00", "Entrar por la calle trasera"]]}
    cod = qr_conductor.codificar(d)
    assert "=" not in cod and "+" not in cod and "/" not in cod
    assert qr_conductor.decodificar(cod) == d
    import base64

    crudo = zlib.decompress(base64.urlsafe_b64decode(cod + "=" * (-len(cod) % 4)), -15)  # deflate sin cabecera
    assert json.loads(crudo) == d and b" " not in crudo.replace(b"Rest. Ejemplo", b"").replace(b"Entrar por la calle trasera", b"")


def test_limite_de_1200_con_degradacion():
    def datos(n, nota="Entrar por la calle trasera junto al bar"):
        return {"v": 1, "i": 7, "f": "2026-12-01", "r": "NORTE", "s": "07:40", "a": [40.59321, -3.50287],
                "p": [[k, f"Restaurante Numero {k:02d} Ejemplo", 40.5 + k / 997, -3.6 - k / 991, "09:10", 4, "09:00-12:00", nota] for k in range(1, n + 1)]}
    corto = qr_conductor.ajustar_a_limite(VISOR, datos(3))
    assert len(corto) == 1 and qr_conductor.decodificar(corto[0].split("#d=")[1])["p"][0][7]  # cabe con notas
    for n in (12, 25, 45):
        urls = qr_conductor.ajustar_a_limite(VISOR, datos(n))
        assert all(len(u) <= 1200 for u in urls) and urls[0].startswith(VISOR + "/#d=")
        todas = []
        for u in urls:
            d = qr_conductor.decodificar(u.split("#d=")[1])
            todas += d["p"]
            if len(urls) > 1:
                assert d["q"][1] == len(urls)
        assert [p[0] for p in todas] == list(range(1, n + 1))
    # orden de la degradación: notas → nombres a 14 → ventanas → dos QR
    def primera(n):
        urls = qr_conductor.ajustar_a_limite(VISOR, datos(n))
        return len(urls), qr_conductor.decodificar(urls[0].split("#d=")[1])["p"][0]
    assert primera(30) == (1, primera(30)[1]) and primera(30)[1][7]
    n, p = primera(32)
    assert n == 1 and p[7] == "" and len(p[1]) > 14 and p[6]
    n, p = primera(36)
    assert n == 1 and p[7] == "" and len(p[1]) <= 14 and p[6]
    n, p = primera(40)
    assert n == 1 and p[6] == ""
    assert primera(42)[0] == 2


def test_datos_del_qr_sin_datos_personales(mundo):
    plan = _aprobado(mundo)
    d = qr_conductor.datos_compactos(mundo, plan, planes.leer_out(plan))
    texto = json.dumps(d, ensure_ascii=False)
    assert "+34" not in texto and "@" not in texto and "€" not in texto
    assert all(len(p[1]) <= 22 and len(p[7]) <= 40 for p in d["p"])
    assert all(len(str(p[2]).split(".")[1]) <= 5 for p in d["p"])


def test_enlaces_google_con_tres_waypoints_como_maximo(mundo):
    plan = _aprobado(mundo)
    out = planes.leer_out(plan)
    tramos = qr_conductor.tramos_google(out, 4)
    assert tramos and tramos[0].desde == 1 and tramos[0].hasta == min(4, len(out.paradas))
    for t in tramos:
        q = parse_qs(urlparse(t.url).query)
        assert "origin" not in q and q["travelmode"] == ["driving"] and q["dir_action"] == ["navigate"]
        assert len(q.get("waypoints", [""])[0].split("|")) <= 3 if "waypoints" in q else True
        assert t.url.startswith("https://www.google.com/maps/dir/?api=1&destination=")


def test_ningun_qr_con_host_local_ni_http():
    for mala in ("http://localhost:8000/c/x", "http://127.0.0.1/x", "http://0.0.0.0:8000/", "http://192.168.1.20:8000/c/x",
                 "https://localhost/x", "https://192.168.1.5/x"):
        assert not qr_conductor.url_apta_para_qr(mala), mala
        with pytest.raises(ValueError):
            qr_conductor.qr_png(mala)
    assert qr_conductor.qr_png(VISOR + "/#d=abc").startswith(b"\x89PNG")


def _base(url, origen):
    return lambda request=None, puerto=8000: red.BasePublica(url, origen, True)


def test_eleccion_de_capa_en_sus_cuatro_casos(mundo, monkeypatch):
    plan = _aprobado(mundo)
    out = planes.leer_out(plan)
    tok = _token(mundo, plan)
    # 1) base https y visor → un QR de capa A con la URL de B dentro
    monkeypatch.setattr(red, "base_publica", _base("https://uno.trycloudflare.com", "tunel"))
    monkeypatch.setenv("BARRICAS_URL_VISOR", VISOR)
    e = qr_conductor.elegir(mundo, plan, out, None, tok)
    assert e.capa == "A" and len(e.urls) == 1 and e.urls[0].startswith(VISOR + "/#d=")
    assert qr_conductor.decodificar(e.urls[0].split("#d=")[1])["u"] == f"https://uno.trycloudflare.com/c/{tok}"
    # 2) solo visor → capa A sin «u»
    monkeypatch.setattr(red, "base_publica", _base("http://192.168.1.5:8000", "lan"))
    e = qr_conductor.elegir(mundo, plan, out, None, tok)
    assert e.capa == "A" and "u" not in qr_conductor.decodificar(e.urls[0].split("#d=")[1])
    assert e.url_red_local == "http://192.168.1.5:8000/"  # en texto aparte, nunca en el QR
    # 3) solo base https → capa B
    monkeypatch.delenv("BARRICAS_URL_VISOR")
    monkeypatch.setattr(red, "base_publica", _base("https://uno.trycloudflare.com", "tunel"))
    e = qr_conductor.elegir(mundo, plan, out, None, tok)
    assert e.capa == "B" and e.urls == [f"https://uno.trycloudflare.com/c/{tok}"]
    # 4) nada → hoja de QR de Google Maps por tramos y aviso
    monkeypatch.setattr(red, "base_publica", _base("http://localhost:8000", "local"))
    e = qr_conductor.elegir(mundo, plan, out, None, tok)
    assert e.capa == "C" and all(u.startswith("https://www.google.com/maps/dir/") for u in e.urls) and "visor-exportar" in e.aviso
    for caso in (e,):
        assert all(qr_conductor.url_apta_para_qr(u) for u in caso.urls)


def test_token_valido_caducado_revocado_y_manipulado(mundo, mundo_client, monkeypatch):
    plan = _aprobado(mundo)
    tok = _token(mundo, plan)
    assert tok and enlaces.validar(mundo, tok)[0].id == plan.id
    mundo.commit()
    e = mundo.query(EnlaceConductor).filter_by(plan_id=plan.id).first()
    assert e.token_hash == enlaces.huella(tok) and tok not in json.dumps([e.token_hash])
    r = mundo_client.get(f"/c/{tok}")
    assert r.status_code == 200 and "window.TB_B" in r.text and '<base href="/visor/">' in r.text
    d = mundo_client.get(f"/c/{tok}/datos.json").json()
    assert d["r"] == "NORTE" and d["ids"] and "+34" not in json.dumps(d)
    assert mundo_client.get(f"/c/{tok}/datos.json").headers["access-control-allow-origin"] == "*"
    # manipulado
    malo = tok[:-3] + ("aaa" if not tok.endswith("aaa") else "bbb")
    assert enlaces.validar(mundo, malo) is None
    mundo.commit()
    assert mundo_client.get(f"/c/{malo}").status_code == 404
    # caducado
    real = time.time
    monkeypatch.setattr(enlaces.time, "time", lambda: real() + 19 * 3600)
    assert enlaces.validar(mundo, tok) is None
    monkeypatch.undo()
    # revocado
    assert enlaces.revocar(mundo, e.id, "gerencia")
    mundo.commit()
    assert enlaces.validar(mundo, tok) is None and mundo_client.get(f"/c/{tok}").status_code == 404


def test_aprobar_crea_enlace_y_qr(mundo_login, mundo, monkeypatch):
    plan = _aprobado(mundo)
    assert enlaces.vigente(mundo, plan) is not None
    monkeypatch.setenv("BARRICAS_URL_VISOR", VISOR)
    c = mundo_login("almacen")
    r = c.get(f"/rutas/pantalla?fecha={DIA.isoformat()}&ruta=NORTE")
    assert f"/rutas/qr/{plan.id}/0.png" in r.text and "localhost" not in r.text.split("Ruta en el móvil")[1].split("</section>")[0]
    assert c.get(f"/rutas/qr/{plan.id}/0.png").content.startswith(b"\x89PNG")
    h = c.get(f"/rutas/hoja/{plan.id}")
    assert h.status_code == 200 and "Tramo 1 · paradas 1–" in h.text and "data:image/png;base64," in h.text
    assert mundo_login("comercial").get(f"/rutas/hoja/{plan.id}").status_code == 403


def test_probar_enlace_de_conductor(mundo_login, mundo):
    _aprobado(mundo)
    r = mundo_login("gerencia").post("/ajustes/acceso/probar", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/c/")
    e = mundo.query(EnlaceConductor).filter_by(prueba=True).first()
    assert e is not None and 590 <= e.caduca_ts - e.creado_ts <= 610


def test_visor_servido_y_sin_datos(client):
    assert client.get("/visor/").status_code == 200
    raiz = config.PROJECT_ROOT / "visor"
    texto = "".join(f.read_text(encoding="utf-8", errors="ignore") for f in raiz.rglob("*") if f.is_file() and f.suffix in {".html", ".js", ".css", ".webmanifest", ".svg"} and "vendor" not in f.parts)
    with open(config.PROJECT_ROOT / "data" / "seed" / "clientes.csv", encoding="utf-8") as fh:
        nombres = [r["nombre"] for r in csv.DictReader(fh)]
    assert nombres and not [n for n in nombres if n in texto]
    for prohibido in ("demo1234", "secret", "acceso-", "+34"):
        assert prohibido not in texto
    assert "DecompressionStream" in texto and "deflate-raw" in texto


def test_visor_exportar(tmp_path, monkeypatch):
    from tresbarricas import cli_v4

    monkeypatch.setattr(config, "PROJECT_ROOT", config.PROJECT_ROOT)
    cli_v4.main(["visor-exportar"])
    destino = config.PROJECT_ROOT / "dist" / "visor"
    assert (destino / "index.html").exists() and (destino / "sw.js").exists() and (destino / "vendor" / "leaflet" / "leaflet.js").exists()
    assert "GitHub Pages" in (destino / "LEEME.txt").read_text(encoding="utf-8")
    assert acceso.url_visor() == "" or acceso.url_visor().startswith("https://")
