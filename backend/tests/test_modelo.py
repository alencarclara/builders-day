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
    assert m[0]["content"][0]["cache_control"] == {"type": "ephemeral"}  # prompt fixo em cache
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


VARIAVEIS = [f"AGENTE_{c}_{t}" for c in ("PROVEDOR", "MODELO", "RESERVA", "EFFORT")
             for t in ("FASE_A", "FASE_B", "COMENTARIO")] + ["AGENTE_PROVEDOR", "AGENTE_EFFORT"]


@pytest.fixture
def ambiente(monkeypatch):
    for v in VARIAVEIS:
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "teste-a")
    monkeypatch.setenv("OPENROUTER_API_KEY", "teste-o")
    from app.agente import modelo
    monkeypatch.delenv("AGENTE_TETO_OPENROUTER_USD", raising=False)
    monkeypatch.setattr(modelo, "gasto_openrouter_hoje", lambda: 0.0)  # sem rede nos testes
    return monkeypatch


def test_quem_pensa_o_nivel_fica_na_anthropic_e_o_resto_em_modelos_chineses(ambiente):
    from app.agente import modelo
    assert modelo.provedor("fase_a") == "anthropic" and modelo.modelo_configurado("fase_a") == "claude-opus-5-5"
    for tarefa in ("fase_b", "comentario"):
        assert modelo.provedor(tarefa) == "openrouter"
        principal, reservas = modelo.modelo_configurado(tarefa), modelo.reservas_configuradas(tarefa)
        assert principal not in reservas and reservas
        for m in [principal, *reservas]:  # só empresas chinesas no OpenRouter
            assert m.split("/")[0] in ("z-ai", "deepseek", "qwen", "moonshotai", "minimax", "tencent"), m


def test_sem_a_chave_do_provedor_da_tarefa_o_outro_assume(ambiente):
    from app.agente import modelo
    ambiente.delenv("OPENROUTER_API_KEY")
    assert modelo.provedor("fase_b") == "anthropic" and modelo.modelo_configurado("fase_b") == "claude-sonnet-5-5"
    ambiente.setenv("OPENROUTER_API_KEY", "teste-o")
    ambiente.delenv("ANTHROPIC_API_KEY")
    assert modelo.provedor("fase_a") == "openrouter" and "/" in modelo.modelo_configurado("fase_a")


def test_troca_por_variavel_de_ambiente_so_para_uma_tarefa(ambiente):
    from app.agente import modelo
    ambiente.setenv("AGENTE_MODELO_FASE_B", "deepseek/deepseek-v4.1-flash")
    ambiente.setenv("AGENTE_RESERVA_FASE_B", "qwen/qwen3.8-flash, deepseek/deepseek-v4.1-flash")
    ambiente.setenv("AGENTE_EFFORT_FASE_B", "low")
    assert modelo.modelo_configurado("fase_b") == "deepseek/deepseek-v4.1-flash"
    assert modelo.reservas_configuradas("fase_b") == ["qwen/qwen3.8-flash"]  # o principal sai das reservas
    assert modelo._esforco("fase_b") == "low" and modelo._esforco("fase_a") == "medium"
    assert modelo.modelo_configurado("comentario") == modelo.TAREFAS["comentario"]["openrouter"]
    ambiente.setenv("AGENTE_PROVEDOR_FASE_A", "openrouter")
    assert modelo.provedor("fase_a") == "openrouter" and modelo.provedor("fase_b") == "openrouter"


class _R:
    status_code = 200

    def __init__(self, modelo_que_respondeu):
        self._m = modelo_que_respondeu

    def json(self):
        return {"model": self._m, "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10, "cost": 0.002,
                          "prompt_tokens_details": {"cached_tokens": 80}}}


def test_corpo_do_pedido_ao_openrouter_leva_modelo_reservas_e_custo(ambiente):
    from app.agente import modelo
    enviados = []
    ambiente.setattr(modelo.httpx, "post",
                     lambda url, json, **kw: (enviados.append(json), _R("deepseek/deepseek-v4.1-flash"))[1])
    r = modelo.chamador_padrao("fase_b")("sistema", [{"role": "user", "content": "oi"}], DEFINICOES)
    corpo = enviados[0]
    assert corpo["model"] == modelo.TAREFAS["fase_b"]["openrouter"]
    assert corpo["models"] == [corpo["model"], *modelo.TAREFAS["fase_b"]["reservas"]]
    assert corpo["usage"] == {"include": True} and corpo["reasoning"] == {"effort": "medium"}
    assert r.modelo == "deepseek/deepseek-v4.1-flash"  # respondeu uma reserva: é esse nome que vai ao registro
    assert r.uso == {"tokens_entrada": 100, "tokens_saida": 10, "tokens_cache": 80, "custo_usd": 0.002}
    modelo.chamador_padrao("comentario")("sistema", [{"role": "user", "content": "oi"}], [])
    assert "tools" not in enviados[1]


