"""Regra de encaminhamento: tiroteio no caminho e condição do paciente (regra/encaminhamento.py)."""
from __future__ import annotations

from datetime import timedelta

from app.contratos import Tiroteio
from app.regra import encaminhamento as enc
from tests.fakes import AGORA, norte

LAT, LON = -22.85, -43.25
DESTINO = (norte(LAT, 6000), LON)


def opcao(duracao=20, caminhada=200, linha="628"):
    # embarque, uma parada intermediária a 3 km e desembarque perto do destino
    return {"linha": linha, "duracao_min": duracao, "caminhada_m": caminhada,
            "pontos": [[LAT, LON], [norte(LAT, 3000), LON], [norte(LAT, 5800), LON]]}


def tiro(metros_da_parada=300, horas=1.0):
    return Tiroteio("t", AGORA - timedelta(hours=horas), norte(LAT, 3000 + metros_da_parada), LON)


def escolher(rota, tiros=(), servico="vacina", prioridade="normal", origem=None):
    return enc.escolher(rota, list(tiros), AGORA, enc.limite_para(servico, prioridade), origem, DESTINO)


def test_tiroteio_perto_de_parada_intermediaria_descarta():
    e = escolher(opcao(), [tiro(300, 1)])
    assert not e.permitida and e.opcao is None
    assert "Linha 628 descartada: passa a 300 m de tiroteio registrado às" in e.motivo


def test_tiroteio_antigo_ou_longe_nao_descarta():
    assert escolher(opcao(), [tiro(300, 4)]).permitida
    assert escolher(opcao(), [tiro(700, 1)]).permitida


def test_tiroteio_perto_da_saida_do_paciente_descarta():
    casa = (norte(LAT, -1500), LON)
    t = Tiroteio("t", AGORA - timedelta(hours=1), norte(casa[0], -200), LON)
    assert not escolher(opcao(), [t], origem=casa).permitida
    assert escolher(opcao(), [t], origem=None).permitida


def test_descartada_passa_para_a_proxima_linha():
    ruim = opcao(linha="628")
    boa = {**opcao(linha="300"), "pontos": [[LAT, LON], [norte(LAT, 5800), LON]]}
    e = escolher({**ruim, "opcoes": [ruim, boa]}, [tiro(300, 1)])
    assert e.permitida and e.opcao["linha"] == "300" and len(e.descartadas) == 1


def test_gestante_limite_de_30_min_e_500_m():
    e = escolher(opcao(31), servico="pre-natal")
    assert not e.permitida and "31 min acima do limite de 30 min para gestante" in e.motivo
    assert escolher(opcao(29), servico="pre-natal").permitida
    e = escolher(opcao(20, 600), servico="pre-natal")
    assert not e.permitida and "600 m a pé" in e.motivo


def test_prioridade_alta_40_min_e_pre_natal_vence():
    assert not escolher(opcao(45), prioridade="alta").permitida
    assert escolher(opcao(39), prioridade="alta").permitida
    assert not escolher(opcao(35), servico="pre-natal", prioridade="alta").permitida


def test_demais_60_min_sem_limite_de_caminhada():
    assert escolher(opcao(59, 1500)).permitida
    e = escolher(opcao(61))
    assert not e.permitida and "limite de 60 min" in e.motivo


def test_sem_rota_gestante_nao_vai_e_demais_seguem_em_linha_reta():
    e = escolher(None, servico="pre-natal")
    assert not e.permitida and "sem linha de ônibus direta" in e.motivo
    assert not escolher(None, prioridade="alta").permitida
    e = escolher(None)
    assert e.permitida and e.opcao is None


def test_numeros_vem_do_regra_yaml():
    from app.regra.guarda import carregar_config
    c = carregar_config()["encaminhamento"]
    assert c["gestante"]["max_min"] == 30 and c["raio_tiroteio_m"] == 500
    assert enc.limite_para("x", "normal", {"encaminhamento": {"demais": {"max_min": 90}}}).max_min == 90
