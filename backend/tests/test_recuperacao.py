"""Recuperação no boot: execução que ficou 'rodando' quando o processo morreu vai para revisão manual."""
import pytest

from app import servicos
from app.agente import loop
from app.contratos import Gatilho
from app.db import PlataformaSQLite
from app.ferramentas import Ferramentas
from tests.fakes import AGORA, cenario
from tests.test_loop import DEC, LER, ClienteFalso, fim, usa

CHECAR_MEDIO = ("checar_regra", dict(unidade_id="cf-a", nivel_proposto="medio"))
DEC_MEDIO = {**DEC, "nivel": "medio", "acoes": ["suspender visitas"], "ids_tiroteios": [], "ids_relatos": ["r1"]}


@pytest.fixture
def mundo():
    m = cenario()
    p = PlataformaSQLite(":memory:", agora=lambda: AGORA)
    p.inserir_unidades(m.unidades.values())
    p.inserir_relatos(m.relatos)
    falso = ClienteFalso([])
    servicos.configurar(p, chamar=falso, fundo=lambda t: t())
    yield p, falso
    servicos.configurar(None)


def orfa(p, gatilho=None):
    """Execução criada e nunca terminada: o processo morreu com ela 'rodando'."""
    return p.criar_execucao(gatilho or Gatilho("relato", "cf-a", relato_id="r1"))


def test_fase_a_orfa_sem_decisao_vai_para_revisao_manual_com_o_nivel_da_regra(mundo):
    p, _ = mundo
    eid = orfa(p)
    assert servicos.recuperar_execucoes_orfas() == [eid]
    e = p.obter_execucao(eid)
    assert e["status"] == "revisao_manual" and "reiniciou" in e["resumo"]
    [d] = p.decisoes_da_execucao(eid)
    regra, _ = Ferramentas(p, "x")._regra(p.obter_unidade("cf-a"))
    assert d["unidade_id"] == "cf-a" and d["status"] == "revisao_manual"
    assert d["nivel_agente"] is None and d["nivel"] == d["nivel_regra"] == regra.nivel


def test_fase_a_orfa_que_ja_decidiu_nao_ganha_segunda_decisao(mundo):
    p, _ = mundo
    eid = orfa(p)
    f = Ferramentas(p, eid, unidade_gatilho="cf-a")
    f.executar(*LER)
    f.executar(*CHECAR_MEDIO)
    f.executar("registrar_decisao", DEC_MEDIO)
    p.salvar_conversa(eid, {"fase": "A", "unidade_id": "cf-a", "metricas": {"chamadas_modelo": 2, "custo_usd": 0.1}})
    [antes] = p.decisoes_da_execucao(eid)

    servicos.recuperar_execucoes_orfas()
    e = p.obter_execucao(eid)
    assert e["status"] == "revisao_manual" and "mantida" in e["resumo"]
    assert e["metricas"] == {"chamadas_modelo": 2, "custo_usd": 0.1}
    [depois] = p.decisoes_da_execucao(eid)
    assert depois["id"] == antes["id"] and depois["status"] == antes["status"]


def test_fase_b_orfa_vai_para_revisao_manual_sem_decisao_nova(mundo):
    p, _ = mundo
    eid = orfa(p, Gatilho("fase_b", "cf-a", decisao_id="dec-x"))
    servicos.recuperar_execucoes_orfas()
    assert p.obter_execucao(eid)["status"] == "revisao_manual"
    assert p.decisoes_da_execucao(eid) == []


def test_resposta_do_paciente_orfa_vai_para_revisao_manual_sem_decisao(mundo):
    p, _ = mundo
    eid = orfa(p, Gatilho("resposta_paciente", "cf-a", oferta_id="of-x"))
    servicos.recuperar_execucoes_orfas()
    assert p.obter_execucao(eid)["status"] == "revisao_manual"
    assert p.decisoes_da_execucao(eid) == []


def test_aguardando_humano_concluida_e_ligacao_ficam_intactas(mundo):
    p, falso = mundo
    falso.roteiro = [usa(LER, ("pedir_humano", dict(unidade_id="cf-a", motivo="local", pergunta="Onde foi?")))]
    pausada = servicos.iniciar_fase_a(Gatilho("relato", "cf-a", relato_id="r1"))
    assert p.obter_execucao(pausada)["status"] == "aguardando_humano"
    feita = orfa(p, Gatilho("manual", "cf-b"))
    p.finalizar_execucao(feita, "concluida", "ok")
    # a ligação guarda a conversa e segue 'rodando' entre as falas; não é órfã do executor
    ligacao = orfa(p, Gatilho("ligacao", "cf-a", decisao_id="dec-x"))

    assert servicos.recuperar_execucoes_orfas() == []
    assert p.obter_execucao(pausada)["status"] == "aguardando_humano"
    assert p.obter_execucao(feita)["status"] == "concluida"
    assert p.obter_execucao(ligacao)["status"] == "rodando"
    assert p.decisoes_da_execucao(pausada) == []

    # a pausada continua retomável
    [pend] = p.listar_pendencias()
    falso.roteiro = [usa(CHECAR_MEDIO), usa(("registrar_decisao", DEC_MEDIO)), fim()]
    servicos.retomar(pend["id"], "Na rua de trás.", "Gerente")
    assert p.obter_execucao(pausada)["status"] == "concluida"


def test_recuperar_duas_vezes_nao_faz_nada_na_segunda(mundo):
    p, _ = mundo
    eid = orfa(p)
    assert servicos.recuperar_execucoes_orfas() == [eid]
    assert servicos.recuperar_execucoes_orfas() == []
    assert len(p.decisoes_da_execucao(eid)) == 1


def test_falha_numa_execucao_nao_impede_as_outras(mundo, monkeypatch):
    p, _ = mundo
    ruim, boa = orfa(p), orfa(p, Gatilho("manual", "cf-b"))
    original = loop._revisao_manual

    def quebra_na_ruim(execucao_id, *a, **k):
        if execucao_id == ruim:
            raise RuntimeError("banco travado")
        return original(execucao_id, *a, **k)

    monkeypatch.setattr(loop, "_revisao_manual", quebra_na_ruim)
    assert servicos.recuperar_execucoes_orfas() == [boa]
    assert p.obter_execucao(boa)["status"] == "revisao_manual"
    assert p.obter_execucao(ruim)["status"] == "rodando"
