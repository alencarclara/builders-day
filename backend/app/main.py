"""Aplicação FastAPI: rotas da API e o front servido como arquivos estáticos."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app import clock
from app.api import dados, health

app = FastAPI(title="LEPV Rio: Linha de Evidências para Proteger Vidas")
app.include_router(health.router)
app.include_router(dados.router)

# O front entra por último, para não esconder as rotas da API.
_FRONTEND = Path(os.environ.get("FRONTEND_DIR", Path(__file__).resolve().parents[2] / "frontend"))
if _FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=_FRONTEND, html=True), name="frontend")
else:
    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def inicio() -> str:
        return (f"<p>LEPV Rio. Front ainda não publicado. "
                f"Estado do serviço em <a href='/saude'>/saude</a> "
                f"({clock.modo()}).</p>")
