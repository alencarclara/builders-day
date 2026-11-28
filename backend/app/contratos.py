"""Costura entre as duas frentes do backend (PLANO, seção 3.3).

PROPOSTA INICIAL, escrita pela frente do agente. A frente da plataforma revisa e,
depois de combinado, mudanças aqui são avisadas antes.

- A PLATAFORMA implementa o protocolo `Plataforma` (banco, clientes externos, relógio).
- O AGENTE oferece `app.agente.loop.executar` e `app.agente.loop.retomar`,
  e `app.regra.guarda.avaliar`.

Todo datetime é "aware" e em UTC. A conversão para America/Sao_Paulo acontece na saída.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol

Nivel = Literal["baixo", "medio", "alto", "critico"]
ORDEM_NIVEL: dict[str, int] = {"baixo": 0, "medio": 1, "alto": 2, "critico": 3}

# REGRAS, seção 1: todo dado devolvido carrega a origem.
Origem = Literal["ao_vivo", "cache", "historico", "sintetico", "simulado"]

StatusDecisao = Literal[
    "vigente",             # executada: vale agora
    "pendente_aprovacao",  # alto/crítico ou reabertura: espera o gerente
    "revisao_manual",      # o agente falhou; vale o nível da regra até alguém olhar
    "substituida",
    "descartada",
]
StatusExecucao = Literal["rodando", "aguardando_humano", "concluida", "revisao_manual"]


@dataclass
class Unidade:
    id: str
    nome: str
    lat: float
    lon: float
    servicos: list[str] = field(default_factory=list)
    hora_abertura: str = "07:00"  # horário local (America/Sao_Paulo)


@dataclass
class Tiroteio:
    id: str
    quando: datetime
    lat: float
    lon: float
    acao_policial: bool = False
    vitimas: int = 0


@dataclass
class Relato:
    id: str
    unidade_id: str
    texto: str
    quando: datetime
    autor: str = ""


@dataclass
class Gatilho:
    tipo: Literal["relato", "tiroteio", "reavaliacao", "manual"]
    unidade_id: str
    relato_id: str | None = None
    tiroteio_id: str | None = None
    observacao: str = ""


@dataclass
class DecisaoVigente:
    id: str
    unidade_id: str
    nivel: Nivel
    status: StatusDecisao


class Plataforma(Protocol):
    """O que a plataforma oferece ao agente."""

    # relógio único (real no ao vivo, simulado na Validação)
    def agora(self) -> datetime: ...

    # leitura
    def obter_unidade(self, unidade_id: str) -> Unidade | None: ...
    def buscar_unidades(self, lat: float, lon: float, raio_m: float) -> list[Unidade]: ...
    def buscar_tiroteios(
        self, lat: float, lon: float, raio_m: float, desde: datetime, ate: datetime
    ) -> tuple[list[Tiroteio], Origem]: ...
    def ler_relatos(self, unidade_id: str, desde: datetime) -> list[Relato]: ...
    def decisao_vigente(self, unidade_id: str) -> DecisaoVigente | None: ...

    # registro (só acréscimo)
    def criar_execucao(self, gatilho: Gatilho) -> str: ...
    def salvar_passo(
        self, execucao_id: str, ordem: int, ferramenta: str, entrada: dict[str, Any],
        saida: str, duracao_ms: int, origem: str | None, erro: bool,
    ) -> None: ...
    def salvar_decisao(self, decisao: dict[str, Any]) -> str: ...
    def finalizar_execucao(self, execucao_id: str, status: StatusExecucao, resumo: str) -> None: ...

    # pausa e retomada (pedir_humano)
    def criar_pendencia(
        self, execucao_id: str, unidade_id: str, motivo: str, pergunta: str, tool_use_id: str
    ) -> str: ...
    def obter_pendencia(self, pendencia_id: str) -> dict[str, Any] | None: ...
    def salvar_conversa(self, execucao_id: str, conversa: dict[str, Any]) -> None: ...
    def carregar_conversa(self, execucao_id: str) -> dict[str, Any] | None: ...
