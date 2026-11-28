import json

import pytest

from app.agente.modelo import (ErroModelo, ferramentas_para_openai, mensagens_para_openai,
                               resposta_de_openai)
from app.ferramentas import DEFINICOES


def test_ferramentas_no_formato_de_funcao():
    f = ferramentas_para_openai(DEFINICOES)
    assert len(f) == len(DEFINICOES)
    assert all(x["type"] == "function" and x["function"]["strict"] and
               x["function"]["parameters"]["additionalProperties"] is False for x in f)


def test_ida_e_volta_de_uma_rodada_com_ferramentas():
    corpo = {"model": "anthropic/claude-opus-5.5", "choices": [{"finish_reason": "tool_calls", "message": {
        "content": "Vou consultar.", "reasoning_details": [{"type": "reasoning.text", "text": "..."}],
        "tool_calls": [{"id": "c1", "type": "function",
                        "function": {"name": "ler_relatos",
                                     "arguments": '{"unidade_id": "cf-a", "horas_atras": 3}'}}]}}]}
    r = resposta_de_openai(corpo)
    assert r.stop_reason == "tool_use" and r.modelo == "anthropic/claude-opus-5.5"
    assert [b["type"] for b in r.content] == ["raciocinio", "text", "tool_use"]
    assert r.content[2]["input"] == {"unidade_id": "cf-a", "horas_atras": 3}

    conversa = [
        {"role": "user", "content": "gatilho"},
        {"role": "assistant", "content": r.content},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "c1", "content": "{}"},
            {"type": "tool_result", "tool_use_id": "c2", "content": "unidade não existe", "is_error": True}]},
    ]
    m = mensagens_para_openai("sistema", conversa)
    assert [x["role"] for x in m] == ["system", "user", "assistant", "tool", "tool"]
    assert m[2]["tool_calls"][0]["id"] == "c1" and m[2]["reasoning_details"]
    assert json.loads(m[2]["tool_calls"][0]["function"]["arguments"])["unidade_id"] == "cf-a"
    assert m[3]["tool_call_id"] == "c1" and m[4]["content"].startswith("ERRO: ")


def test_fim_de_turno_e_motivos_de_parada():
    def r(motivo, **msg):
        return resposta_de_openai({"choices": [{"finish_reason": motivo, "message": msg}]})
    assert r("stop", content="resumo").stop_reason == "end_turn"
    assert r("length", content="x").stop_reason == "max_tokens"
    assert r("content_filter", content=None).stop_reason == "refusal"


def test_argumentos_invalidos_nao_derrubam():
    r = resposta_de_openai({"choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "ler_relatos", "arguments": "{quebrado"}}]}}]})
    assert "__argumentos_invalidos__" in r.content[0]["input"]


def test_resposta_de_erro_do_provedor():
    with pytest.raises(ErroModelo):
        resposta_de_openai({"error": {"message": "sem crédito"}})
