"""G0 · El mapa del código de la v2 existe y lista los módulos y las rutas reales."""

from pathlib import Path

from tresbarricas.config import DOCS_DIR, PACKAGE_DIR

MAPA = DOCS_DIR / "MAPA_CODIGO_v2.md"


def test_mapa_existe_y_lista_modulos_y_rutas():
    texto = MAPA.read_text(encoding="utf-8")
    for paquete in ["logistics/", "orders/", "delivery/", "notify/", "customers/", "assistant/", "web/"]:
        assert paquete in texto, paquete
    for modulo in ["solver.py", "plan_dia.py", "epod.py", "parser.py", "intake.py", "models.py", "auth.py"]:
        assert modulo in texto, modulo
    for ruta in ["/rutas/plan", "/rutas/escenarios", "/rutas/modelo", "/conductor", "/pedidos/bandeja", "/maestros"]:
        assert ruta in texto, ruta
    # Los ficheros de rutas citados existen de verdad
    for f in Path(PACKAGE_DIR / "web").glob("routes_*.py"):
        assert f.exists()
    assert "Pedido" in texto and "MensajeEntrante" in texto
