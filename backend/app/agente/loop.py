"""Loop do agente, fase A ("avaliar"). O modelo escolhe os passos; o código segura os freios.

Entradas oferecidas à plataforma (contratos.py):
    executar(gatilho, plataforma) -> execucao_id
    retomar(pendencia_id, resposta, plataforma) -> execucao_id
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any

import anthropic

from app.contratos import Gatilho, Plataforma
from app.ferramentas import DEFINICOES, ErroFerramenta, Ferramentas
from app.regra import guarda

log = logging.getLogger("agente")

MODELO = "claude-opus-5-5"
PROMPT_VERSAO = "fase_a-v1"
MAX_ITERACOES = 15
MAX_COBRANCAS = 2  # vezes que o loop devolve "você encerrou sem registrar"
_PROMPT = (Path(__file__).parent / "prompts" / "fase_a.md").read_text(encoding="utf-8")


def _cliente() -> anthropic.Anthropic:
    return anthropic.Anthropic()  # lê ANTHROPIC_API_KEY do ambiente


def _chamar(cliente: Any, mensagens: list[dict[str, Any]]) -> Any:
    params: dict[str, Any] = dict(
        model=MODELO,
        max_tokens=16000,
        system=[{"type": "text", "text": _PROMPT, "cache_control": {"type": "ephemeral"}}],
        tools=DEFINICOES,
        messages=mensagens,
        thinking={"type": "adaptive"},
        output_config={"effort": os.environ.get("AGENTE_EFFORT", "medium")},
    )
    if os.environ.get("AGENTE_FALLBACKS", "1") == "1":
        # Se um classificador recusar o pedido, a API refaz no modelo de reserva na mesma chamada.
        return cliente.beta.messages.create(
            **params, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    return cliente.messages.create(**params)


def _bloco(b: Any) -> dict[str, Any]:
    """Blocos do SDK viram dicts JSON, para guardar a conversa e reenviá-la igual."""
    return b if isinstance(b, dict) else b.model_dump(mode="json", exclude_none=True)


def _mensagem_inicial(gatilho: Gatilho, p: Plataforma) -> str:
    u = p.obter_unidade(gatilho.unidade_id)
    agora = p.agora().astimezone(guarda.FUSO)
    linhas = [
        f"Agora: {agora.isoformat(timespec='minutes')} (horário de Brasília).",
        f"Gatilho: {gatilho.tipo}.",
        f"Unidade: {u.nome} (id {u.id}), abre às {u.hora_abertura}." if u else
        f"Unidade do gatilho: id {gatilho.unidade_id}.",
    ]
    if gatilho.relato_id:
        linhas.append(f"Relato que disparou: id {gatilho.relato_id} (leia com ler_relatos).")
    if gatilho.tiroteio_id:
        linhas.append(f"Tiroteio que disparou: id {gatilho.tiroteio_id}.")
    if gatilho.observacao:
        linhas.append(f"Observação: {gatilho.observacao}")
    vig = p.decisao_vigente(gatilho.unidade_id)
    linhas.append(f"Nível vigente da unidade: {vig.nivel} ({vig.status})." if vig
                  else "A unidade ainda não tem decisão hoje.")
    linhas.append("Avalie a situação e registre a decisão de cada unidade afetada.")
    return "\n".join(linhas)


def _revisao_manual(execucao_id: str, gatilho_unidade: str, p: Plataforma, motivo: str) -> None:
    """O agente falhou: a unidade fica com o nível da regra, marcada para alguém olhar."""
    log.warning("execucao %s em revisao manual: %s", execucao_id, motivo)
    u = p.obter_unidade(gatilho_unidade)
    if u is not None:
        f = Ferramentas(p, execucao_id)
        res, origem = f._regra(u)
        agora = p.agora()
        p.salvar_decisao({
            "execucao_id": execucao_id, "unidade_id": u.id, "nivel_agente": None,
            "nivel_regra": res.nivel, "regra_id": res.regra_id, "regra_versao": res.versao,
            "diverge_da_regra": False, "divergencia_da_regra": "", "acoes": [],
            "justificativa": f"Revisão manual: {motivo}. Nível indicado pela regra-guarda.",
            "ids_tiroteios": [e["id"] for e in res.evidencias if e["tipo"] == "tiroteio"],
            "ids_relatos": [e["id"] for e in res.evidencias if e["tipo"] == "relato"],
            "status": "revisao_manual", "reabertura": False, "nivel_anterior": None,
            "reavaliar_em": None, "origem_dados": origem, "criada_em": agora,
            "modelo": MODELO, "prompt_versao": PROMPT_VERSAO,
        })
    p.finalizar_execucao(execucao_id, "revisao_manual", motivo)


class _PlataformaCarimbada:
    """Acrescenta modelo e versão do prompt a toda decisão salva (rastro, REGRAS seção 3)."""

    def __init__(self, p: Plataforma):
        self._p = p

    def __getattr__(self, nome: str) -> Any:
        return getattr(self._p, nome)

    def salvar_decisao(self, decisao: dict[str, Any]) -> str:
        return self._p.salvar_decisao({**decisao, "modelo": MODELO, "prompt_versao": PROMPT_VERSAO})


def _rodar(execucao_id: str, unidade_gatilho: str, mensagens: list[dict[str, Any]],
           ferr: Ferramentas, p: Plataforma, cliente: Any, ordem: int, cobrancas: int) -> str:
    def salvar(extra: dict[str, Any] | None = None) -> None:
        p.salvar_conversa(execucao_id, {
            "mensagens": mensagens, "estado": ferr.exportar_estado(), "ordem": ordem,
            "cobrancas": cobrancas, "unidade_gatilho": unidade_gatilho, **(extra or {})})

    for _ in range(MAX_ITERACOES):
        try:
            resp = _chamar(cliente, mensagens)
        except anthropic.RateLimitError as e:
            _revisao_manual(execucao_id, unidade_gatilho, p, f"limite de uso do modelo atingido ({e})")
            return execucao_id
        except anthropic.APIStatusError as e:
            _revisao_manual(execucao_id, unidade_gatilho, p, f"erro {e.status_code} do modelo")
            return execucao_id
        except anthropic.APIConnectionError:
            _revisao_manual(execucao_id, unidade_gatilho, p, "sem conexão com o modelo")
            return execucao_id

        conteudo = [_bloco(b) for b in resp.content]
        mensagens.append({"role": "assistant", "content": conteudo})

        if resp.stop_reason in ("refusal", "max_tokens"):
            _revisao_manual(execucao_id, unidade_gatilho, p, f"o modelo parou com '{resp.stop_reason}'")
            return execucao_id

        usos = [b for b in conteudo if b.get("type") == "tool_use"]
        if not usos:
            # Conferência da fase A: ninguém encerra sem decisão ou pergunta registrada.
            if not ferr.unidades_decididas and not ferr.pendencias_abertas and cobrancas < MAX_COBRANCAS:
                cobrancas += 1
                mensagens.append({"role": "user", "content":
                                  "Você encerrou sem registrar decisão nem abrir pergunta ao gerente. "
                                  "Registre a decisão da unidade do gatilho com registrar_decisao, "
                                  "ou use pedir_humano se não for possível decidir."})
                continue
            if not ferr.unidades_decididas and not ferr.pendencias_abertas:
                _revisao_manual(execucao_id, unidade_gatilho, p, "o agente encerrou sem decidir")
                return execucao_id
            resumo = "\n".join(b["text"] for b in conteudo if b.get("type") == "text").strip()
            salvar()
            p.finalizar_execucao(execucao_id, "concluida", resumo)
            return execucao_id

        resultados: list[dict[str, Any]] = []
        pausa: dict[str, Any] | None = None
        for uso in usos:
            nome, entrada = uso["name"], uso.get("input") or {}
            ordem += 1
            inicio = time.monotonic()
            if nome == "pedir_humano" and pausa is None:
                try:
                    pid = p.criar_pendencia(execucao_id, entrada["unidade_id"], entrada["motivo"],
                                            entrada["pergunta"], uso["id"])
                except KeyError as e:
                    texto, erro = f"Campo obrigatório ausente em pedir_humano: {e}.", True
                else:
                    ferr.pendencias_abertas += 1
                    pausa = {"pendencia_id": pid, "tool_use_id": uso["id"]}
                    p.salvar_passo(execucao_id, ordem, nome, entrada,
                                   f"pendência {pid} aberta; aguardando o gerente", 0, None, False)
                    continue
                origem = None
            else:
                try:
                    texto, origem = ferr.executar(nome, entrada)
                    erro = False
                except ErroFerramenta as e:
                    texto, origem, erro = str(e), None, True
                except TypeError as e:  # argumentos fora do esquema
                    texto, origem, erro = f"Argumentos inválidos para {nome}: {e}", None, True
                except Exception as e:  # falha de serviço externo não derruba a execução
                    log.exception("falha na ferramenta %s", nome)
                    texto, origem, erro = (f"A ferramenta {nome} falhou agora ({type(e).__name__}). "
                                           "Siga com o que já tem ou use pedir_humano."), None, True
            p.salvar_passo(execucao_id, ordem, nome, entrada, texto[:2000],
                           int((time.monotonic() - inicio) * 1000), origem, erro)
            r: dict[str, Any] = {"type": "tool_result", "tool_use_id": uso["id"], "content": texto}
            if erro:
                r["is_error"] = True
            resultados.append(r)

        if pausa is not None:
            salvar({"resultados_parciais": resultados, **pausa})
            p.finalizar_execucao(execucao_id, "aguardando_humano", "aguardando resposta do gerente")
            return execucao_id

        mensagens.append({"role": "user", "content": resultados})
        salvar()

    _revisao_manual(execucao_id, unidade_gatilho, p, f"o agente passou de {MAX_ITERACOES} rodadas")
    return execucao_id


def executar(gatilho: Gatilho, plataforma: Plataforma, cliente: Any | None = None) -> str:
    """Roda a fase A para um gatilho. Devolve o id da execução (concluída, pausada ou em revisão)."""
    p = _PlataformaCarimbada(plataforma)
    execucao_id = p.criar_execucao(gatilho)
    mensagens = [{"role": "user", "content": _mensagem_inicial(gatilho, p)}]
    return _rodar(execucao_id, gatilho.unidade_id, mensagens, Ferramentas(p, execucao_id),
                  p, cliente or _cliente(), ordem=0, cobrancas=0)


def retomar(pendencia_id: str, resposta: str, plataforma: Plataforma, cliente: Any | None = None) -> str:
    """O gerente respondeu a um pedir_humano: a mesma execução continua de onde parou."""
    p = _PlataformaCarimbada(plataforma)
    pend = p.obter_pendencia(pendencia_id)
    if pend is None:
        raise ValueError(f"pendência '{pendencia_id}' não existe")
    execucao_id = pend["execucao_id"]
    conversa = p.carregar_conversa(execucao_id)
    if not conversa or conversa.get("pendencia_id") != pendencia_id:
        raise ValueError(f"a execução '{execucao_id}' não está aguardando esta pendência")
    resultados = list(conversa["resultados_parciais"]) + [{
        "type": "tool_result", "tool_use_id": conversa["tool_use_id"],
        "content": json.dumps({"resposta_do_gerente": resposta}, ensure_ascii=False)}]
    mensagens = conversa["mensagens"] + [{"role": "user", "content": resultados}]
    ferr = Ferramentas(p, execucao_id, conversa["estado"])
    ferr.pendencias_abertas = max(0, ferr.pendencias_abertas - 1)
    # Depois da resposta, a unidade precisa de decisão: zera o contador para a conferência valer.
    return _rodar(execucao_id, conversa["unidade_gatilho"], mensagens, ferr, p,
                  cliente or _cliente(), ordem=conversa["ordem"], cobrancas=conversa["cobrancas"])
