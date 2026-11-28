"""Rotas do protótipo com banco em memória, modelo falso e agente rodando na hora (sem thread)."""
import pytest
from fastapi.testclient import TestClient

from app import servicos
from app.main import app
from tests.test_contrato import sqlite_do_cenario
from tests.test_fase_b import COORD, EQUIPE
from tests.test_loop import CHECAR, DEC, LER, ClienteFalso, fim, usa

cliente = TestClient(app)

BUSCAR = ("buscar_tiroteios", dict(unidade_id="cf-a", raio_m=1000, horas_atras=6))


def fase_a(decisao=DEC, nivel="alto"):
    return [usa(LER, BUSCAR), usa(("checar_regra", dict(unidade_id="cf-a", nivel_proposto=nivel))),
            usa(("registrar_decisao", decisao)), fim()]


FASE_B = [
    usa(("agenda_do_dia", {}), ("agendar_reavaliacao", dict(em_minutos=60))),
    usa(("remarcar_visitas", dict(atendimento_ids=["a4", "a5"], motivo="por segurança")),
        ("redigir_aviso", dict(publico="equipe", atendimento_id="", unidade_destino_id="", texto=EQUIPE)),
        ("redigir_aviso", dict(publico="coordenacao", atendimento_id="", unidade_destino_id="", texto=COORD))),
    usa(("conferir_resultado", {})),
    fim("Feito."),
]


@pytest.fixture
def modelo():
    falso = ClienteFalso([])
    servicos.configurar(sqlite_do_cenario(), chamar=falso, fundo=lambda tarefa: tarefa())
    yield falso
    servicos.configurar(None)


def relato(texto="ouvimos tiros na rua de trás"):
    return cliente.post("/relatos", json={"unidade_id": "cf-a", "texto": texto, "autor": "ACS 4"})


def test_relato_dispara_o_agente_e_alto_espera_o_gerente(modelo):
    modelo.roteiro = fase_a()
    r = relato()
    assert r.status_code == 202
    eid = r.json()["execucao_id"]
    e = cliente.get(f"/execucoes/{eid}").json()
    assert e["status"] == "concluida"
    assert [p["ferramenta"] for p in e["passos"]] == ["ler_relatos", "buscar_tiroteios", "checar_regra",
                                                     "registrar_decisao"]
    [d] = e["decisoes"]
    assert d["status"] == "pendente_aprovacao" and d["nivel"] == "alto"
    assert d["criada_em"].endswith("-03:00")  # sai no horário de Brasília

    painel = cliente.get("/painel").json()
    [u] = painel["unidades"]
    assert u["unidade_id"] == "cf-a" and u["nivel"] is None
    assert u["aguardando_gerente"]["decisao_id"] == d["id"]


MEDIO = {**DEC, "nivel": "medio", "acoes": ["suspender visitas"],
         "divergencia_da_regra": "um dos tiroteios foi há 90 min e a equipe não confirmou tiros agora"}


def test_aprovar_dispara_a_fase_b(modelo):
    # médio abaixo da regra (que diz alto) espera o gerente: freio D3+ do agente
    modelo.roteiro = fase_a(MEDIO, "medio")
    d = cliente.get(f"/execucoes/{relato().json()['execucao_id']}").json()["decisoes"][0]
    assert d["status"] == "pendente_aprovacao"
    did = d["id"]
    modelo.roteiro = list(FASE_B)
    r = cliente.post(f"/decisoes/{did}/aprovar", json={"gerente": "Gerente A"})
    assert r.status_code == 200 and r.json()["nivel"] == "medio"
    b = cliente.get(f"/execucoes/{r.json()['execucao_fase_b']}").json()
    assert b["status"] == "concluida" and len(b["avisos"]) == 2

    d = cliente.get(f"/decisoes/{did}").json()
    assert d["status"] == "vigente" and len(d["avisos"]) == 2
    assert d["historico"][0]["gerente"] == "Gerente A"
    assert cliente.get("/painel").json()["unidades"][0]["nivel"] == "medio"
    # aprovar de novo não vale
    assert cliente.post(f"/decisoes/{did}/aprovar", json={"gerente": "Gerente A"}).status_code == 409


