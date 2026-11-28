"""Chamada ao modelo. O loop conversa num formato interno de blocos; aqui ele é traduzido.

Provedor padrão: OpenRouter (PLANO, seção 2.1), chave em OPENROUTER_API_KEY e modelo em
AGENTE_MODELO. A API da Anthropic direta fica como reserva (AGENTE_PROVEDOR=anthropic).

Formato interno (o que o loop guarda e reenvia):
    {"role": "user", "content": "texto"}
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id", "content", "is_error"?}]}
    {"role": "assistant", "content": [{"type": "text"|"tool_use"|...}]}
"""
from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field  # noqa: F401
from typing import Any, Callable

import httpx

log = logging.getLogger("modelo")

URL_OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
MAX_TOKENS = 16000
TENTATIVAS = 3


class ErroModelo(Exception):
    """Qualquer falha ao chamar o modelo. O loop leva a unidade para revisão manual."""


@dataclass
class Resposta:
    stop_reason: str               # end_turn | tool_use | max_tokens | refusal
    content: list[dict[str, Any]]  # blocos no formato interno
    modelo: str = ""               # quem respondeu de fato (pode ser um modelo de reserva)
    uso: dict[str, Any] | None = None  # tokens_entrada, tokens_saida, custo_usd (se informado)


Chamador = Callable[[str, list[dict[str, Any]], list[dict[str, Any]]], Resposta]


_CHAVE = {"anthropic": "ANTHROPIC_API_KEY", "openrouter": "OPENROUTER_API_KEY"}


def _outro(p: str) -> str:
    return "openrouter" if p == "anthropic" else "anthropic"


def _tem_chave(p: str) -> bool:
    return bool(os.environ.get(_CHAVE.get(p, "")))


def provedor(tarefa: str = "fase_a") -> str:
    """Provedor da tarefa: o configurado, ou o outro quando só ele tem chave."""
    escolhido = (os.environ.get(f"AGENTE_PROVEDOR_{tarefa.upper()}") or os.environ.get("AGENTE_PROVEDOR")
                 or TAREFAS.get(tarefa, TAREFAS["fase_a"])["provedor"]).strip().lower()
    if escolhido not in _CHAVE:
        escolhido = TAREFAS.get(tarefa, TAREFAS["fase_a"])["provedor"]
    if not _tem_chave(escolhido) and _tem_chave(_outro(escolhido)):
        return _outro(escolhido)
    return escolhido


# Provedor, modelo, reservas e esforço de raciocínio por tarefa.
#   - Quem pensa o nível de risco (fase A) roda na API da Anthropic.
#   - As partes mais simples (fase B: agenda, encaminhar, redigir avisos; e o comentário do placar)
#     rodam em modelos de empresas chinesas pelo OpenRouter. Os freios e a conferência dessas partes
#     estão em código, então o modelo erra pouco sem ser pego.
# Cada tarefa tem um modelo em cada provedor: se o provedor dela falhar ou não tiver chave, o outro
# assume (ver chamador_padrao). Tudo pode ser trocado por variável de ambiente, sem mexer no código:
# AGENTE_PROVEDOR_<TAREFA>, AGENTE_MODELO_<TAREFA>, AGENTE_RESERVA_<TAREFA> (lista separada por
# vírgula, só no OpenRouter) e AGENTE_EFFORT_<TAREFA>, com TAREFA em FASE_A, FASE_B, RESPOSTA ou COMENTARIO.
GLM, DEEPSEEK_FLASH, QWEN_FLASH, QWEN_MAX = ("z-ai/glm-5.3", "deepseek/deepseek-v4.1-flash",
                                             "qwen/qwen3.8-flash", "qwen/qwen4-max")
