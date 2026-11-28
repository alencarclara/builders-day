"""GET /saude: o que está no ar, o que está sem chave e em que relógio estamos.

Diz se cada serviço tem credencial e como foi a última consulta ao Fogo Cruzado
(ao vivo ou cache). Não chama nenhuma API: o Railway consulta esta rota o tempo todo.
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app import clock, servicos as montagem
from app.agente import modelo

router = APIRouter()

StatusServico = Literal["configurado", "sem_chave"]

# serviço -> variáveis de ambiente que ele exige (nomes do .env.example)
_SERVICOS: dict[str, tuple[str, ...]] = {
    "fogo_cruzado": ("FOGO_CRUZADO_EMAIL", "FOGO_CRUZADO_PASSWORD"),
    "modelo_agente": ("OPENROUTER_API_KEY",),
    "google_maps": ("GOOGLE_MAPS_API_KEY",),
    "email_resend": ("RESEND_API_KEY", "EMAIL_FROM"),
    "sms_twilio": ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM"),
    "voz_elevenlabs": ("ELEVENLABS_API_KEY",),
}


class Relogio(BaseModel):
    modo: clock.Modo
    agora_utc: str
    agora_local: str


class ConsultaFogoCruzado(BaseModel):
    origem: Literal["ao_vivo", "cache"]
    quando: str
    erro: str = ""


class Saude(BaseModel):
    status: Literal["ok"]
    versao: str
    relogio: Relogio
    servicos: dict[str, StatusServico]
    # última consulta ao Fogo Cruzado: ao_vivo ou cache (API fora). None = ainda não consultou.
    fogo_cruzado: ConsultaFogoCruzado | None = None
    # provedor e modelo de cada tarefa do agente (fase A na Anthropic; o resto em modelos chineses)
    agente: dict[str, str] = {}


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
    agora = clock.agora()
    return Saude(
        status="ok",
        # O Railway preenche RAILWAY_GIT_COMMIT_SHA a cada deploy.
        versao=os.environ.get("RAILWAY_GIT_COMMIT_SHA", "local")[:7],
        relogio=Relogio(modo=clock.modo(), agora_utc=agora.isoformat(),
                        agora_local=clock.local(agora).isoformat()),
        servicos=_servicos(),
        fogo_cruzado=_ultima_consulta_fc(),
        agente={t: f"{modelo.provedor(t)}:{modelo.modelo_configurado(t)}" for t in modelo.TAREFAS},
    )


def _ultima_consulta_fc() -> ConsultaFogoCruzado | None:
    p = montagem.atual()
    c = p.ultima_consulta_fc if p else None
    if not c:
        return None
    return ConsultaFogoCruzado(origem=c["origem"], quando=clock.local(datetime.fromisoformat(c["quando"])).isoformat(
        timespec="seconds"), erro=c.get("erro", ""))
