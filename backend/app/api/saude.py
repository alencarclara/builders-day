"""GET /saude: o que está no ar, o que está sem chave e em que relógio estamos.

Por enquanto diz só se cada serviço tem credencial. Quando os clientes de
`app/clientes/` existirem, cada um informa se a última chamada foi ao vivo ou cache.
"""
from __future__ import annotations

import os
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app import relogio

router = APIRouter()

StatusServico = Literal["configurado", "sem_chave"]

# serviço -> variáveis de ambiente que ele exige (nomes do .env.example)
_SERVICOS: dict[str, tuple[str, ...]] = {
    "fogo_cruzado": ("FOGO_CRUZADO_EMAIL", "FOGO_CRUZADO_PASSWORD"),
    "modelo_agente": ("OPENROUTER_API_KEY",),
    "google_maps": ("GOOGLE_MAPS_API_KEY",),
    "email_resend": ("RESEND_API_KEY", "EMAIL_FROM"),
    "sms_twilio": ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM"),
}


class Relogio(BaseModel):
    modo: relogio.Modo
    agora_utc: str
    agora_local: str


class Saude(BaseModel):
    status: Literal["ok"]
    versao: str
    relogio: Relogio
    servicos: dict[str, StatusServico]


def _status(variaveis: tuple[str, ...]) -> StatusServico:
    return "configurado" if all(os.environ.get(v) for v in variaveis) else "sem_chave"


def _servicos() -> dict[str, StatusServico]:
    servicos = {nome: _status(vs) for nome, vs in _SERVICOS.items()}
    # O agente pode usar a Anthropic direta como reserva (AGENTE_PROVEDOR=anthropic).
    if os.environ.get("AGENTE_PROVEDOR") == "anthropic":
        servicos["modelo_agente"] = _status(("ANTHROPIC_API_KEY",))
    return servicos


@router.get("/saude", response_model=Saude)
def saude() -> Saude:
    agora = relogio.agora()
    return Saude(
        status="ok",
        # O Railway preenche RAILWAY_GIT_COMMIT_SHA a cada deploy.
        versao=os.environ.get("RAILWAY_GIT_COMMIT_SHA", "local")[:7],
        relogio=Relogio(modo=relogio.modo(), agora_utc=agora.isoformat(),
                        agora_local=relogio.local(agora).isoformat()),
        servicos=_servicos(),
    )
