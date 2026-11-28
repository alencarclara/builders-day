"""Rotas da simulação de 24/01/2025 (aba Validação). Cada simulação é isolada: ver app/simulacoes.py."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app import simulacoes
from app.api import remarcacao
from app.api.rotas import _local
from app.clients import transito
from app.limites import contar_execucao

router = APIRouter()


class Nova(BaseModel):
    unidade_id: str = Field(default="", max_length=20)


class Ato(BaseModel):
    gerente: str = Field(default="Gerente (simulação)", min_length=1, max_length=120)
    nivel: Literal["baixo", "medio", "alto", "critico"] | None = None
    motivo: str = Field(default="", max_length=1000)


class Resposta(BaseModel):
    gerente: str = Field(default="Gerente (simulação)", min_length=1, max_length=120)
    resposta: str = Field(min_length=1, max_length=1000)


def _sim(sim_id: str) -> simulacoes.Simulacao:
    s = simulacoes.obter(sim_id)
    if s is None:
        raise HTTPException(404, "simulação não encontrada ou expirada; comece outra")
    return s


def _estado(s: simulacoes.Simulacao) -> dict[str, Any]:
    return _local(simulacoes.estado(s, remarcacao.resumo_das_ofertas))


@router.get("/simulacoes/clinicas")
def clinicas() -> dict[str, Any]:
    """As clínicas que podem ser simuladas e a hora em que o relógio da simulação começa."""
    return _local({"clinicas": simulacoes.clinicas(), "padrao": simulacoes.UNIDADE_PADRAO,
                   "inicio": simulacoes.hora_inicial()})


@router.post("/simulacoes", status_code=201)
def criar(n: Nova, request: Request) -> dict[str, Any]:
    """Abre uma simulação de 24/01/2025, 06:40, e o agente começa a investigar na hora."""
    contar_execucao(request)  # cada simulação roda o agente de verdade: entra no limite de custo
    try:
        s = simulacoes.criar(n.unidade_id, rotas=transito.rota)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except RuntimeError as e:
        raise HTTPException(429, str(e)) from e
    return _estado(s)


@router.get("/simulacoes/{sim_id}")
def ver(sim_id: str) -> dict[str, Any]:
    return _estado(_sim(sim_id))


@router.post("/simulacoes/{sim_id}/decisoes/{decisao_id}/{acao}")
def decidir(sim_id: str, decisao_id: str, acao: Literal["aprovar", "mudar", "descartar"], a: Ato,
            request: Request) -> dict[str, Any]:
    """O gerente da simulação aprova, muda o nível ou descarta a proposta do agente."""
    s = _sim(sim_id)
    if acao != "descartar":
        contar_execucao(request)
    try:
        simulacoes.decidir(s, decisao_id, acao, a.gerente, a.nivel, a.motivo)
    except KeyError as e:
        raise HTTPException(404, "decisão não encontrada nesta simulação") from e
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    return _estado(s)


@router.post("/simulacoes/{sim_id}/pendencias/{pendencia_id}/responder")
def responder(sim_id: str, pendencia_id: str, r: Resposta, request: Request) -> dict[str, Any]:
    s = _sim(sim_id)
    contar_execucao(request)
    try:
        simulacoes.responder(s, pendencia_id, r.resposta, r.gerente)
    except KeyError as e:
        raise HTTPException(404, "pergunta não encontrada nesta simulação") from e
    return _estado(s)
