"""Rotas do protótipo com banco em memória, modelo falso e agente rodando na hora (sem thread)."""
import pytest
from fastapi.testclient import TestClient

from app import servicos
from app.main import app
from tests.fakes import ofertar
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
    usa(*ofertar("a4", "a5"),
        ("redigir_aviso", dict(publico="equipe", atendimento_id="", unidade_destino_id="", texto=EQUIPE)),
        ("redigir_aviso", dict(publico="coordenacao", atendimento_id="", unidade_destino_id="", texto=COORD))),
    usa(("conferir_resultado", {})),
    fim("Feito."),
]


@pytest.fixture
def modelo():
    from app import limites
    limites.limitador = limites.Limitador(40, 10)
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
    assert b["status"] == "concluida" and len(b["avisos"]) == 4  # equipe, coordenação e duas ofertas

    d = cliente.get(f"/decisoes/{did}").json()
    assert d["status"] == "vigente" and len(d["avisos"]) == 4
    assert [o["status"] for o in d["ofertas"]] == ["aberta", "aberta"] and "/r/" in d["ofertas"][0]["link"]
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


# ------------------------------------------------------------------ tempo real, pendências, caixa de saída
def test_sse_manda_os_passos_e_o_fim(modelo):
    modelo.roteiro = fase_a()
    eid = relato().json()["execucao_id"]
    with cliente.stream("GET", f"/execucoes/{eid}/stream") as r:
        texto = "".join(r.iter_text())
    assert texto.count("event: passo") == 4
    assert 'event: fim\ndata: {"status": "concluida"}' in texto
    assert '"ferramenta": "registrar_decisao"' in texto


def test_pedir_humano_aparece_nas_pendencias_e_a_resposta_retoma(modelo):
    modelo.roteiro = [usa(LER, ("pedir_humano", dict(unidade_id="cf-a", motivo="relato sem local claro",
                                                     pergunta="Foi do lado da unidade?")))]
    eid = relato().json()["execucao_id"]
    assert cliente.get(f"/execucoes/{eid}").json()["status"] == "aguardando_humano"
    [pend] = cliente.get("/pendencias").json()
    assert pend["pergunta"] == "Foi do lado da unidade?" and pend["unidade_nome"].startswith("Clínica")
    assert cliente.get("/painel").json()["pendencias"] == 1

    modelo.roteiro = [usa(BUSCAR), usa(CHECAR), usa(("registrar_decisao", DEC)), fim()]
    r = cliente.post(f"/pendencias/{pend['id']}/responder", json={"gerente": "Gerente A", "resposta": "Sim"})
    assert r.status_code == 202 and r.json()["execucao_id"] == eid
    assert cliente.get(f"/execucoes/{eid}").json()["status"] == "concluida"
    assert cliente.get("/pendencias").json() == []
    assert cliente.post(f"/pendencias/{pend['id']}/responder",
                        json={"gerente": "Gerente A", "resposta": "de novo"}).status_code == 409


def test_caixa_de_saida(modelo):
    modelo.roteiro = fase_a(MEDIO, "medio")
    did = cliente.get(f"/execucoes/{relato().json()['execucao_id']}").json()["decisoes"][0]["id"]
    modelo.roteiro = list(FASE_B)
    cliente.post(f"/decisoes/{did}/aprovar", json={"gerente": "Gerente A"})
    caixa = cliente.get("/avisos").json()
    assert {a["publico"] for a in caixa} == {"equipe", "coordenacao", "paciente"}
    assert all("/r/" in a["link"] for a in caixa if a["publico"] == "paciente")  # o link da oferta aparece na caixa
    assert all(a["origem"] == "simulado" and a["unidade_nome"] for a in caixa)


def test_mesmo_relato_nao_gera_duas_execucoes(modelo):
    modelo.roteiro = fase_a()
    primeiro = relato("tiros perto da escola").json()
    segundo = relato("  Tiros perto da escola ").json()
    assert segundo == {"execucao_id": primeiro["execucao_id"], "relato_id": None, "status": "repetido"}
    assert modelo.roteiro == []  # o modelo não foi chamado de novo