TAREFAS: dict[str, dict[str, Any]] = {
    "fase_a": {"provedor": "anthropic", "anthropic": "claude-opus-5-5", "openrouter": QWEN_MAX,
               "reservas": [GLM], "esforco": "medium"},
    "fase_b": {"provedor": "openrouter", "openrouter": GLM, "anthropic": "claude-sonnet-5-5",
               "reservas": [DEEPSEEK_FLASH, QWEN_FLASH], "esforco": "medium"},
    "comentario": {"provedor": "openrouter", "openrouter": GLM, "anthropic": "claude-sonnet-5-5",
                   "reservas": [DEEPSEEK_FLASH, QWEN_FLASH], "esforco": "medium"},
    # tratar a resposta do paciente à oferta de remarcação: curta, com freios em código
    "resposta": {"provedor": "openrouter", "openrouter": GLM, "anthropic": "claude-sonnet-5-5",
                 "reservas": [DEEPSEEK_FLASH, QWEN_FLASH], "esforco": "medium"},
    # conversar por voz com o paciente: cada fala precisa sair em poucos segundos
    "ligacao": {"provedor": "openrouter", "openrouter": GLM, "anthropic": "claude-haiku-5-5",
                "reservas": [DEEPSEEK_FLASH, QWEN_FLASH], "esforco": "low"},
}


def _da_tarefa(tarefa: str, campo: str) -> str | None:
    return os.environ.get(f"{campo}_{tarefa.upper()}")


def modelo_configurado(tarefa: str = "fase_a", no_provedor: str | None = None) -> str:
    cfg = TAREFAS.get(tarefa, TAREFAS["fase_a"])
    p = no_provedor or provedor(tarefa)
    escolhido = _da_tarefa(tarefa, "AGENTE_MODELO")
    # o modelo pedido por variável vale para o provedor a que pertence ("fornecedor/modelo" = OpenRouter)
    if escolhido and ("/" in escolhido) == (p == "openrouter"):
        return escolhido
    return cfg[p]


def reservas_configuradas(tarefa: str = "fase_a") -> list[str]:
    """Modelos que o OpenRouter tenta, em ordem, se o principal estiver indisponível."""
    bruto = _da_tarefa(tarefa, "AGENTE_RESERVA")
    lista = ([m.strip() for m in bruto.split(",") if m.strip()] if bruto is not None
             else list(TAREFAS.get(tarefa, TAREFAS["fase_a"])["reservas"]))
    principal = modelo_configurado(tarefa, "openrouter")
    return [m for m in lista if m != principal]


def _esforco(tarefa: str = "fase_a") -> str:
    return (_da_tarefa(tarefa, "AGENTE_EFFORT") or os.environ.get("AGENTE_EFFORT")
            or TAREFAS.get(tarefa, TAREFAS["fase_a"])["esforco"])


# ----------------------------------------------------------------- OpenRouter
URL_CHAVE_OPENROUTER = "https://openrouter.ai/api/v1/key"
TETO_PADRAO_USD = 5.0      # o limite diário da chave do time; AGENTE_TETO_OPENROUTER_USD troca (0 desliga)
_CONFERIR_A_CADA_S = 60.0
_gasto: dict[str, Any] = {"quando": 0.0, "usd": None}


def gasto_openrouter_hoje() -> float | None:
    """Quanto a chave já gastou hoje, segundo o próprio OpenRouter (inclui o que outros gastaram com ela).
    Consulta no máximo uma vez por minuto. None se não deu para saber."""
    agora = time.monotonic()
    if _gasto["usd"] is None or agora - _gasto["quando"] > _CONFERIR_A_CADA_S:
        _gasto["quando"] = agora
        try:
            r = httpx.get(URL_CHAVE_OPENROUTER, timeout=8,
                          headers={"Authorization": f"Bearer {os.environ.get('OPENROUTER_API_KEY', '')}"})
            _gasto["usd"] = float((r.json().get("data") or {}).get("usage_daily"))
        except Exception:  # sem resposta: segue sem travar por isso
            log.warning("não foi possível conferir o gasto da chave do OpenRouter")
    return _gasto["usd"]


def teto_openrouter_usd() -> float:
    try:
        return float(os.environ.get("AGENTE_TETO_OPENROUTER_USD", TETO_PADRAO_USD))
    except ValueError:
        return TETO_PADRAO_USD


def _conferir_teto() -> None:
    """Freio de custo: passou do teto do dia, o OpenRouter deixa de ser chamado. O chamador da tarefa
    tenta o outro provedor; sem ele, a unidade vai para revisão manual com o nível da regra."""
    teto, gasto = teto_openrouter_usd(), gasto_openrouter_hoje()
    if teto > 0 and gasto is not None and gasto >= teto:
        raise ErroModelo(f"teto de gasto do OpenRouter atingido hoje (US$ {gasto:.2f} de US$ {teto:.2f})")


