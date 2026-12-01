"""Área de clientes ligera (v4, H11). En H1 solo existe la entrada, que lleva al acceso del portal."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import RedirectResponse


def entrada(request: Request, session=None):
    return RedirectResponse("/portal/login", status_code=303)
