"""Rotas do protótipo (PLANO 2.5): relato, painel, decisões e execuções.

Datas saem no horário de Brasília (REGRAS, seção 4). Coordenadas não saem: o produto não
mostra mapa de risco (PLANO 1.6).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import clock, servicos
from app.contratos import Gatilho
from app.regra import placar

router = APIRouter()

Nivel = Literal["baixo", "medio", "alto", "critico"]


def _local(valor: Any) -> Any:
    """Converte datas (datetime ou texto ISO com fuso) para o horário de Brasília, em qualquer profundidade."""
    if isinstance(valor, datetime):
        return clock.local(valor).isoformat(timespec="seconds")
    if isinstance(valor, str) and len(valor) >= 20 and valor[4] == "-" and valor[10] == "T" and valor.endswith("+00:00"):
        try:
            return clock.local(datetime.fromisoformat(valor)).isoformat(timespec="seconds")
        except ValueError:
            return valor
    if isinstance(valor, dict):
        return {k: _local(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_local(v) for v in valor]
    return valor


def _decisao_ou_404(decisao_id: str) -> dict[str, Any]:
    d = servicos.plataforma().obter_decisao(decisao_id)
    if d is None:
        raise HTTPException(404, f"decisão '{decisao_id}' não existe")
    return d


# ------------------------------------------------------------------ relato
class NovoRelato(BaseModel):
    unidade_id: str
    texto: str = Field(min_length=3, max_length=2000)
    autor: str = Field(default="", max_length=120)


@router.post("/relatos", status_code=202)
def criar_relato(r: NovoRelato) -> dict[str, Any]:
    """O gerente (ou o jurado) escreve o que ouviu; o agente começa a investigar na hora."""
    p = servicos.plataforma()
    if p.obter_unidade(r.unidade_id) is None:
        raise HTTPException(404, f"unidade '{r.unidade_id}' não existe")
    rid = p.salvar_relato(r.unidade_id, r.texto.strip(), r.autor.strip())
    eid = servicos.iniciar_fase_a(Gatilho("relato", r.unidade_id, relato_id=rid))
    return {"execucao_id": eid, "relato_id": rid, "status": "rodando"}


# ------------------------------------------------------------------ painel
@router.get("/unidades")
def listar_unidades(todas: bool = False) -> list[dict[str, Any]]:
    """Clínicas da Família (com `todas=true`, todas as unidades do CNES carregadas). Sem coordenadas."""
    tipos = servicos.tipos()
    return [{"id": u.id, "nome": u.nome, "servicos": u.servicos, "hora_abertura": u.hora_abertura}
            for u in servicos.plataforma().listar_unidades()
            if todas or not tipos or placar._eh_clinica(u, tipos)]


@router.get("/painel")
def painel() -> dict[str, Any]:
    """Unidades que têm alguma decisão: nível que vale e o que espera o gerente."""
    p = servicos.plataforma()
    itens = []
    for unidade_id, s in p.situacao_das_unidades().items():
        u = p.obter_unidade(unidade_id)
        vigente, aguardando = s["vigente"], s["aguardando"]
        ref = aguardando or vigente
        d = p.obter_decisao(ref["decisao_id"]) if ref else None
        if aguardando and d:  # revisão manual não tem nível do agente: vale o da regra
            aguardando = {**aguardando, "nivel": d["nivel"]}
        itens.append({
            "unidade_id": unidade_id, "nome": u.nome if u else unidade_id,
            "nivel": vigente["nivel"] if vigente else None,
            "decisao_vigente_id": vigente["decisao_id"] if vigente else None,
            "aguardando_gerente": aguardando,
            "justificativa": d.get("justificativa") if d else None,
            "reavaliar_em": d.get("reavaliar_em") if d else None,
            "origem": d.get("origem_dados") if d else None,
        })
    ordem = {"critico": 0, "alto": 1, "medio": 2, "baixo": 3, None: 4}
    itens.sort(key=lambda i: (i["aguardando_gerente"] is None, ordem[i["nivel"]], i["nome"]))
    return _local({"relogio": clock.modo(), "agora": clock.agora(), "unidades": itens,
                   "pendencias": len(p.listar_pendencias())})


# ------------------------------------------------------------------ decisões
@router.get("/decisoes/{decisao_id}")
def ver_decisao(decisao_id: str) -> dict[str, Any]:
    """A decisão com o porquê: fontes, regra, passos do agente, avisos e o que o gerente fez."""
    p = servicos.plataforma()
    d = _decisao_ou_404(decisao_id)
    u = p.obter_unidade(d["unidade_id"])
    return _local({**d, "unidade_nome": u.nome if u else d["unidade_id"],
                   "passos": p.listar_passos(d["execucao_id"]),
                   "avisos": p.avisos_da_decisao(decisao_id),
                   "historico": p.eventos_da_decisao(decisao_id)})


class Aprovacao(BaseModel):
    gerente: str = Field(min_length=1, max_length=120)
    motivo: str = Field(default="", max_length=1000)


class Mudanca(BaseModel):
    gerente: str = Field(min_length=1, max_length=120)
    nivel: Nivel
    motivo: str = Field(min_length=3, max_length=1000)


class Descarte(BaseModel):
    gerente: str = Field(min_length=1, max_length=120)
    motivo: str = Field(min_length=3, max_length=1000)


def _exige_status(d: dict[str, Any], permitidos: tuple[str, ...]) -> None:
    if d["status"] not in permitidos:
        raise HTTPException(409, f"a decisão está '{d['status']}'; esta ação vale para: {', '.join(permitidos)}")


@router.post("/decisoes/{decisao_id}/aprovar")
def aprovar(decisao_id: str, a: Aprovacao) -> dict[str, Any]:
    """O gerente aprova o nível proposto; o agente segue para cuidar de quem dependia da unidade."""
    d = _decisao_ou_404(decisao_id)
    _exige_status(d, ("pendente_aprovacao", "revisao_manual"))
    nivel = d["nivel"] if d["status"] == "pendente_aprovacao" else (d.get("nivel_regra") or d["nivel"])
    servicos.plataforma().aprovar(decisao_id, nivel, gerente=a.gerente, motivo=a.motivo)
    return {"decisao_id": decisao_id, "status": "vigente", "nivel": nivel,
            "execucao_fase_b": servicos.iniciar_fase_b(decisao_id)}


@router.post("/decisoes/{decisao_id}/mudar")
def mudar(decisao_id: str, m: Mudanca) -> dict[str, Any]:
    """O gerente decide outro nível; a fase B roda com o nível dele e o registro guarda os dois."""
    d = _decisao_ou_404(decisao_id)
    _exige_status(d, ("pendente_aprovacao", "revisao_manual", "vigente"))
    servicos.plataforma().aprovar(decisao_id, m.nivel, gerente=m.gerente, motivo=m.motivo)
    return {"decisao_id": decisao_id, "status": "vigente", "nivel": m.nivel,
            "execucao_fase_b": servicos.iniciar_fase_b(decisao_id)}


@router.post("/decisoes/{decisao_id}/descartar")
def descartar(decisao_id: str, x: Descarte) -> dict[str, Any]:
    d = _decisao_ou_404(decisao_id)
    _exige_status(d, ("pendente_aprovacao", "revisao_manual"))
    servicos.plataforma().descartar(decisao_id, gerente=x.gerente, motivo=x.motivo)
    return {"decisao_id": decisao_id, "status": "descartada"}


# ------------------------------------------------------------------ execuções
@router.get("/execucoes/{execucao_id}")
def ver_execucao(execucao_id: str) -> dict[str, Any]:
    """Estado da execução, passos do agente e decisões. O front consulta até sair de 'rodando'."""
    p = servicos.plataforma()
    e = p.obter_execucao(execucao_id)
    if e is None:
        raise HTTPException(404, f"execução '{execucao_id}' não existe")
    return _local({**e, "passos": p.listar_passos(execucao_id),
                   "decisoes": p.decisoes_da_execucao(execucao_id),
                   "avisos": p.listar_avisos(execucao_id)})
