"""Link de remarcação no aviso ao paciente, agenda da clínica e pedido de avaliação do gerente."""
import pytest
from fastapi.testclient import TestClient

from app import servicos
from app.agente.modelo import ErroModelo
from app.main import app
from tests.fakes import decisao_vigente
from tests.test_contrato import sqlite_do_cenario

cliente = TestClient(app)


def quebrado(*a):
    raise ErroModelo("sem modelo no teste")


@pytest.fixture
def p():
    from app import limites
    limites.limitador = limites.Limitador(40, 10)
    s = sqlite_do_cenario()
    servicos.configurar(s, chamar=quebrado, fundo=lambda t: t())
    yield s
    servicos.configurar(None)


def aviso_paciente(p, destino="cf-c", atendimento="a1"):
    did = decisao_vigente(p, "cf-a", "alto")  # CF A fechada hoje
    aid = p.salvar_aviso({"execucao_id": "exec-b", "decisao_id": did, "unidade_id": "cf-a", "publico": "paciente",
                          "atendimento_id": atendimento, "unidade_destino_id": destino,
                          "texto": "Olá. Seu pré-natal pode ser feito na Clínica C, que está atendendo."})
    [a] = [x for x in p.listar_avisos("exec-b") if x["id"] == aid]
    return a["link_remarcar"].split("t=")[1], a


def test_aviso_ao_paciente_ganha_link_e_os_outros_nao(p, monkeypatch):
    monkeypatch.setenv("URL_PUBLICA", "https://copiloto.exemplo")
    token, a = aviso_paciente(p)
    assert a["link_remarcar"] == f"https://copiloto.exemplo/remarcar.html?t={token}" and len(token) >= 20
    p.salvar_aviso({"execucao_id": "exec-b", "decisao_id": "d", "unidade_id": "cf-a", "publico": "equipe",
                    "atendimento_id": None, "unidade_destino_id": None, "texto": "Bom dia."})
    assert sum("link_remarcar" in x for x in p.listar_avisos("exec-b")) == 1


def test_paciente_ve_a_sugerida_com_vaga_hoje_e_a_origem_so_depois(p):
    token, _ = aviso_paciente(p)
    r = cliente.get(f"/remarcacoes/{token}").json()
    assert r["paciente"] == "Paciente 1" and r["servico"] == "pre-natal" and r["origem"] == "sintetico"
    sugerida, origem = r["opcoes"]
    assert sugerida["unidade_id"] == "cf-c" and sugerida["sugerida"]
    assert sugerida["vagas"][0]["data"] == "2025-01-24"           # hoje (sexta), a partir de 07:40
    assert sugerida["vagas"][0]["horarios"][0] == "08:00"
    assert origem["fechada_hoje"] and origem["vagas"][0]["data"] == "2025-01-25"  # CF A só a partir de amanhã


def test_paciente_escolhe_e_a_agenda_mostra(p):
    token, _ = aviso_paciente(p)
    r = cliente.post(f"/remarcacoes/{token}", json={"unidade_id": "cf-c", "data": "2025-01-24", "hora": "09:00"})
    assert r.status_code == 200 and r.json()["status"] == "confirmado"
    agenda = cliente.get("/unidades/cf-a/agenda").json()
    a1 = next(x for x in agenda["atendimentos"] if x["id"] == "a1")
    assert a1["status"] == "encaminhado" and a1["escolha_do_paciente"]["hora"] == "09:00"
    # a vaga some para o próximo paciente
    token2, _ = aviso_paciente(p, atendimento="a2")
    vagas = cliente.get(f"/remarcacoes/{token2}").json()["opcoes"][0]["vagas"][0]["horarios"]
    assert "09:00" not in vagas


def test_remarcar_na_origem_e_status_remarcado(p):
    token, _ = aviso_paciente(p)
    r = cliente.post(f"/remarcacoes/{token}", json={"unidade_id": "cf-a", "data": "2025-01-25", "hora": "10:30"})
    assert r.status_code == 200
    assert next(a for a in p.ler_agenda("cf-a") if a.id == "a1").status == "remarcado"


def test_recusa_vaga_invalida_unidade_fora_e_token_falso(p):
    token, _ = aviso_paciente(p)
    hoje_na_origem = {"unidade_id": "cf-a", "data": "2025-01-24", "hora": "10:00"}  # CF A fechada hoje
    assert cliente.post(f"/remarcacoes/{token}", json=hoje_na_origem).status_code == 409
    fora = {"unidade_id": "cf-b", "data": "2025-01-25", "hora": "10:00"}
    assert cliente.post(f"/remarcacoes/{token}", json=fora).status_code == 422
    assert cliente.get("/remarcacoes/nao-existe").status_code == 404


def test_pedido_do_gerente_dispara_o_agente(p):
    r = cliente.post("/avaliacao/rodar", json={"unidade_id": "cf-a", "gerente": "Gerente A"})
    assert r.status_code == 202
    e = p.obter_execucao(r.json()["execucao_id"])
    assert e["gatilho"]["tipo"] == "manual" and "Gerente A" in e["gatilho"]["observacao"]
    assert cliente.post("/avaliacao/rodar", json={"unidade_id": "x"}).status_code == 404


def test_pagina_de_remarcacao_e_servida():
    r = cliente.get("/remarcar.html")
    assert r.status_code == 200 and "Remarcar atendimento" in r.text


def test_link_funciona_uma_vez(p):
    token, _ = aviso_paciente(p)
    ok = {"unidade_id": "cf-c", "data": "2025-01-24", "hora": "09:00"}
    assert cliente.post(f"/remarcacoes/{token}", json=ok).status_code == 200
    r = cliente.get(f"/remarcacoes/{token}").json()
    assert r["opcoes"] == [] and r["escolha_atual"]["unidade_nome"].startswith("Clínica da Família C")
    assert cliente.post(f"/remarcacoes/{token}", json={**ok, "hora": "10:00"}).status_code == 409


def test_link_vence_em_48_horas(p):
    from datetime import timedelta
    from tests.fakes import AGORA
    token, _ = aviso_paciente(p)
    p._agora = lambda: AGORA + timedelta(hours=49)
    assert cliente.get(f"/remarcacoes/{token}").status_code == 410
