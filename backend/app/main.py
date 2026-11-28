"""Aplicação FastAPI: rotas da API e o front servido como arquivos estáticos."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app import clock, servicos
from app.api import dados, health, ligacao, ligacao_agendada, remarcacao, rotas, simulacao

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")



@asynccontextmanager
async def ciclo_de_vida(_: FastAPI):
    servicos.plataforma()  # banco e dados de data/ prontos antes da primeira requisição
    try:  # execuções que o reinício deixou 'rodando' vão para revisão manual
        servicos.recuperar_execucoes_orfas()
    except Exception:
        logging.getLogger(__name__).exception("recuperação no boot falhou; o serviço sobe assim mesmo")
    parar = servicos.iniciar_agendador() if os.environ.get("AGENDADOR", "1") != "0" else None
    yield
    if parar:
        parar.set()


app = FastAPI(title="LEPV Rio: Linha de Evidências para Proteger Vidas", lifespan=ciclo_de_vida)
app.include_router(health.router)
app.include_router(rotas.router)
app.include_router(remarcacao.router)
app.include_router(simulacao.router)
app.include_router(ligacao.router)
app.include_router(ligacao_agendada.router)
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
