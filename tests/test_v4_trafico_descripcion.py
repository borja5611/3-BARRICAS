"""Los ZIP históricos sin fecha en la URL se reconocen por su descripción del catálogo."""

from tresbarricas.traffic.madrid_open_data import mes_de_nombre


def test_mes_desde_descripcion():
    assert mes_de_nombre("208627-0-transporte-ptomedida-historico-zip.zip") is None
    assert mes_de_nombre("Histórico de datos del tráfico. Diciembre 2022") == "202212"
    assert mes_de_nombre("Tráfico. Histórico de datos del tráfico desde 2013. 2021. diciembre") == "202112"
    assert mes_de_nombre("Histórico de datos del tráfico. 2013 (año completo)") is None
