"""Simulação isolada de 24/01/2025: banco e relógio próprios, agente roteirizado, rotas e link do paciente."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import servicos, simulacoes
from app.main import app
from app.regra import guarda, placar
from tests.test_contrato import sqlite_do_cenario
from tests.test_loop import ClienteFalso, fim, usa

cliente = TestClient(app)
UID = simulacoes.UNIDADE_PADRAO


def nivel_da_regra() -> str:
    agora = simulacoes.hora_inicial()
    unidades, _ = placar.carregar_unidades()
    u = next(x for x in unidades if x.id == UID)
    tiros = [t for t in placar.carregar_tiroteios() if t.quando <= agora]
    return guarda.avaliar(u, tiros, [], agora).nivel


def roteiro_fase_a(nivel: str):
    return [usa(("buscar_tiroteios", dict(unidade_id=UID, raio_m=1000, horas_atras=3)),
                ("checar_regra", dict(unidade_id=UID, nivel_proposto=nivel))),
            usa(("registrar_decisao", dict(unidade_id=UID, nivel=nivel, acoes=["adiar a abertura"],
                                           justificativa="tiroteios com ação policial perto, antes da abertura",
                                           ids_tiroteios=["566e8ab0-2c69-4164-93db-bcb0becd5b19"], ids_relatos=[], divergencia_da_regra="",
                                           reavaliar_em_min=60))),
            fim("Proposta registrada.")]


@pytest.fixture
def mundo():
    from app import limites
    limites.limitador = limites.Limitador(40, 10)
    falso = ClienteFalso([])
    servicos.configurar(sqlite_do_cenario(), chamar=falso, fundo=lambda t: t())
    simulacoes.configurar(chamar=falso, fundo=lambda t: t())
    yield falso
    simulacoes.configurar()
    servicos.configurar(None)


def test_a_regra_ve_risco_alto_na_clinica_padrao_as_06h40():
    assert nivel_da_regra() in ("alto", "critico")  # a simulação precisa chegar no gerente


def test_simulacao_roda_o_agente_no_dia_e_espera_o_gerente(mundo):
    nivel = nivel_da_regra()
    c = cliente.get("/simulacoes/clinicas").json()
    assert c["padrao"] == UID and c["inicio"].startswith("2025-01-24T06:40") and len(c["clinicas"]) >= 4
    assert cliente.post("/simulacoes", json={"unidade_id": "nao-existe"}).status_code == 422

    mundo.roteiro = roteiro_fase_a(nivel)
    r = cliente.post("/simulacoes", json={})
    assert r.status_code == 201
    e = r.json()
    assert e["relogio"] == {"modo": "simulado", "agora": "2025-01-24T06:40:00-03:00", "parado": True}
    assert e["unidade"]["id"] == UID and e["o_que_aconteceu_de_fato"]["acao_observada"]
    assert e["tiroteios"] and all(t["quando"] <= "2025-01-24T06:40" + "~" for t in e["tiroteios"])  # nada do futuro
    passos = e["execucoes"][0]["passos"]
    assert [p["ferramenta"] for p in passos][:3] == ["buscar_tiroteios", "checar_regra", "registrar_decisao"]
    assert passos[0]["origem"] == "historico"
    d = e["decisoes"][0]
    assert d["status"] == "pendente_aprovacao" and d["nivel"] == nivel and not e["avisos"]

    # o ao vivo não foi tocado: a decisão existe só dentro da simulação
    assert servicos.plataforma().obter_decisao(d["id"]) is None
    assert cliente.get("/simulacoes/nao-existe").status_code == 404

    sid = e["id"]
    e = cliente.post(f"/simulacoes/{sid}/decisoes/{d['id']}/aprovar", json={"gerente": "Jurada"}).json()
    assert e["decisoes"][0]["status"] == "vigente"
    assert [x["fase"] for x in e["execucoes"]] == ["tiroteio", "fase_b"]
    assert cliente.post(f"/simulacoes/{sid}/decisoes/{d['id']}/aprovar", json={}).status_code == 409
    assert e["agenda"] and all(a["origem"] == "sintetico" for a in e["agenda"])


def test_duas_simulacoes_nao_se_misturam_e_o_link_do_paciente_fica_na_dele(mundo):
    nivel = nivel_da_regra()
    mundo.roteiro = roteiro_fase_a(nivel)
    a = cliente.post("/simulacoes", json={}).json()
    mundo.roteiro = roteiro_fase_a(nivel)
    b = cliente.post("/simulacoes", json={}).json()
    assert a["id"] != b["id"]
    cliente.post(f"/simulacoes/{a['id']}/decisoes/{a['decisoes'][0]['id']}/descartar", json={"motivo": "teste"})
    assert cliente.get(f"/simulacoes/{a['id']}").json()["decisoes"][0]["status"] == "descartada"
    assert cliente.get(f"/simulacoes/{b['id']}").json()["decisoes"][0]["status"] == "pendente_aprovacao"

    s = simulacoes.obter(b["id"])
    agenda = s.p.ler_agenda(UID)
    horarios = s.p.horarios_livres(UID, agenda[0].servico, s.agora, 2)
    oferta = s.p.criar_oferta(agenda[0].id, s.execucoes[0], [h.id for h in horarios], s.agora + timedelta(hours=4))
    token = oferta["token"]
    assert simulacoes.do_token(token) is s and simulacoes.do_token("token-que-nao-existe") is None
    pagina = cliente.get(f"/r/{token}")
    assert pagina.status_code == 200 and agenda[0].paciente in pagina.text


def test_simulacao_expira_e_tem_teto(mundo, monkeypatch):
    monkeypatch.setattr(simulacoes, "MAX_SIMULACOES", 1)
    mundo.roteiro = roteiro_fase_a(nivel_da_regra())
    primeira = cliente.post("/simulacoes", json={}).json()["id"]
    assert cliente.post("/simulacoes", json={}).status_code == 429
    simulacoes.obter(primeira).criada -= simulacoes.VIDA_S + 1
    assert cliente.post("/simulacoes", json={}).status_code == 201
    assert simulacoes.obter(primeira) is None


def test_rotas_reais_atendem_a_simulacao_com_sim_na_url(mundo):
    """A Sala do gerente usa as rotas de sempre com ?sim=<id>: banco e relógio são os da simulação."""
    mundo.roteiro = roteiro_fase_a(nivel_da_regra())
    e = cliente.post("/simulacoes", json={}).json()
    sid, d = e["id"], e["decisoes"][0]
    q = f"?sim={sid}"

    painel = cliente.get("/painel" + q).json()
    assert painel["relogio"] == "simulado" and painel["agora"].startswith("2025-01-24T06:40")
    da_clinica = next(u for u in painel["unidades"] if u["unidade_id"] == UID)
    assert da_clinica["aguardando_gerente"]
    saude = cliente.get("/saude" + q).json()["relogio"]
    assert saude["modo"] == "simulado" and saude["agora_local"].startswith("2025-01-24T06:40")
    assert cliente.get(f"/decisoes/{d['id']}" + q).json()["status"] == "pendente_aprovacao"
    assert cliente.get(f"/execucoes/{e['execucoes'][0]['id']}" + q).json()["passos"]

    # sem ?sim= é o ao vivo: outra hora, e a decisão da simulação não existe lá
    vivo = cliente.get("/painel").json()
    assert vivo["relogio"] == "ao_vivo" and not vivo["agora"].startswith("2025-01-24")
    assert cliente.get(f"/decisoes/{d['id']}").status_code == 404
    assert cliente.get("/painel?sim=nao-existe").status_code == 410

    r = cliente.post(f"/decisoes/{d['id']}/aprovar" + q, json={"gerente": "Jurada"})
    assert r.status_code == 200 and r.json()["status"] == "vigente"
    s = simulacoes.obter(sid)
    assert s.p.obter_decisao(d["id"])["status"] == "vigente"
    fase_b = s.p.obter_execucao(r.json()["execucao_fase_b"])  # a fase B rodou no banco da simulação
    assert fase_b and fase_b["gatilho"]["tipo"] == "fase_b"
    assert servicos.plataforma().obter_execucao(r.json()["execucao_fase_b"]) is None
    assert cliente.get("/saude").json()["relogio"]["modo"] == "ao_vivo"  # o contexto não vazou
