"""Pantallas internas generales: inicio."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from .. import auth
from ..models import Usuario
from .templating import render

router = APIRouter()


@router.get("/inicio")
def inicio(request: Request, user: Usuario = Depends(auth.require_route("/inicio"))):
    return render(request, "interno/inicio.html")
