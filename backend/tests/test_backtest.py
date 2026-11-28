"""Backtest de 24/01/2025 sobre os dados reais de data/validacao/ (origem: historico)."""
import copy
from datetime import timedelta

import pytest

from app.agente import backtest
from app.agente.modelo import Resposta
from app.contratos import Tiroteio, Unidade
from app.regra import guarda
from tests.fakes import PlataformaMemoria, norte
from tests.test_loop import ClienteFalso, fim, usa

pytestmark = pytest.mark.skipif(not (backtest.PASTA / "unidades.csv").exists(),
                                reason="rode scripts/preparar_validacao.py para gerar data/validacao/")


def test_dados_carregam_com_as_seis_do_gabarito_e_os_controles():
    d = backtest.carregar()
    assert sum(1 for g in d.grupo.values() if g == "gabarito") == 6 == len(d.gabarito)
    assert sum(1 for g in d.grupo.values() if g == "controle") >= 10
    assert d.hora_ref.astimezone(guarda.FUSO).strftime("%Y-%m-%d %H:%M") == "2025-01-24 07:00"
    assert all(t.lat and t.lon for t in d.tiroteios)


def test_leitura_do_horario_muda_tres_horas():
    a, b = backtest.carregar(z_e_brasilia=True), backtest.carregar(z_e_brasilia=False)
    assert a.tiroteios[0].quando - b.tiroteios[0].quando == timedelta(hours=3)


def test_placar_da_regra_v0_fotografia():
    """Fotografia do resultado da regra v0. Se regra.yaml mudar, este teste mostra o efeito: atualize os
    números aqui no mesmo commit e diga o antes e o depois na mensagem."""
    p = backtest.placar_da_regra(backtest.carregar())
    assert p["origem"] == "historico" and p["leitura_do_horario"] == "horário de Brasília"
    assert (p["controle_acertos"], p["controle_total"]) == (12, 12)   # nenhuma vizinha sobe de nível
    assert (p["gabarito_acertos"], p["gabarito_total"]) == (1, 6)     # a v0 subestima: raios curtos demais
    assert p["erros_para_baixo"] == 5
    assert "executado_em" in p and "limite" in p


def test_o_sinal_geografico_separa_gabarito_de_controle():
    """O mecanismo: antes das 7h, toda unidade do gabarito tem tiroteio com ação policial a menos de
    1,4 km, e nenhuma de controle tem tiroteio a menos de 1,9 km."""
    d = backtest.carregar()
    antes = [t for t in d.tiroteios if d.hora_ref - timedelta(hours=6) <= t.quando <= d.hora_ref]

    def mais_perto(u):
        return min((guarda.distancia_m(u.lat, u.lon, t.lat, t.lon) for t in antes), default=1e9)

    gab = [mais_perto(u) for u in d.unidades if d.grupo[u.id] == "gabarito"]
    ctl = [mais_perto(u) for u in d.unidades if d.grupo[u.id] == "controle"]
    assert max(gab) < 1400 < 1900 < min(ctl)


def test_raios_maiores_reduzem_o_erro_para_baixo_sem_subir_os_controles():
    d = backtest.carregar()
    c = copy.deepcopy(guarda.carregar_config())
    c["alto"]["raio_m"], c["medio"]["raio_m"] = 1000, 1500
    p = backtest.placar_da_regra(d, c)
    assert p["gabarito_acertos"] == 4 and p["controle_acertos"] == 12 and p["erros_para_baixo"] == 1


def _dados_pequenos():
    lat, lon = -22.85, -43.25
    ref = backtest.carregar().hora_ref
    us = [Unidade("g1", "Clínica da Família G1", lat, lon), Unidade("c1", "Clínica da Família C1", norte(lat, 5000), lon)]
    ts = [Tiroteio("t1", ref - timedelta(minutes=40), norte(lat, 350), lon, True)]
    return backtest.Dados(us, {"g1": "gabarito", "c1": "controle"}, ts,
                          {"g1": {"nivel": "alto", "fato": "adiou a abertura", "fonte": "teste"}}, ref, True)


def test_rodar_agente_monta_o_placar_e_rotula_historico():
    d = _dados_pequenos()
    p = PlataformaMemoria(agora=d.hora_ref)
    p.unidades = {u.id: u for u in d.unidades}
    p.tiroteios = list(d.tiroteios)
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
    placar = backtest.rodar_agente(d, p, c)
    assert placar["quem"] == "agente" and placar["execucoes"] == 2
    assert (placar["gabarito_acertos"], placar["controle_acertos"], placar["erros_para_baixo"]) == (1, 1, 0)
    assert all(s["origem"] in ("historico", None) for s in p.passos)
    assert "Avaliação diária" in c.chamadas[0]["messages"][0]["content"]


def test_comentar_erros_nao_aplica_nada():
    placar = backtest.placar_da_regra(backtest.carregar())
    antes = copy.deepcopy(guarda.carregar_config())
    chamadas = []

    def falso(sistema, mensagens, definicoes):
        chamadas.append((sistema, mensagens, definicoes))
        return Resposta("end_turn", [{"type": "text", "text": "Sugestão: raio do alto em 1000 m."}])

    r = backtest.comentar_erros(placar, backtest.carregar(), chamar=falso)
    assert "tiroteios_mais_proximos" in chamadas[0][1][0]["content"]
    assert r["aplicado"] is False and r["erros_analisados"] == 5 and "1000 m" in r["comentario"]
    assert chamadas[0][2] == [] and "limites_atuais" in chamadas[0][1][0]["content"]
    assert guarda.carregar_config() == antes
