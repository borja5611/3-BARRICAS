"""Tests de la capa web."""


def test_salud(client):
    r = client.get("/salud")
    assert r.status_code == 200
    assert r.json() == {"ok": True}
