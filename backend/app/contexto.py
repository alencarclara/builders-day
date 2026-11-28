"""O que vale só para a requisição em curso (e para o trabalho em fundo que ela dispara).

Uma simulação de 24/01/2025 (app/simulacoes.py) tem banco e relógio próprios. Quando a requisição
traz `?sim=<id>`, o middleware põe os dois aqui, e `servicos.plataforma()` e `clock.agora()` passam
a responder pela simulação. Sem `?sim=`, ficam vazios e tudo segue ao vivo.
"""
from __future__ import annotations

from contextvars import ContextVar
from datetime import datetime
from typing import Any

plataforma: ContextVar[Any | None] = ContextVar("plataforma_da_requisicao", default=None)
agora: ContextVar[datetime | None] = ContextVar("agora_da_requisicao", default=None)
