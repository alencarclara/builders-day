"""Reavaliação que mantém o nível médio não refaz a fase B (nem reescreve os avisos à equipe)."""
import pytest
from fastapi.testclient import TestClient

from app import servicos
from app.contratos import Gatilho, Relato
from app.main import app
from tests.fakes import AGORA
from tests.test_contrato import sqlite_do_cenario
from tests.test_fase_b import COORD, EQUIPE
from tests.test_loop import DEC, ClienteFalso, fim, usa
from tests.test_rotas import FASE_B, fase_a

cliente = TestClient(app)

MEDIO_C = {**DEC, "unidade_id": "cf-c", "nivel": "medio", "acoes": ["suspender visitas"],
           "ids_tiroteios": [], "ids_relatos": ["rc"], "divergencia_da_regra": ""}
BAIXO_C = {**MEDIO_C, "nivel": "baixo", "acoes": [], "divergencia_da_regra": "o relato não se confirmou"}


def fase_a_c(decisao=MEDIO_C):
    return [
        usa(("ler_relatos", dict(unidade_id="cf-c", horas_atras=3)),
            ("buscar_tiroteios", dict(unidade_id="cf-c", raio_m=1000, horas_atras=6))),
        usa(("checar_regra", dict(unidade_id="cf-c", nivel_proposto=decisao["nivel"]))),
        usa(("registrar_decisao", decisao)), fim(),
    ]


FASE_B_C = [
    usa(("agenda_do_dia", {}), ("agendar_reavaliacao", dict(em_minutos=60))),
    usa(("redigir_aviso", dict(publico="equipe", atendimento_id="", unidade_destino_id="", texto=EQUIPE)),
        ("redigir_aviso", dict(publico="coordenacao", atendimento_id="", unidade_destino_id="",
                               texto=COORD.replace("alto", "médio")))),
    usa(("conferir_resultado", {})), fim("Feito."),
]


@pytest.fixture
def modelo():
    from app import limites
    limites.limitador = limites.Limitador(40, 10)
    falso = ClienteFalso([])
    p = sqlite_do_cenario()
    p.inserir_relatos([Relato("rc", "cf-c", "barulho de tiro longe", AGORA, "ACS")])
    servicos.configurar(p, chamar=falso, fundo=lambda tarefa: tarefa())
    yield falso
    servicos.configurar(None)


def execucoes_fase_b():
    return servicos.plataforma()._q(
        "SELECT id, status FROM execucoes WHERE json_extract(gatilho, '$.tipo') = 'fase_b' ORDER BY rowid")


def total_avisos():
    return len(servicos.plataforma().listar_todos_avisos())


def rodada(modelo, roteiro, tipo="reavaliacao"):
    modelo.roteiro = list(roteiro)
    eid = servicos.iniciar_fase_a(Gatilho(tipo, "cf-c", observacao="teste"))
    [d] = servicos.plataforma().decisoes_da_execucao(eid)
    return eid, d


def test_primeiro_medio_roda_a_fase_b(modelo):
    _, d = rodada(modelo, fase_a_c() + FASE_B_C)
    assert d["status"] == "vigente" and d["nivel"] == "medio" and d["nivel_anterior"] is None
    [b] = execucoes_fase_b()
    assert b["status"] == "concluida" and total_avisos() == 2


def test_reavaliacao_que_mantem_medio_depois_de_fase_b_concluida_nao_refaz(modelo):
    rodada(modelo, fase_a_c() + FASE_B_C)
    p = servicos.plataforma()
    eid, d = rodada(modelo, fase_a_c())
    assert d["status"] == "vigente" and d["nivel_anterior"] == "medio"
    assert len(execucoes_fase_b()) == 1 and total_avisos() == 2
    [r] = p._q("SELECT quando, status FROM reavaliacoes WHERE execucao_id = ?", (eid,))
    assert r["status"] == "agendada" and r["quando"] == d["reavaliar_em"].isoformat()
    passo = p.listar_passos(eid)[-1]
    assert passo["ferramenta"] == "fase_b_dispensada" and passo["entrada"]["decisao_id"] == d["id"]

    # a terceira rodada também não refaz: a dispensada herda a fase B concluída da anterior
    eid3, d3 = rodada(modelo, fase_a_c())
    assert len(execucoes_fase_b()) == 1 and total_avisos() == 2
    assert p._q("SELECT 1 FROM reavaliacoes WHERE execucao_id = ?", (eid3,))


def test_reavaliacao_que_mantem_medio_depois_de_revisao_manual_refaz(modelo):
    rodada(modelo, fase_a_c() + FASE_B_C)
    [b] = execucoes_fase_b()
    servicos.plataforma().finalizar_execucao(b["id"], "revisao_manual", "conferência não passou")
    rodada(modelo, fase_a_c() + FASE_B_C)
    assert len(execucoes_fase_b()) == 2 and total_avisos() == 4


def test_mudanca_de_nivel_para_medio_roda_a_fase_b(modelo):
    _, d = rodada(modelo, fase_a_c(BAIXO_C))
    servicos.plataforma().aprovar(d["id"], gerente="Gerente A")  # baixo valendo, sem fase B
    assert execucoes_fase_b() == []
    _, d2 = rodada(modelo, fase_a_c() + FASE_B_C)
    assert d2["nivel_anterior"] == "baixo"
    [b] = execucoes_fase_b()
    assert b["status"] == "concluida"


# ------------------------------------------------------------------ rota mudar
def decisao_cf_a_vigente_em_medio(modelo):
    modelo.roteiro = fase_a()
    r = cliente.post("/relatos", json={"unidade_id": "cf-a", "texto": "ouvimos tiros na rua de trás",
                                       "autor": "ACS 4"})
    did = cliente.get(f"/execucoes/{r.json()['execucao_id']}").json()["decisoes"][0]["id"]
    modelo.roteiro = list(FASE_B)
    assert cliente.post(f"/decisoes/{did}/mudar", json={"gerente": "Gerente A", "nivel": "medio", "motivo": "tiros pararam"}).status_code == 200
    assert len(execucoes_fase_b()) == 1
    return did


def test_mudar_para_o_mesmo_nivel_de_decisao_vigente_da_409(modelo):
    did = decisao_cf_a_vigente_em_medio(modelo)
    r = cliente.post(f"/decisoes/{did}/mudar", json={"gerente": "Gerente A", "nivel": "medio", "motivo": "tiros pararam"})
    assert r.status_code == 409 and "já vale" in r.json()["detail"]
    assert len(execucoes_fase_b()) == 1


def test_mudar_para_outro_nivel_de_decisao_vigente_segue_como_antes(modelo):
    did = decisao_cf_a_vigente_em_medio(modelo)
    modelo.roteiro = []
    r = cliente.post(f"/decisoes/{did}/mudar", json={"gerente": "Gerente A", "nivel": "alto", "motivo": "voltou a ter tiro"})
    assert r.status_code == 200 and r.json()["nivel"] == "alto" and r.json()["execucao_fase_b"]
    assert len(execucoes_fase_b()) == 2
    assert cliente.get(f"/decisoes/{did}").json()["nivel"] == "alto"
