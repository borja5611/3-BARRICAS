"""G8 · Pedidos por llamada (12): L01–L08 con `mock` (sin Whisper: se usan las transcripciones) y webhook."""

from __future__ import annotations

import io
import wave
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from tresbarricas.calls import clasificar, demo, pipeline, transcribe
from tresbarricas.models import AltaCliente, IncidenciaPedido, Llamada, MensajeEntrante


def _wav(segundos: float = 0.3) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(16000 * segundos))
    return buf.getvalue()


def _procesar_todas(mundo) -> dict[str, Llamada]:
    out = {}
    for lid, tel, texto, _ in demo.LLAMADAS:
        out[lid] = pipeline.registrar_transcripcion(mundo, texto, tel, clave=lid)
    mundo.commit()
    return out


def _lineas(mundo, ll: Llamada) -> dict[str, int]:
    m = mundo.get(MensajeEntrante, ll.mensaje_id)
    return {lin["articulo_codigo"]: lin["bultos"] for lin in m.interpretacion_json["lineas"] if lin["articulo_codigo"]}


def test_clasificacion_mock_por_palabras_clave():
    esperado = {"L01": "pedido", "L02": "pedido", "L03": "consulta", "L04": "pedido", "L05": "queja", "L06": "pedido", "L07": "otro", "L08": "pedido"}
    for lid, _, texto, _ in demo.LLAMADAS:
        assert clasificar.clasificar_mock(texto) == esperado[lid], lid
    assert clasificar.clasificar_mock("¿Me mandas la factura?") == "consulta"
    assert clasificar.clasificar_mock("faltaban dos botellas") == "queja"


def test_l01_a_l08_dan_el_resultado_esperado(mundo):
    ll = _procesar_todas(mundo)
    for lid in ll:
        assert ll[lid].estado == "interpretada", lid
    # L01: pedido C007 con 2 líneas
    m1 = mundo.get(MensajeEntrante, ll["L01"].mensaje_id)
    assert m1.canal == "audio" and m1.interpretacion_json["origen"] == "llamada" and m1.interpretacion_json["llamada_id"] == ll["L01"].id
    assert m1.interpretacion_json["cliente_detectado"] == "C007"
    assert _lineas(mundo, ll["L01"]) == {"05010": 3, "20101": 2}
    # L02: pedido C010 con 3 líneas
    assert mundo.get(MensajeEntrante, ll["L02"].mensaje_id).interpretacion_json["cliente_detectado"] == "C010"
    assert _lineas(mundo, ll["L02"]) == {"10210": 4, "20201": 2, "20901": 1}
    # L03: consulta, sin pedido
    assert ll["L03"].clasificacion == "consulta" and ll["L03"].mensaje_id is None
    # L04: pedido C028 con 2 líneas
    assert mundo.get(MensajeEntrante, ll["L04"].mensaje_id).interpretacion_json["cliente_detectado"] == "C028"
    assert _lineas(mundo, ll["L04"]) == {"10199": 5, "20401": 2}
    # L05: queja → incidencia abierta para administración
    inc = mundo.scalar(select(IncidenciaPedido).where(IncidenciaPedido.mensaje.like(f"Queja por llamada #{ll['L05'].id}%")))
    assert ll["L05"].clasificacion == "queja" and inc is not None and inc.estado == "abierta" and inc.regla == "CLI"
    # L06: pedido con aclaración (P02) y la línea de Oporto
    m6 = mundo.get(MensajeEntrante, ll["L06"].mensaje_id)
    reglas = [h["regla"] for h in m6.interpretacion_json["_reglas"]["hallazgos"]]
    assert m6.interpretacion_json["cliente_detectado"] == "C017" and "P02" in reglas and "P03" not in reglas
    assert _lineas(mundo, ll["L06"]) == {"20801": 1}
    assert any("lo de siempre" in d for d in m6.interpretacion_json["necesita_aclaracion"])
    # L07: otro → alta de cliente
    assert ll["L07"].clasificacion == "otro"
    alta = mundo.scalar(select(AltaCliente).where(AltaCliente.telefono == "+34600000099"))
    assert alta is not None and "Tres Cantos" in alta.mensaje
    # L08: pedido C011 para mañana; la persona puede marcarlo urgente
    m8 = mundo.get(MensajeEntrante, ll["L08"].mensaje_id)
    assert m8.interpretacion_json["cliente_detectado"] == "C011" and _lineas(mundo, ll["L08"]) == {"20901": 6}
    assert m8.interpretacion_json["fecha_solicitada"] == "2026-12-01" and "urgente" in m8.interpretacion_json["observaciones"]


