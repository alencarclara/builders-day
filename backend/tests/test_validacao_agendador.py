"""Validação, agendador da reavaliação, exportação CSV e o Fogo Cruzado no /saude."""
import csv
import io
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import servicos
from app.agente.modelo import ErroModelo
from app.main import app
from app.regra import placar
from tests.fakes import AGORA
from tests.test_contrato import sqlite_do_cenario
from tests.test_rotas import FASE_B, MEDIO, fase_a
from tests.test_loop import ClienteFalso

cliente = TestClient(app)  # sem `with`: não liga o agendador em thread


def quebrado(*a):
    raise ErroModelo("modelo indisponível no teste")


@pytest.fixture
def p():
    from app import limites
    limites.limitador = limites.Limitador(40, 10)
    s = sqlite_do_cenario()
    servicos.configurar(s, chamar=quebrado, fundo=lambda t: t())
    yield s
    servicos.configurar(None)


def test_agendador_dispara_uma_vez_por_unidade(p):
    p.agendar_reavaliacao("cf-a", AGORA - timedelta(minutes=5), "e0")
    p.agendar_reavaliacao("cf-a", AGORA - timedelta(minutes=1), "e1")
    p.agendar_reavaliacao("cf-b", AGORA + timedelta(minutes=30), "e1")  # ainda não venceu
    [eid] = servicos.rodar_reavaliacoes_vencidas()
    e = p.obter_execucao(eid)
    assert e["gatilho"]["tipo"] == "reavaliacao" and e["unidade_id"] == "cf-a"
    assert servicos.rodar_reavaliacoes_vencidas() == []  # já disparadas


def test_agendador_respeita_o_limite_de_custo(p):
    from app import limites
    limites.limitador = limites.Limitador(1, 10)
    for u in ("cf-a", "cf-b"):
        p.agendar_reavaliacao(u, AGORA - timedelta(minutes=1), "e0")
    assert len(servicos.rodar_reavaliacoes_vencidas()) == 1
    assert len(p.reavaliacoes_vencidas()) == 1  # a outra espera a próxima volta


def test_exportacao_csv(p):
    servicos.configurar(p, chamar=ClienteFalso(fase_a(MEDIO, "medio") + list(FASE_B)), fundo=lambda t: t())
    eid = cliente.post("/relatos", json={"unidade_id": "cf-a", "texto": "tiros"}).json()["execucao_id"]
    did = cliente.get(f"/execucoes/{eid}").json()["decisoes"][0]["id"]
    cliente.post(f"/decisoes/{did}/aprovar", json={"gerente": "Gerente A", "motivo": "ok"})
    r = cliente.get("/decisoes.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    [linha] = list(csv.DictReader(io.StringIO(r.text)))
    assert linha["decisao_id"] == did and linha["gerente"] == "Gerente A" and linha["nivel"] == "medio"
    assert linha["ids_tiroteios"] == "t1;t2" and linha["criada_em"].endswith("-03:00")


@pytest.mark.skipif(not (placar.dados_dir() / "gabarito_2025-01-24.csv").exists(), reason="sem data/")
def test_placar_da_validacao(p):
    r = cliente.get("/replay/placar").json()
    assert r["rotulo"].startswith("REPLAY · 24/01/2025")
    assert r["regra"]["citadas_total"] == 6 and r["regra"]["origem"] == "historico"
    assert r["agente"] is not None  # o resultado gravado pelo time em data/


@pytest.mark.skipif(not (placar.dados_dir() / "gabarito_2025-01-24.csv").exists(), reason="sem data/")
def test_backtest_roda_e_grava(p):
    r = cliente.post("/replay/backtest")
    assert r.status_code == 202
    agente = cliente.get("/replay/placar").json()["agente"]
    assert agente["quem"] == "agente" and agente["execucoes"] > 0
    assert agente["sem_resposta"] == agente["citadas_total"] + agente["controle_total"]  # modelo quebrado


def test_saude_mostra_a_ultima_consulta_ao_fogo_cruzado(p):
    assert cliente.get("/saude").json()["fogo_cruzado"] is None
    p.ultima_consulta_fc = {"origem": "cache", "quando": AGORA.isoformat(), "erro": "ReadTimeout"}
    fc = cliente.get("/saude").json()["fogo_cruzado"]
    assert fc == {"origem": "cache", "quando": "2025-01-24T06:40:00-03:00", "erro": "ReadTimeout"}
