"""F4 · Albaranes en papel (11.3): tabla de albaranes demo exacta, normalización y estados."""

import hashlib

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from tresbarricas.delivery.documents import normalize, pipeline, providers, synthetic
from tresbarricas.models import AlbaranValidado, Correccion, Documento

ESPERADO = {
    **{n: set() for n in list(range(1, 11)) + [12, 13]},
    11: {"R12", "R04"},
    14: {"R04"},
    15: {"R06"},
    16: {"R10"},
    17: {"R11"},
    18: {"R13"},
    19: {"R03"},
    20: {"R08"},
}


@pytest.fixture()
def docs(session, albaranes_demo):
    cargados = pipeline.cargar_demo(session, "admin")
    session.commit()
    assert len(cargados) == 20
    return {int(pipeline.nombre_documento(d)[4:8]): d for d in cargados}


def test_generador_determinista(albaranes_demo, tmp_path):
    synthetic.generar(tmp_path)
    for n in range(1, 22):
        a = (albaranes_demo / f"ALB-{n:04d}.png").read_bytes()
        b = (tmp_path / f"ALB-{n:04d}.png").read_bytes()
        assert hashlib.sha256(a).hexdigest() == hashlib.sha256(b).hexdigest()
    assert len(list(tmp_path.glob("*.truth.json"))) == 21


def test_tabla_albaranes_demo_exacta(docs):
    for n, esperado in ESPERADO.items():
        reglas = {i.regla for i in docs[n].incidencias}
        assert reglas == esperado, (n, reglas)
    validados = [n for n, d in docs.items() if d.estado in {"VALIDADO_AUTOMATICO", "EN_MUESTREO"}]
    revision = [n for n, d in docs.items() if d.estado == "PENDIENTE_REVISION"]
    assert sorted(validados) == list(range(1, 11)) + [12, 13]
    assert sorted(revision) == [11, 14, 15, 16, 17, 18, 19, 20]


def test_normalizacion_05O11(docs):
    norm = docs[13].normalizado_json
    assert norm["lineas"][1]["cod"] == "05011"
    assert {"campo": "lineas[1].cod", "antes": "05O11", "despues": "05011"} in norm["_normalizaciones"]


def test_normalizaciones_unitarias():
    assert normalize.norm_codigo("05O11") == "05011"
    assert normalize.norm_codigo("5.011") == "05011"
    assert normalize.norm_codigo("1O2I0") == "10210"
    assert normalize.norm_forma_pago("G-30") == "GIRO-30"
    assert normalize.norm_forma_pago("giro 60") == "GIRO-60"
    assert normalize.norm_forma_pago("GIRO30") == "GIRO-30"
    assert normalize.norm_fecha("16/11/2026") == "2026-11-16"
    assert normalize.norm_fecha("16-11-2026") == "2026-11-16"
    assert normalize.norm_fecha("16/11/26") == "2026-11-16"
    assert normalize.norm_importe("1.234,50") == 1234.5
    assert normalize.norm_cantidad(2.0) == 2


def test_alb11_ejemplo_del_deck(docs):
    d = docs[11]
    assert d.extraccion_json["lineas"][3]["cod"] is None
    assert d.extraccion_json["confianza"]["lineas[3].cod"] == 0.45
    assert d.extraccion_json["cabecera"]["cliente"] == "C002"


def test_alb17_propuesta_abono(docs, session):
    d = docs[17]
    assert d.estado == "PENDIENTE_REVISION"
    pipeline.confirmar(session, d, "admin")
    session.commit()
    av = session.get(AlbaranValidado, d.id)
    assert av.propuesta_abono is True and d.estado == "CONFIRMADO"


def test_validados_escriben_albaran_validado(docs, session):
    for n in [1, 2, 12, 13]:
        av = session.get(AlbaranValidado, docs[n].id)
        assert av is not None and av.validado_por == "sistema"
    assert session.get(AlbaranValidado, docs[11].id) is None


def test_corregir_alb15(docs, session):
    d = docs[15]
    linea0 = d.normalizado_json["lineas"][0]
    from tresbarricas.models import Articulo

    upb = session.get(Articulo, linea0["cod"]).uds_por_bulto
    ok = pipeline.corregir(session, d, {"lineas[0].uds": str(linea0["bultos"] * upb)}, "admin")
    session.commit()
    assert ok and d.estado == "CORREGIDO"
    corr = session.scalars(select(Correccion).where(Correccion.documento_id == d.id)).all()
    assert len(corr) == 1 and corr[0].campo == "lineas[0].uds"


def test_corregir_alb11_linea4(docs, session):
    d = docs[11]
    ok = pipeline.corregir(session, d, {"lineas[3].cod": "10210"}, "admin")
    session.commit()
    assert ok and d.estado == "CORREGIDO"