def test_se_o_provedor_da_tarefa_falhar_o_outro_responde(ambiente):
    from app.agente import modelo
    chamadas = []

    def openrouter_fora(sistema, mensagens, definicoes, tarefa):
        chamadas.append(("openrouter", tarefa))
        raise modelo.ErroModelo("erro 402 do OpenRouter: sem crédito")

    def anthropic_ok(sistema, mensagens, definicoes, tarefa):
        chamadas.append(("anthropic", tarefa))
        return modelo.Resposta("end_turn", [{"type": "text", "text": "ok"}], "claude-sonnet-5-5")

    ambiente.setitem(modelo._CHAMAR, "openrouter", openrouter_fora)
    ambiente.setitem(modelo._CHAMAR, "anthropic", anthropic_ok)
    r = modelo.chamador_padrao("fase_b")("sistema", [{"role": "user", "content": "oi"}], [])
    assert chamadas == [("openrouter", "fase_b"), ("anthropic", "fase_b")] and r.modelo == "claude-sonnet-5-5"
    # sem a outra chave, o erro sobe e o loop leva a unidade para revisão manual
    ambiente.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(modelo.ErroModelo):
        modelo.chamador_padrao("fase_b")("sistema", [{"role": "user", "content": "oi"}], [])


def test_teto_de_gasto_do_openrouter_para_as_chamadas_e_o_outro_provedor_assume(ambiente):
    from app.agente import modelo
    assert modelo.teto_openrouter_usd() == 5.0  # padrão: o limite diário da chave
    ambiente.setenv("AGENTE_TETO_OPENROUTER_USD", "2.5")
    ambiente.setattr(modelo, "gasto_openrouter_hoje", lambda: 2.61)  # acima do teto de 2,5 definido acima
    ambiente.setattr(modelo.httpx, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("não deveria chamar")))
    with pytest.raises(modelo.ErroModelo, match="teto de gasto"):
        modelo.chamar_openrouter("sistema", [{"role": "user", "content": "oi"}], [], "fase_b")
    # com a chave da Anthropic, a tarefa continua no outro provedor
    ambiente.setitem(modelo._CHAMAR, "anthropic",
                     lambda s, m, d, tarefa: modelo.Resposta("end_turn", [{"type": "text", "text": "ok"}], "claude-sonnet-5-5"))
    assert modelo.chamador_padrao("fase_b")("sistema", [{"role": "user", "content": "oi"}], []).modelo == "claude-sonnet-5-5"
    # teto configurável; 0 desliga
    ambiente.setenv("AGENTE_TETO_OPENROUTER_USD", "0")
    ambiente.setattr(modelo.httpx, "post", lambda url, json, **kw: _R("z-ai/glm-5.3"))
    assert modelo.chamar_openrouter("sistema", [{"role": "user", "content": "oi"}], [], "fase_b").modelo == "z-ai/glm-5.3"


def test_gasto_e_conferido_no_openrouter_no_maximo_uma_vez_por_minuto(monkeypatch):
    from app.agente import modelo
    consultas = []

    class K:
        def json(self):
            return {"data": {"usage_daily": 1.25}}

    monkeypatch.setattr(modelo, "_gasto", {"quando": 0.0, "usd": None})
    monkeypatch.setattr(modelo.httpx, "get", lambda url, **kw: (consultas.append(url), K())[1])
    assert modelo.gasto_openrouter_hoje() == 1.25 and modelo.gasto_openrouter_hoje() == 1.25
    assert len(consultas) == 1
    # sem resposta do OpenRouter, não trava
    monkeypatch.setattr(modelo, "_gasto", {"quando": 0.0, "usd": None})
    monkeypatch.setattr(modelo.httpx, "get", lambda url, **kw: (_ for _ in ()).throw(TimeoutError()))
    assert modelo.gasto_openrouter_hoje() is None
    modelo._conferir_teto()  # não levanta
