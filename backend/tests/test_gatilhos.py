"""Agendador: prazo da pergunta ao gerente e gatilho de tiroteio novo."""
from datetime import timedelta

import pytest

from app import servicos
from app.agente.modelo import ErroModelo
from app.contratos import Gatilho, Tiroteio, Unidade
from app.db import PlataformaSQLite
from tests.fakes import AGORA, cenario, norte
from tests.test_loop import CHECAR, DEC, LER, ClienteFalso, fim, usa


def quebrado(*a):
    raise ErroModelo("modelo indisponível no teste")


@pytest.fixture
def mundo(monkeypatch):
    """Banco em memória com relógio que o teste adianta, modelo falso e execução na hora."""
    from app import limites
    limites.limitador = limites.Limitador(40, 10)
    monkeypatch.delenv("PRAZO_PENDENCIA_MIN", raising=False)
    monkeypatch.delenv("GATILHO_TIROTEIO", raising=False)
    relogio = {"agora": AGORA}
    m = cenario()
    p = PlataformaSQLite(":memory:", agora=lambda: relogio["agora"])
    p.inserir_unidades(m.unidades.values())
    p.inserir_relatos(m.relatos)
    falso = ClienteFalso([])
    servicos.configurar(p, chamar=falso, fundo=lambda t: t())
    yield p, falso, relogio
    servicos.configurar(None)


PERGUNTA = usa(LER, ("pedir_humano", dict(unidade_id="cf-a", motivo="relato sem local claro", pergunta="Onde foi?")))


def test_pergunta_sem_resposta_no_prazo_vai_para_revisao_manual(mundo):
    p, falso, relogio = mundo
    falso.roteiro = [PERGUNTA]
    eid = servicos.iniciar_fase_a(Gatilho("relato", "cf-a", relato_id="r1"))
    assert p.obter_execucao(eid)["status"] == "aguardando_humano"

    relogio["agora"] = AGORA + timedelta(minutes=10)
    assert servicos.expirar_pendencias_vencidas() == []  # ainda dentro dos 15 minutos
    relogio["agora"] = AGORA + timedelta(minutes=16)
    [pid] = servicos.expirar_pendencias_vencidas()
    e = p.obter_execucao(eid)
    assert e["status"] == "revisao_manual" and "prazo" in e["resumo"]
    assert p.listar_pendencias(abertas=True) == []  # saiu da lista do gerente
    assert p.obter_pendencia(pid)["gerente"] == "sistema"
    assert servicos.expirar_pendencias_vencidas() == []  # uma vez só


def test_pergunta_respondida_no_prazo_nao_expira(mundo):
    p, falso, relogio = mundo
    falso.roteiro = [PERGUNTA]
    eid = servicos.iniciar_fase_a(Gatilho("relato", "cf-a", relato_id="r1"))
    [pend] = p.listar_pendencias()
    falso.roteiro = [usa(("checar_regra", dict(unidade_id="cf-a", nivel_proposto="medio"))),
                     usa(("registrar_decisao", {**DEC, "nivel": "medio", "acoes": ["suspender visitas"],
                                                "ids_tiroteios": [], "ids_relatos": ["r1"]})), fim()]
    servicos.retomar(pend["id"], "Foi na rua de trás.", "Gerente")
    relogio["agora"] = AGORA + timedelta(minutes=30)
    assert servicos.expirar_pendencias_vencidas() == []
    assert p.obter_execucao(eid)["status"] == "concluida"


def test_prazo_zero_desliga(mundo, monkeypatch):
    p, falso, relogio = mundo
    monkeypatch.setenv("PRAZO_PENDENCIA_MIN", "0")
    falso.roteiro = [PERGUNTA]
    servicos.iniciar_fase_a(Gatilho("relato", "cf-a", relato_id="r1"))
    relogio["agora"] = AGORA + timedelta(hours=5)
    assert servicos.expirar_pendencias_vencidas() == []