def test_confirmar_con_bloqueantes_409(docs, session):
    with pytest.raises(HTTPException) as exc:
        pipeline.confirmar(session, docs[16], "admin")
    assert exc.value.status_code == 409


def test_transicion_ilegal_409(docs, session):
    with pytest.raises(HTTPException) as exc:
        pipeline.rechazar(session, docs[1], "admin")
    assert exc.value.status_code == 409
    with pytest.raises(HTTPException):
        pipeline.transicion(docs[1], "RECIBIDO")


def test_ticket_alb21_r13(session, albaranes_demo):
    data = (albaranes_demo / "ALB-0021.png").read_bytes()
    d, nuevo = pipeline.procesar(session, data, "ALB-0021.png")
    assert nuevo and d.estado == "PENDIENTE_REVISION"
    assert {i.regla for i in d.incidencias} == {"R13"}


def test_imagen_desconocida_r13(session, albaranes_demo):
    from PIL import Image
    import io

    buf = io.BytesIO()
    Image.new("RGB", (50, 50), "white").save(buf, format="PNG")
    d, _ = pipeline.procesar(session, buf.getvalue(), "foto.png")
    assert {i.regla for i in d.incidencias} == {"R13"}


def test_duplicado_por_sha(docs, session, albaranes_demo):
    antes = len(session.scalars(select(Documento)).all())
    _, nuevo = pipeline.procesar(session, (albaranes_demo / "ALB-0001.png").read_bytes(), "ALB-0001.png")
    assert not nuevo
    assert len(session.scalars(select(Documento)).all()) == antes


def test_muestreo_por_semilla(docs):
    import random

    for d in docs.values():
        if d.estado in {"VALIDADO_AUTOMATICO", "EN_MUESTREO"}:
            assert (d.estado == "EN_MUESTREO") == (random.Random(d.id).random() < 0.10)


def test_anthropic_sin_clave_no_llama_a_la_red():
    with pytest.raises(providers.ExtractionError):
        providers.AnthropicExtractor()


# --- Pantallas -------------------------------------------------------------


def test_pantallas_documentos(login, albaranes_demo):
    c = login("admin")
    r = c.post("/documentos/demo", follow_redirects=True)
    assert r.status_code == 200 and "Cargados 20 albaranes: 12 validados" in r.text
    assert c.get("/documentos?estado=PENDIENTE_REVISION").status_code == 200
    assert c.get("/documentos?categoria=DATO_NO_CONCORDANTE").status_code == 200
    r = c.get("/documentos/11")
    assert r.status_code == 200 and "conf-baja" in r.text and "Confirmar está deshabilitado" in r.text
    assert c.get("/documentos/11/imagen").headers["content-type"] == "image/png"
    # Corregir la línea 4 del ALB-0011 desde el formulario
    import re

    html = r.text
    campos = dict(re.findall(r'name="(f:[^"]+)" value="([^"]*)"', html))
    campos["f:lineas[3].cod"] = "10210"
    campos["firma_visible"] = "1"
    campos["f:firma.presente"] = "1"
    r = c.post("/documentos/11/corregir", data=campos, follow_redirects=True)
    assert "Corregido por persona" in r.text
    assert c.get("/muestreo").status_code == 200
    r = c.get("/exportacion")
    assert "3-BARRICAS no emite facturas" in r.text
    r = c.get("/exportacion/cabeceras.csv?desde=2026-11-01&hasta=2026-11-30")
    assert r.status_code == 200 and "A26-000101" in r.text and "A26-000111" in r.text
    assert "A26-000114" not in r.text  # pendiente de revisión: no se exporta
    assert c.get("/exportacion/lineas.csv?desde=2026-11-01&hasta=2026-11-30").status_code == 200
    assert c.get("/exportacion/entregas.json?desde=2026-11-01&hasta=2026-11-30").json()["albaranes"]


def test_gerencia_solo_lectura(login, albaranes_demo):
    c = login("gerencia")
    assert c.get("/documentos").status_code == 200
    assert c.post("/documentos/demo").status_code == 403
    assert c.get("/exportacion").status_code == 403


def test_subida_anthropic_exige_anonimizado(login, albaranes_demo):
    c = login("admin")
    png = (albaranes_demo / "ALB-0001.png").read_bytes()
    r = c.post("/documentos/subir", data={"proveedor": "anthropic"}, files={"ficheros": ("a.png", png, "image/png")})
    assert r.status_code == 422 and "anonimizado" in r.text
    r = c.post("/documentos/subir", data={"proveedor": "mock"}, files={"ficheros": ("a.txt", b"hola", "text/plain")})
    assert r.status_code == 422
    r = c.post("/documentos/subir", data={"proveedor": "mock"}, files={"ficheros": ("ALB-0001.png", png, "image/png")}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/documentos/")