def test_gerente_muda_o_nivel_e_o_registro_guarda_os_dois(modelo):
    modelo.roteiro = fase_a()
    did = cliente.get(f"/execucoes/{relato().json()['execucao_id']}").json()["decisoes"][0]["id"]
    modelo.roteiro = list(FASE_B)
    r = cliente.post(f"/decisoes/{did}/mudar", json={"gerente": "Gerente A", "nivel": "medio",
                                                    "motivo": "tiros pararam às 6h"})
    assert r.status_code == 200
    d = cliente.get(f"/decisoes/{did}").json()
    assert d["nivel"] == "medio" and d["nivel_agente"] == "alto"
    assert d["historico"][-1]["motivo"] == "tiros pararam às 6h"


def test_descartar(modelo):
    modelo.roteiro = fase_a()
    did = cliente.get(f"/execucoes/{relato().json()['execucao_id']}").json()["decisoes"][0]["id"]
    r = cliente.post(f"/decisoes/{did}/descartar", json={"gerente": "Gerente A", "motivo": "alarme falso"})
    assert r.status_code == 200
    assert cliente.get(f"/decisoes/{did}").json()["status"] == "descartada"
    assert cliente.get("/painel").json()["unidades"][0]["aguardando_gerente"] is None


def test_erros_de_entrada(modelo):
    assert cliente.post("/relatos", json={"unidade_id": "nao-existe", "texto": "tiros"}).status_code == 404
    assert cliente.post("/relatos", json={"unidade_id": "cf-a", "texto": ""}).status_code == 422
    assert cliente.get("/decisoes/nao-existe").status_code == 404
    assert cliente.get("/execucoes/nao-existe").status_code == 404


def test_falha_do_modelo_vira_revisao_manual_e_o_gerente_aprova_o_nivel_da_regra(modelo):
    from app.agente.modelo import ErroModelo

    def quebrado(*a):
        raise ErroModelo("sem chave")
    servicos.configurar(servicos.plataforma(), chamar=quebrado, fundo=lambda t: t())
    eid = relato().json()["execucao_id"]
    e = cliente.get(f"/execucoes/{eid}").json()
    assert e["status"] == "revisao_manual"
    did = e["decisoes"][0]["id"]
    assert cliente.get("/painel").json()["unidades"][0]["aguardando_gerente"]["nivel"] == "alto"
    servicos.configurar(servicos.plataforma(), chamar=ClienteFalso(list(FASE_B)), fundo=lambda t: t())
    r = cliente.post(f"/decisoes/{did}/aprovar", json={"gerente": "Gerente A"})
    assert r.status_code == 200 and r.json()["nivel"] == "alto"


def test_unidades_sem_coordenadas(modelo):
    us = cliente.get("/unidades").json()
    assert {u["id"] for u in us} == {"cf-a", "cf-b", "cf-c"}
    assert all("lat" not in u for u in us)


def test_medio_valendo_segue_sozinho_para_a_fase_b(modelo):
    from app.contratos import Gatilho, Relato
    from tests.fakes import AGORA
    # CF C está calma e só tem um relato sem confirmação: a regra também diz médio, vale na hora
    servicos.plataforma().inserir_relatos([Relato("rc", "cf-c", "barulho de tiro longe", AGORA, "ACS")])
    medio_c = {**MEDIO, "unidade_id": "cf-c", "ids_tiroteios": [], "ids_relatos": ["rc"], "divergencia_da_regra": ""}
    modelo.roteiro = [
        usa(("ler_relatos", dict(unidade_id="cf-c", horas_atras=3)),
            ("buscar_tiroteios", dict(unidade_id="cf-c", raio_m=1000, horas_atras=6))),
        usa(("checar_regra", dict(unidade_id="cf-c", nivel_proposto="medio"))),
        usa(("registrar_decisao", medio_c)), fim(),
        # fase B, disparada sem o gerente
        usa(("agenda_do_dia", {}), ("agendar_reavaliacao", dict(em_minutos=60))),
        usa(("redigir_aviso", dict(publico="equipe", atendimento_id="", unidade_destino_id="", texto=EQUIPE)),
            ("redigir_aviso", dict(publico="coordenacao", atendimento_id="", unidade_destino_id="",
                                   texto=COORD.replace("alto", "médio")))),
        usa(("conferir_resultado", {})), fim("Feito."),
    ]
    eid = servicos.iniciar_fase_a(Gatilho("relato", "cf-c", relato_id="rc"))
    d = cliente.get(f"/execucoes/{eid}").json()["decisoes"][0]
    assert d["status"] == "vigente" and d["nivel"] == "medio"
    assert len(cliente.get(f"/decisoes/{d['id']}").json()["avisos"]) == 2