def tiro(id, metros, minutos_atras=5, policial=True):
    return Tiroteio(id, AGORA - timedelta(minutes=minutos_atras), norte(-22.85, metros), -43.25, policial)


def test_tiroteio_novo_perto_acorda_o_agente_para_a_unidade_mais_proxima(mundo):
    p, falso, _ = mundo
    servicos.configurar(p, chamar=quebrado, fundo=lambda t: t())
    p.inserir_tiroteios([tiro("antigo", 6000)], "ao_vivo")
    assert servicos.rodar_tiroteios_novos() == []  # primeira volta: só toma nota do que já existia

    p.inserir_tiroteios([tiro("novo", 300)], "ao_vivo")  # a 300 m da cf-a, a 500 m da cf-b
    [eid] = servicos.rodar_tiroteios_novos()
    e = p.obter_execucao(eid)
    assert e["gatilho"]["tipo"] == "tiroteio" and e["gatilho"]["tiroteio_id"] == "novo" and e["unidade_id"] == "cf-a"
    assert "300 m" in e["gatilho"]["observacao"]
    assert servicos.rodar_tiroteios_novos() == []  # o mesmo tiroteio não dispara de novo


def test_tiroteio_longe_de_qualquer_unidade_ou_perto_de_unidade_fora_do_escopo_nao_dispara(mundo):
    p, _, _ = mundo
    servicos.configurar(p, chamar=quebrado, fundo=lambda t: t())
    p.inserir_unidades([Unidade("upa", "SMS UPA 24H EXEMPLO AP 31", norte(-22.85, 9000), -43.25, ["emergencia"])])
    assert servicos.rodar_tiroteios_novos() == []
    p.inserir_tiroteios([tiro("longe", 2500), tiro("na-upa", 9050)], "ao_vivo")
    assert servicos.rodar_tiroteios_novos() == []


def test_unidade_ja_com_decisao_no_nivel_ou_proposta_pendente_nao_dispara_de_novo(mundo):
    p, falso, _ = mundo
    p.inserir_tiroteios([tiro("t1", 400, 90, False), tiro("t2", 450, 25)], "ao_vivo")
    assert servicos.rodar_tiroteios_novos() == []
    # o agente já propôs alto para a cf-a (pendente de aprovação)
    falso.roteiro = [usa(LER, ("buscar_tiroteios", dict(unidade_id="cf-a", raio_m=1000, horas_atras=6)), CHECAR),
                     usa(("registrar_decisao", DEC)), fim(), fim()]
    servicos.iniciar_fase_a(Gatilho("relato", "cf-a", relato_id="r1"))
    p.inserir_tiroteios([tiro("t3", 350, 2)], "ao_vivo")
    assert servicos.rodar_tiroteios_novos() == []


def test_gatilho_de_tiroteio_respeita_o_limite_de_custo_e_tenta_de_novo(mundo):
    from app import limites
    p, _, _ = mundo
    servicos.configurar(p, chamar=quebrado, fundo=lambda t: t())
    assert servicos.rodar_tiroteios_novos() == []
    limites.limitador = limites.Limitador(0, 10)
    p.inserir_tiroteios([tiro("novo", 300)], "ao_vivo")
    assert servicos.rodar_tiroteios_novos() == []
    limites.limitador = limites.Limitador(40, 10)
    assert len(servicos.rodar_tiroteios_novos()) == 1  # ficou para a volta seguinte


def test_gatilho_desligado_por_variavel(mundo, monkeypatch):
    p, _, _ = mundo
    servicos.configurar(p, chamar=quebrado, fundo=lambda t: t())
    servicos.rodar_tiroteios_novos()
    monkeypatch.setenv("GATILHO_TIROTEIO", "0")
    p.inserir_tiroteios([tiro("novo", 300)], "ao_vivo")
    assert servicos.rodar_tiroteios_novos() == []