def test_limite_por_ip(modelo):
    from app import limites
    limites.limitador = limites.Limitador(40, 2)
    for i in range(2):
        modelo.roteiro = fase_a()
        assert relato(f"tiros {i}").status_code == 202
    r = relato("tiros 3")
    assert r.status_code == 429 and "por hora" in r.json()["detail"]


def test_limitador_libera_depois_de_uma_hora():
    from app.limites import Limitador
    agora = [0.0]
    lim = Limitador(1, 1, relogio=lambda: agora[0])
    lim.registrar("1.1.1.1")
    with pytest.raises(Exception):
        lim.registrar("2.2.2.2")  # total estourou
    agora[0] = 3601
    lim.registrar("2.2.2.2")


def test_pedido_do_gerente_dispara_o_agente(modelo):
    modelo.roteiro = fase_a()
    r = cliente.post("/avaliacao/rodar", json={"unidade_id": "cf-a", "gerente": "Gerente A"})
    assert r.status_code == 202
    e = cliente.get(f"/execucoes/{r.json()['execucao_id']}").json()
    assert e["gatilho"]["tipo"] == "manual" and "Gerente A" in e["gatilho"]["observacao"]
    assert cliente.post("/avaliacao/rodar", json={"unidade_id": "x"}).status_code == 404


def test_agenda_da_unidade(modelo):
    agenda = cliente.get("/unidades/cf-a/agenda").json()
    assert agenda["origem"] == "sintetico" and len(agenda["atendimentos"]) == 5
    assert all(a["remarcacao"] is None for a in agenda["atendimentos"])
    assert cliente.get("/unidades/x/agenda").status_code == 404


def test_saude_diz_quem_roda_cada_tarefa_do_agente(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("OPENROUTER_API_KEY", "y")
    for v in ("AGENTE_PROVEDOR", "AGENTE_PROVEDOR_FASE_A", "AGENTE_PROVEDOR_FASE_B", "AGENTE_MODELO_FASE_A",
              "AGENTE_MODELO_FASE_B"):
        monkeypatch.delenv(v, raising=False)
    agente = cliente.get("/saude").json()["agente"]
    assert agente["fase_a"] == "anthropic:claude-opus-5-5"
    assert agente["fase_b"].startswith("openrouter:")


def test_agenda_marca_afetados_pelo_nivel_encaminhados_e_com_a_equipe(modelo):
    from datetime import timedelta
    from app.contratos import ESCOLHA_NAO_CONSIGO
    from tests.fakes import AGORA, decisao_vigente
    p = servicos.plataforma()
    assert all(not a["afetado"] for a in cliente.get("/unidades/cf-a/agenda").json()["atendimentos"])  # sem decisão
    did = decisao_vigente(p, "cf-a", "medio")
    agenda = {a["id"]: a for a in cliente.get("/unidades/cf-a/agenda").json()["atendimentos"]}
    assert cliente.get("/unidades/cf-a/agenda").json()["nivel"] == "medio"
    assert {i for i, a in agenda.items() if a["afetado"]} == {"a4", "a5"}  # no médio, só as visitas
    # encaminhamento: aviso ao paciente com unidade de destino
    p.salvar_aviso({"execucao_id": "e", "decisao_id": did, "unidade_id": "cf-a", "publico": "paciente",
                    "atendimento_id": "a4", "unidade_destino_id": "cf-c", "texto": "vá à CF C"})
    # não consigo: oferta respondida com a saída fixa
    h = p.horarios_livres("cf-a", "pre-natal", AGORA, 1)
    o = p.criar_oferta("a5", "e", [h[0].id], AGORA + timedelta(hours=48), decisao_id=did)
    p.responder_oferta(o["token"], ESCOLHA_NAO_CONSIGO)
    agenda = {a["id"]: a for a in cliente.get("/unidades/cf-a/agenda").json()["atendimentos"]}
    assert agenda["a4"]["encaminhado_para"].startswith("Clínica da Família C")
    assert agenda["a5"]["com_a_equipe"] and not agenda["a4"]["com_a_equipe"]
    decisao_vigente(p, "cf-a", "alto")
    assert all(a["afetado"] for a in cliente.get("/unidades/cf-a/agenda").json()["atendimentos"])  # alto: todos
