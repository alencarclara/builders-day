"""Backtest do agente em 24/01/2025, sobre os dados de data/ (origem: historico)."""
import copy
from datetime import timedelta

from app.agente import backtest
from app.agente.modelo import Resposta
from app.contratos import Tiroteio, Unidade
from app.regra import guarda, placar as placar_regra
from tests.fakes import norte
from tests.test_loop import ClienteFalso, fim, usa


def _mini():
    """Uma citada com tiroteio a 350 m e um controle a 5 km, às 07:00 de 24/01/2025."""
    lat, lon = -22.85, -43.25
    ref = backtest.hora_de_referencia()
    us = [Unidade("g1", "CF G1", lat, lon, ["consulta"]), Unidade("c1", "CF C1", norte(lat, 5000), lon, ["consulta"])]
    ts = [Tiroteio("t1", ref - timedelta(minutes=40), norte(lat, 350), lon, True)]
    gab = [{"unidade_id": "g1", "nome": "CF G1", "acao_observada": "adiou a abertura", "nivel_esperado": "alto",
            "fonte": "teste"}]
    regra = placar_regra.placar(us, ts, gab, tipos={"g1": placar_regra.TIPO_CLINICA, "c1": placar_regra.TIPO_CLINICA},
                                raio_controle_m=6000)
    return us, ts, regra


def test_hora_de_referencia_e_sete_da_manha_em_brasilia():
    assert backtest.hora_de_referencia().astimezone(guarda.FUSO).strftime("%Y-%m-%d %H:%M") == "2025-01-24 07:00"


def test_alvos_sao_as_citadas_mais_os_controles_com_tiroteio_mais_perto():
    regra = placar_regra.placar_do_dia()
    alvos = backtest._alvos(regra, 8)
    assert sum(1 for x in alvos if not x["controle"]) == 6 and sum(1 for x in alvos if x["controle"]) == 8
    perto = [x["tiroteio_mais_perto_m"] for x in alvos if x["controle"]]
    assert perto == sorted(perto)
    assert len(backtest._alvos(regra, None)) == len(regra["unidades"])


def test_rodar_agente_no_banco_em_memoria_monta_o_placar_e_rotula_historico():
    us, ts, regra = _mini()
    base = dict(acoes=["adiar a abertura"], justificativa="tiroteio a 350 m", ids_relatos=[],
                divergencia_da_regra="", reavaliar_em_min=60)
    c = ClienteFalso([
        usa(("buscar_tiroteios", dict(unidade_id="g1", raio_m=1000, horas_atras=6)),
            ("checar_regra", dict(unidade_id="g1", nivel_proposto="alto"))),
        usa(("registrar_decisao", dict(unidade_id="g1", nivel="alto", ids_tiroteios=["t1"], **base))),
        fim(),
        usa(("checar_regra", dict(unidade_id="c1", nivel_proposto="baixo"))),
        usa(("registrar_decisao", dict(unidade_id="c1", nivel="baixo", ids_tiroteios=[],
                                       **{**base, "acoes": [], "justificativa": "nada em 3 km"}))),
        fim(),
    ])
    p = backtest.rodar_agente(chamar=c, regra=regra, unidades=us, tiroteios=ts)
    assert p["quem"] == "agente" and p["origem"] == "historico" and p["execucoes"] == 2
    assert (p["citadas_acerto_exato"], p["controle_em_baixo"], p["erros_para_baixo"], p["sem_resposta"]) == (1, 1, 0, 0)
    assert p["regra_nas_mesmas_unidades"]["citadas_acerto_exato"] == 1
    assert "executado_em" in p and "limite" in p
    assert "Avaliação diária" in c.chamadas[0]["messages"][0]["content"]
    assert "07:00" in c.chamadas[0]["messages"][0]["content"]  # o relógio do backtest está na abertura


def test_pergunta_ao_gerente_conta_como_sem_resposta():
    us, ts, regra = _mini()
    c = ClienteFalso([
        usa(("pedir_humano", dict(unidade_id="g1", motivo="dado insuficiente", pergunta="Há operação na área?"))),
        usa(("checar_regra", dict(unidade_id="c1", nivel_proposto="baixo"))),
        usa(("registrar_decisao", dict(unidade_id="c1", nivel="baixo", acoes=[], justificativa="nada perto",
                                       ids_tiroteios=[], ids_relatos=[], divergencia_da_regra="",
                                       reavaliar_em_min=120))),
        fim(),
    ])
    p = backtest.rodar_agente(chamar=c, regra=regra, unidades=us, tiroteios=ts)
    g1 = next(x for x in p["unidades"] if x["unidade_id"] == "g1")
    assert g1["nivel_agente"] is None and "Perguntou ao gerente" in g1["justificativa"]
    assert p["sem_resposta"] == 1 and p["execucoes"] == 2 and p["controle_em_baixo"] == 1


def test_comentar_erros_leva_as_distancias_e_nao_aplica_nada():
    antes = copy.deepcopy(guarda.carregar_config())
    chamadas = []

    def falso(sistema, mensagens, definicoes):
        chamadas.append((sistema, mensagens, definicoes))
        return Resposta("end_turn", [{"type": "text", "text": "Sugestão: raio do alto em 900 m."}])

    r = backtest.comentar_erros(chamar=falso)
    conteudo = chamadas[0][1][0]["content"]
    assert r["aplicado"] is False and r["origem"] == "historico" and "900 m" in r["comentario"]
    assert r["erros_analisados"] >= 1 and "tiroteios_mais_proximos" in conteudo and "limites_atuais" in conteudo
    assert chamadas[0][2] == []  # sem ferramentas: é só análise
    assert guarda.carregar_config() == antes
