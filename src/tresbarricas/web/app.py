"""Aplicación FastAPI de 3-BARRICAS."""

from __future__ import annotations

from fastapi import FastAPI

app = FastAPI(title="3-BARRICAS", docs_url=None, redoc_url=None)


@app.get("/salud")
def salud() -> dict:
    return {"ok": True}
