from app.agente import loop
from app.agente.modelo import ErroModelo, Resposta
from app.contratos import Gatilho
from tests.fakes import cenario


class ClienteFalso:
    """Faz o papel do modelo: devolve respostas roteirizadas no formato interno."""

    def __init__(self, roteiro):
        self.roteiro = list(roteiro)
        self.chamadas = []

    def __call__(self, sistema, mensagens, definicoes):
        self.chamadas.append({"messages": list(mensagens)})
        # roteiro esgotado: o "modelo" só confirma o encerramento (cobre a revisão final)
        return self.roteiro.pop(0) if self.roteiro else fim("Mantenho o que registrei.")


def usa(*usos):
    return Resposta("tool_use", [
        {"type": "tool_use", "id": f"tu-{n}-{i}", "name": n, "input": e} for i, (n, e) in enumerate(usos)])


def fim(texto="Resumo para o gerente."):
    return Resposta("end_turn", [{"type": "text", "text": texto}])


DEC = dict(unidade_id="cf-a", nivel="alto", acoes=["adiar a abertura"], justificativa="dois tiroteios a < 500 m",
           ids_tiroteios=["t1", "t2"], ids_relatos=["r1"], divergencia_da_regra="", reavaliar_em_min=45)
GATILHO = Gatilho("relato", "cf-a", relato_id="r1")
LER = ("ler_relatos", dict(unidade_id="cf-a", horas_atras=3))
CHECAR = ("checar_regra", dict(unidade_id="cf-a", nivel_proposto="alto"))


def test_fluxo_completo_registra_passos_e_decisao():
    p = cenario()
    c = ClienteFalso([
        usa(LER, ("buscar_tiroteios", dict(unidade_id="cf-a", raio_m=1000, horas_atras=6))),
        usa(CHECAR),
        usa(("registrar_decisao", DEC)),
        fim(),
    ])
    eid = loop.executar(GATILHO, p, c)
    assert p.execucoes[eid]["status"] == "concluida"
    assert [x["ferramenta"] for x in p.passos] == ["ler_relatos", "buscar_tiroteios", "checar_regra", "registrar_decisao"]
    assert [x["ordem"] for x in p.passos] == [1, 2, 3, 4]
    d = p.decisoes[0]
    assert d["status"] == "pendente_aprovacao" and d["modelo"] and d["provedor"] and d["prompt_versao"]
    # os dois resultados da primeira rodada voltam juntos numa única mensagem
    assert len(c.chamadas[1]["messages"][-1]["content"]) == 2


def test_erro_de_ferramenta_volta_como_is_error_e_o_agente_corrige():
    p = cenario()
    c = ClienteFalso([
        usa(("registrar_decisao", DEC)),  # sem checar_regra antes
        usa(LER, CHECAR),
        usa(("registrar_decisao", DEC)),
        fim(),
    ])
    eid = loop.executar(GATILHO, p, c)
    assert c.chamadas[1]["messages"][-1]["content"][0]["is_error"] is True
    assert p.passos[0]["erro"] and p.execucoes[eid]["status"] == "concluida" and len(p.decisoes) == 1


def test_encerrar_sem_decidir_e_cobrado_e_depois_vai_para_revisao_manual():
    p = cenario()
    c = ClienteFalso([fim("acho que está tudo bem")] + [fim("mesmo")] * loop.MAX_COBRANCAS)
    eid = loop.executar(GATILHO, p, c)
    assert len(c.chamadas) == loop.MAX_COBRANCAS + 1
    assert p.execucoes[eid]["status"] == "revisao_manual"
    assert p.decisoes[0]["status"] == "revisao_manual" and p.decisoes[0]["nivel_regra"] == "alto"


def test_pedir_humano_pausa_e_retoma_a_mesma_execucao():
    p = cenario()
    c = ClienteFalso([
        usa(LER, ("pedir_humano", dict(unidade_id="cf-a", motivo="relato sem local claro",
                                       pergunta="Os tiros foram do lado da unidade ou depois da linha do trem?"))),
    ])
    eid = loop.executar(GATILHO, p, c)
    assert p.execucoes[eid]["status"] == "aguardando_humano" and len(p.pendencias) == 1

    c.roteiro = [usa(CHECAR), usa(("registrar_decisao", DEC)), fim()]
    assert loop.retomar("pend-1", "Do lado da unidade, na rua de trás.", p, c) == eid
    retorno = c.chamadas[1]["messages"][-1]["content"]
    assert len(retorno) == 2 and "rua de trás" in retorno[-1]["content"]
    assert p.execucoes[eid]["status"] == "concluida"
    assert [x["ordem"] for x in p.passos] == [1, 2, 3, 4]


def test_teto_de_rodadas_leva_a_revisao_manual():
    p = cenario()
    c = ClienteFalso([usa(LER)] * (loop.FASE_A.max_iteracoes + 1))
    eid = loop.executar(GATILHO, p, c)
    assert p.execucoes[eid]["status"] == "revisao_manual" and len(c.chamadas) == loop.FASE_A.max_iteracoes


def test_falha_do_modelo_leva_a_revisao_manual_com_o_nivel_da_regra():
    p = cenario()

    def quebrado(sistema, mensagens, definicoes):
        raise ErroModelo("erro 502 do OpenRouter")

    eid = loop.executar(GATILHO, p, quebrado)
    assert p.execucoes[eid]["status"] == "revisao_manual"
    assert p.decisoes[0]["status"] == "revisao_manual" and p.decisoes[0]["nivel_regra"] == "alto"