def ferramentas_para_openai(definicoes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"type": "function",
             "function": {"name": d["name"], "description": d["description"],
                          "parameters": d["input_schema"], "strict": bool(d.get("strict"))}}
            for d in definicoes]


def mensagens_para_openai(sistema: str, mensagens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # O prompt fixo (com as ferramentas, que vêm antes dele) é igual em todas as rodadas de uma
    # execução: marcado para cache, as rodadas seguintes pagam uma fração do preço de entrada.
    saida: list[dict[str, Any]] = [{"role": "system", "content": [
        {"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}]}]
    for m in mensagens:
        conteudo = m["content"]
        if isinstance(conteudo, str):
            saida.append({"role": m["role"], "content": conteudo})
        elif m["role"] == "user":
            # resultados de ferramenta: uma mensagem role "tool" por resultado, todas em sequência
            for b in conteudo:
                texto = b["content"]
                saida.append({"role": "tool", "tool_call_id": b["tool_use_id"],
                              "content": f"ERRO: {texto}" if b.get("is_error") else texto})
        else:
            msg: dict[str, Any] = {"role": "assistant"}
            texto = "\n".join(b["text"] for b in conteudo if b.get("type") == "text")
            msg["content"] = texto or None
            chamadas = [{"id": b["id"], "type": "function",
                         "function": {"name": b["name"],
                                      "arguments": json.dumps(b.get("input") or {}, ensure_ascii=False)}}
                        for b in conteudo if b.get("type") == "tool_use"]
            if chamadas:
                msg["tool_calls"] = chamadas
            # o raciocínio volta igual ao que veio, para o modelo manter o fio entre as rodadas
            for b in conteudo:
                if b.get("type") == "raciocinio":
                    msg["reasoning_details"] = b["detalhes"]
            saida.append(msg)
    return saida


_PARADA = {"tool_calls": "tool_use", "stop": "end_turn", "length": "max_tokens", "content_filter": "refusal"}


def resposta_de_openai(corpo: dict[str, Any]) -> Resposta:
    try:
        escolha = corpo["choices"][0]
        msg = escolha["message"]
    except (KeyError, IndexError, TypeError) as e:
        erro = corpo.get("error") if isinstance(corpo, dict) else None
        raise ErroModelo(f"resposta sem conteúdo do provedor: {erro or e}") from e
    blocos: list[dict[str, Any]] = []
    if msg.get("reasoning_details"):
        blocos.append({"type": "raciocinio", "detalhes": msg["reasoning_details"]})
    if msg.get("content"):
        blocos.append({"type": "text", "text": msg["content"]})
    for c in msg.get("tool_calls") or []:
        bruto = c["function"].get("arguments") or "{}"
        try:
            entrada = json.loads(bruto)
            if not isinstance(entrada, dict):
                raise ValueError("argumentos não são um objeto")
        except ValueError:
            # JSON inválido vira erro de ferramenta, e o agente corrige na rodada seguinte
            entrada = {"__argumentos_invalidos__": bruto[:500]}
        blocos.append({"type": "tool_use", "id": c["id"], "name": c["function"]["name"], "input": entrada})
    parada = _PARADA.get(escolha.get("finish_reason") or "", "end_turn")
    if any(b["type"] == "tool_use" for b in blocos):
        parada = "tool_use"
    u = corpo.get("usage") or {}
    uso = {"tokens_entrada": u.get("prompt_tokens", 0), "tokens_saida": u.get("completion_tokens", 0),
           "tokens_cache": (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0}
    if u.get("cost") is not None:
        uso["custo_usd"] = u["cost"]
    return Resposta(parada, blocos, corpo.get("model", ""), uso)


def chamar_openrouter(sistema: str, mensagens: list[dict[str, Any]],
                      definicoes: list[dict[str, Any]], tarefa: str = "fase_a") -> Resposta:
    chave = os.environ.get("OPENROUTER_API_KEY")
    if not chave:
        raise ErroModelo("OPENROUTER_API_KEY não está definida")
    _conferir_teto()
    corpo: dict[str, Any] = {
        "model": modelo_configurado(tarefa, "openrouter"),
        "messages": mensagens_para_openai(sistema, mensagens),
        "max_tokens": MAX_TOKENS,
        "reasoning": {"effort": _esforco(tarefa)},
        "usage": {"include": True},  # devolve o custo da chamada
    }
    if definicoes:
        corpo["tools"] = ferramentas_para_openai(definicoes)
        corpo["tool_choice"] = "auto"
    reservas = reservas_configuradas(tarefa)
    if reservas:
        corpo["models"] = [corpo["model"], *reservas]  # o OpenRouter tenta na ordem
    ultimo = ""
    for tentativa in range(TENTATIVAS):
        try:
            r = httpx.post(URL_OPENROUTER, json=corpo, timeout=180,
                           headers={"Authorization": f"Bearer {chave}"})
        except httpx.HTTPError as e:
            ultimo = f"sem conexão com o OpenRouter ({type(e).__name__})"
        else:
            if r.status_code == 200:
                resposta = resposta_de_openai(r.json())
                if _gasto["usd"] is not None:  # soma local até a próxima conferência
                    _gasto["usd"] += (resposta.uso or {}).get("custo_usd") or 0.0
                return resposta
            ultimo = f"erro {r.status_code} do OpenRouter: {r.text[:300]}"
            if r.status_code not in (408, 409, 429) and r.status_code < 500:
                break  # erro do pedido: repetir não adianta
        time.sleep(2 * (tentativa + 1))
    raise ErroModelo(ultimo)


# ------------------------------------------------------------------ Anthropic
def chamar_anthropic(sistema: str, mensagens: list[dict[str, Any]],
                     definicoes: list[dict[str, Any]], tarefa: str = "fase_a") -> Resposta:
    import anthropic  # dependência opcional: só no modo de reserva

    # Uma conversa que começou no OpenRouter pode chegar aqui (troca de provedor por falha): os blocos
    # de raciocínio de outros modelos não existem para a API da Anthropic e ficam de fora.
    limpas = [m if isinstance(m["content"], str) else
              {**m, "content": [b for b in m["content"] if b.get("type") != "raciocinio"]} for m in mensagens]
    try:
        r = anthropic.Anthropic().beta.messages.create(
            model=modelo_configurado(tarefa, "anthropic"), max_tokens=MAX_TOKENS,
            system=[{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
            tools=definicoes, messages=limpas,
            thinking={"type": "adaptive"}, output_config={"effort": _esforco(tarefa)},
            # se um classificador recusar, a API refaz no modelo de reserva na mesma chamada
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
    except anthropic.RateLimitError as e:
        raise ErroModelo("limite de uso do modelo atingido") from e
    except anthropic.APIStatusError as e:
        raise ErroModelo(f"erro {e.status_code} da API da Anthropic") from e
    except anthropic.APIConnectionError as e:
        raise ErroModelo("sem conexão com a API da Anthropic") from e
    blocos = [b.model_dump(mode="json", exclude_none=True) for b in r.content]
    uso = {"tokens_entrada": getattr(r.usage, "input_tokens", 0) or 0,
           "tokens_saida": getattr(r.usage, "output_tokens", 0) or 0}
    return Resposta(r.stop_reason or "end_turn", blocos, r.model, uso)


_CHAMAR = {"openrouter": chamar_openrouter, "anthropic": chamar_anthropic}


def chamador_padrao(tarefa: str = "fase_a") -> Chamador:
    """Chamador da tarefa, com modelo, reservas e esforço. Se o provedor dela falhar, o outro assume."""
    def chamar(sistema: str, mensagens: list[dict[str, Any]], definicoes: list[dict[str, Any]]) -> Resposta:
        principal = provedor(tarefa)
        try:
            return _CHAMAR[principal](sistema, mensagens, definicoes, tarefa)
        except ErroModelo as e:
            reserva = _outro(principal)
            if not _tem_chave(reserva):
                raise
            log.warning("%s falhou na tarefa %s (%s); tentando %s", principal, tarefa, e, reserva)
            return _CHAMAR[reserva](sistema, mensagens, definicoes, tarefa)
    return chamar