def test_telefono_y_fecha_desde_el_nombre_y_sin_duplicados(mundo):
    datos = _wav()
    ll, nueva = pipeline.registrar(mundo, datos, "20261130-081500_+34600000010.wav", "carpeta")
    assert nueva and ll.telefono == "+34600000010" and ll.recibida_en == datetime(2026, 11, 30, 8, 15)
    ll2, nueva2 = pipeline.registrar(mundo, datos, "otro.wav", "subida")
    assert not nueva2 and ll2.id == ll.id
    with pytest.raises(Exception):
        pipeline.registrar(mundo, b"xx", "nota.txt", "subida")


def test_subida_web_transcripcion_resaltada_y_tarjeta_en_bandeja(mundo_login, mundo, monkeypatch):
    texto = demo.LLAMADAS[1][2]
    monkeypatch.setattr(transcribe, "transcribir", lambda p, prompt=None: (texto, [{"inicio": 0.0, "fin": 2.5, "texto": texto.split(".")[0] + "."}, {"inicio": 2.5, "fin": 8.0, "texto": texto.split(".", 1)[1].strip()}], 8.0))
    c = mundo_login("admin")
    r = c.post("/llamadas/subir", files={"audio": ("20261130-090500_+34600000010.wav", _wav(), "audio/wav")}, follow_redirects=True)
    assert r.status_code == 200 and "<mark>" in r.text and "pedido" in r.text
    ll = mundo.scalar(select(Llamada).order_by(Llamada.id.desc()))
    assert ll.clasificacion == "pedido" and ll.duracion_s == 8.0
    r = c.get(f"/pedidos/bandeja/{ll.mensaje_id}")
    assert r.status_code == 200 and f'src="/llamadas/{ll.id}/audio"' in r.text and 'data-inicio="2.5"' in r.text
    assert c.get(f"/llamadas/{ll.id}/audio").status_code == 200
    assert mundo_login("almacen").get("/llamadas").status_code == 403


def test_webhook_rechaza_token_incorrecto(mundo_client, monkeypatch):
    monkeypatch.setattr(transcribe, "transcribir", lambda p, prompt=None: ("Para el jueves cinco cajas de Dominio de Tares.", [], 3.0))
    files = {"audio": ("x.wav", _wav(), "audio/wav")}
    datos = {"telefono": "+34600000028", "fecha": "2026-11-30T10:00:00"}
    assert mundo_client.post("/api/llamadas/webhook", files=files, data=datos, headers={"X-Token": "malo"}).status_code == 401
    assert mundo_client.post("/api/llamadas/webhook", files=files, data=datos).status_code == 401
    r = mundo_client.post("/api/llamadas/webhook", files={"audio": ("x.wav", _wav(0.5), "audio/wav")}, data=datos, headers={"X-Token": "token-de-prueba"})
    assert r.status_code == 200 and r.json()["clasificacion"] == "pedido"


def test_sin_modelo_de_voz_error_claro(mundo, monkeypatch):
    def sin_modelo(p, prompt=None):
        raise transcribe.ModeloNoDisponible("Falta el modelo de voz. Ejecuta «python tasks.py datos-voz».")

    monkeypatch.setattr(transcribe, "transcribir", sin_modelo)
    ll, _ = pipeline.registrar(mundo, _wav(0.7), "desconocida.wav", "subida", "+34600000005")
    pipeline.procesar(mundo, ll)
    assert ll.estado == "error" and "datos-voz" in ll.segmentos_json[0]["error"]


def test_aviso_y_retencion_con_confirmacion(mundo_login, mundo):
    c = mundo_login("admin")
    r = c.get("/llamadas/aviso")
    assert "Esta llamada puede ser grabada para gestionar su pedido. Puede consultar nuestra política de privacidad en 3barricas.es." in r.text
    assert "BORRADOR — revisar con asesoría" in r.text
    ll, _ = pipeline.registrar(mundo, _wav(0.9), "vieja.wav", "subida", "+34600000002", datetime(2026, 9, 1, 10, 0))
    ll.transcripcion = "texto conservado"
    ll.estado = "interpretada"
    mundo.commit()
    fichero = Path(ll.fichero)
    assert fichero.exists()
    r = c.get("/llamadas/retencion")
    assert f'href="/llamadas/{ll.id}"' in r.text
    r = c.post("/llamadas/retencion", data={}, follow_redirects=True)
    assert "Marca la casilla" in r.text and fichero.exists()  # no se borra sin confirmación
    r = c.post("/llamadas/retencion", data={"confirmo": "si"}, follow_redirects=True)
    assert "Eliminados 1 audios vencidos" in r.text and not fichero.exists()
    mundo.expire_all()
    assert mundo.get(Llamada, ll.id).transcripcion == "texto conservado"
    assert mundo_login("gerencia").post("/llamadas/retencion", data={"confirmo": "si"}).status_code == 403


def test_pantalla_llamadas_y_demo(mundo_login):
    c = mundo_login("admin")
    r = c.get("/llamadas")
    assert r.status_code == 200 and "Cargar llamadas de demostración" in r.text
    assert c.get("/llamadas/subir").status_code == 200
    _ = timedelta
