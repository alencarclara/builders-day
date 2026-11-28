"""A única fonte de "agora" do backend (REGRAS, seção 4).

Modo ao vivo: hora real. Modo simulado (página Validação): o relógio parte de um
instante do passado e anda `velocidade` vezes mais rápido que o real.
Sempre devolve datetime "aware" em UTC; a conversão para America/Sao_Paulo é na saída.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from app import contexto

FUSO_LOCAL = ZoneInfo("America/Sao_Paulo")
Modo = Literal["ao_vivo", "simulado"]


@dataclass(frozen=True)
class _Simulacao:
    inicio: datetime      # instante simulado no começo
    partida: float        # time.monotonic() no começo
    velocidade: float


_trava = threading.Lock()
_simulacao: _Simulacao | None = None


def agora() -> datetime:
    """Instante atual em UTC: real, simulado, ou o da simulação isolada da requisição."""
    da_requisicao = contexto.agora.get()
    if da_requisicao is not None:
        return da_requisicao
    with _trava:
        sim = _simulacao
    if sim is None:
        return datetime.now(timezone.utc)
    decorrido = (time.monotonic() - sim.partida) * sim.velocidade
    return sim.inicio + timedelta(seconds=decorrido)


def modo() -> Modo:
    if contexto.agora.get() is not None:
        return "simulado"
    with _trava:
        return "ao_vivo" if _simulacao is None else "simulado"


def simular(inicio: datetime, velocidade: float = 1.0) -> None:
    """Liga o relógio simulado a partir de `inicio` (precisa ter fuso)."""
    if inicio.tzinfo is None:
        raise ValueError("inicio precisa ter fuso horário")
    if velocidade <= 0:
        raise ValueError("velocidade precisa ser maior que zero")
    global _simulacao
    with _trava:
        _simulacao = _Simulacao(inicio.astimezone(timezone.utc), time.monotonic(), velocidade)


def voltar_ao_vivo() -> None:
    global _simulacao
    with _trava:
        _simulacao = None


def local(instante: datetime) -> datetime:
    """Converte para o horário de Brasília, para mostrar na tela."""
    return instante.astimezone(FUSO_LOCAL)
