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
import os
import time
from dataclasses import dataclass, field  # noqa: F401
from typing import Any, Callable

import httpx

MODELO_OPENROUTER = "anthropic/claude-opus-5.5"  # conferido no catálogo do OpenRouter em 28/11/2026
MODELO_ANTHROPIC = "claude-opus-5-5"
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


def provedor() -> str:
    escolhido = os.environ.get("AGENTE_PROVEDOR", "").strip().lower()
    if escolhido:
        return escolhido
    return "openrouter" if os.environ.get("OPENROUTER_API_KEY") else "anthropic"


def modelo_configurado() -> str:
    if provedor() == "openrouter":
        return os.environ.get("AGENTE_MODELO") or MODELO_OPENROUTER
    return MODELO_ANTHROPIC


def _esforco() -> str:
    return os.environ.get("AGENTE_EFFORT", "medium")


# ----------------------------------------------------------------- OpenRouter
def ferramentas_para_openai(definicoes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"type": "function",
             "function": {"name": d["name"], "description": d["description"],
                          "parameters": d["input_schema"], "strict": bool(d.get("strict"))}}
            for d in definicoes]


def mensagens_para_openai(sistema: str, mensagens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    saida: list[dict[str, Any]] = [{"role": "system", "content": sistema}]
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
    uso = {"tokens_entrada": u.get("prompt_tokens", 0), "tokens_saida": u.get("completion_tokens", 0)}
    if u.get("cost") is not None:
        uso["custo_usd"] = u["cost"]
    return Resposta(parada, blocos, corpo.get("model", ""), uso)


def chamar_openrouter(sistema: str, mensagens: list[dict[str, Any]],
                      definicoes: list[dict[str, Any]]) -> Resposta:
    chave = os.environ.get("OPENROUTER_API_KEY")
    if not chave:
        raise ErroModelo("OPENROUTER_API_KEY não está definida")
    corpo: dict[str, Any] = {
        "model": modelo_configurado(),
        "messages": mensagens_para_openai(sistema, mensagens),
        "tools": ferramentas_para_openai(definicoes),
        "tool_choice": "auto",
        "max_tokens": MAX_TOKENS,
        "reasoning": {"effort": _esforco()},
    }
    reservas = [m.strip() for m in os.environ.get("AGENTE_MODELOS_RESERVA", "").split(",") if m.strip()]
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
                return resposta_de_openai(r.json())
            ultimo = f"erro {r.status_code} do OpenRouter: {r.text[:300]}"
            if r.status_code not in (408, 409, 429) and r.status_code < 500:
                break  # erro do pedido: repetir não adianta
        time.sleep(2 * (tentativa + 1))
    raise ErroModelo(ultimo)


# ------------------------------------------------------------------ Anthropic
def chamar_anthropic(sistema: str, mensagens: list[dict[str, Any]],
                     definicoes: list[dict[str, Any]]) -> Resposta:
    import anthropic  # dependência opcional: só no modo de reserva

    try:
        r = anthropic.Anthropic().beta.messages.create(
            model=MODELO_ANTHROPIC, max_tokens=MAX_TOKENS,
            system=[{"type": "text", "text": sistema, "cache_control": {"type": "ephemeral"}}],
            tools=definicoes, messages=mensagens,
            thinking={"type": "adaptive"}, output_config={"effort": _esforco()},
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


def chamador_padrao() -> Chamador:
    return chamar_openrouter if provedor() == "openrouter" else chamar_anthropic
