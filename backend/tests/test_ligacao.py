"""Ligação do agente ao paciente quando a unidade fecha: conversa, freios, rotas e TwiML."""
import pytest
from fastapi.testclient import TestClient

from app import servicos
from app.agente import ligacao
from app.agente.modelo import ErroModelo, Resposta
from app.clients import telefonia_twilio as tel
from app.contratos import DecisaoVigente
from app.ferramentas import ErroFerramenta
from app.ferramentas.ligacao import DEFINICOES_L, FerramentasL
from app.main import app
from tests.fakes import cenario, decisao_vigente
from tests.test_contrato import sqlite_do_cenario
from tests.test_loop import ClienteFalso, usa

cliente = TestClient(app)


def fala(texto):
    return Resposta("end_turn", [{"type": "text", "text": texto}])


def test_esquemas_estritos():
    for d in DEFINICOES_L:
        s = d["input_schema"]
        assert d["strict"] and s["additionalProperties"] is False and set(s["required"]) == set(s["properties"])


def test_so_ha_ligacao_com_a_unidade_fechada_e_a_decisao_valendo():
    p = cenario()
    did = decisao_vigente(p, "cf-a", "medio")
    with pytest.raises(ValueError, match="alto ou crítico"):
        ligacao.iniciar("a1", did, p, ClienteFalso([]))
    did = decisao_vigente(p, "cf-a", "alto")
    p.decisoes[-1]["status"] = "pendente_aprovacao"
    with pytest.raises(ValueError, match="valendo"):
        ligacao.iniciar("a1", did, p, ClienteFalso([]))


def test_conversa_remarca_e_o_paciente_recebe_a_confirmacao():
    p = cenario()
    did = decisao_vigente(p, "cf-a", "alto")
    c = ClienteFalso([fala("Olá, aqui é a assistente virtual da Clínica da Família A. Falo com o Paciente 1?")])
    ini = ligacao.iniciar("a1", did, p, c)
    lid = ini["ligacao_id"]
    assert "assistente virtual" in ini["fala"] and not ini["encerrada"]
    contexto = c.chamadas[0]["messages"][0]["content"]
    assert "pre-natal" in contexto and "Paciente 1" in contexto and "nível alto" in contexto

    c.roteiro = [usa(("horarios_livres", dict(quantos=3))), fala("Tenho três horários. O primeiro serve?")]
    r = ligacao.responder(lid, "sou eu sim, prefiro remarcar", p, c)
    assert "horários" in r["fala"] and not r["encerrada"]
    dito = c.chamadas[1]["messages"][-1]["content"]
    assert "«sou eu sim, prefiro remarcar»" in dito and "transcrita" in dito  # a fala entra como dado

    horario_id = next(iter(ligacao._carregar(lid, p)["estado"]["horarios"]))
    c.roteiro = [usa(("marcar_horario", dict(horario_id=horario_id))),
                 usa(("encerrar_ligacao", dict(resumo="Remarcado por telefone."))),
                 fala("Combinado. Você vai receber uma mensagem com a data. Até logo.")]
    r = ligacao.responder(lid, "pode ser o primeiro", p, c)
    assert r["encerrada"] and r["resultado"] == "remarcado" and "Até logo" in r["fala"]
    assert {a.id: a.status for a in p.agenda}["a1"] == "remarcado"
    aviso = p.avisos[-1]
    assert aviso["publico"] == "paciente" and aviso["canal"] == "ligacao" and "remarcado para" in aviso["texto"]
    e = ligacao.estado(lid, p)
    assert [t["quem"] for t in e["transcricao"]] == ["agente", "paciente", "agente", "paciente", "agente"]
    assert p.execucoes[lid]["status"] == "concluida" and p.execucoes[lid]["metricas"]["chamadas_modelo"] == 6
    assert [s["ferramenta"] for s in p.passos] == ["horarios_livres", "marcar_horario", "encerrar_ligacao"]
    assert ligacao.responder(lid, "alô?", p, c)["encerrada"]  # depois de encerrada, nada mais roda


def nova(nivel="alto"):
    p = cenario()
    did = decisao_vigente(p, "cf-a", nivel)
    return p, FerramentasL(p, "lig-1", p.obter_decisao(did), "a1")


def test_freios_da_ligacao():
    p, f = nova()
    with pytest.raises(ErroFerramenta, match="não veio de horarios_livres"):
        f.executar("marcar_horario", dict(horario_id="inventado"))
    with pytest.raises(ErroFerramenta, match="ainda não foi resolvido"):
        f.executar("encerrar_ligacao", dict(resumo="tchau"))
    with pytest.raises(ErroFerramenta, match="não pode receber"):
        f.executar("encaminhar_para_unidade", dict(unidade_destino_id="cf-b"))  # tiroteio recente perto
    with pytest.raises(ErroFerramenta, match="não existe nesta ligação"):
        f.executar("registrar_decisao", {})
    assert not p.avisos


def test_encaminhar_registra_e_manda_o_link_do_mapa():
    p, f = nova()
    f.executar("outras_unidades", {})
    f.executar("encaminhar_para_unidade", dict(unidade_destino_id="cf-c"))
    assert f.resultado == "encaminhado"
    aviso = p.avisos[-1]
    assert aviso["unidade_destino_id"] == "cf-c" and "google.com/maps" in aviso["texto"]
    with pytest.raises(ErroFerramenta, match="já ficou como"):
        f.executar("marcar_horario", dict(horario_id="x"))
    f.executar("encerrar_ligacao", dict(resumo="Encaminhado à unidade C."))
    assert f.encerrada


def test_passar_para_equipe_deixa_recado_e_permite_encerrar():
    p, f = nova()
    f.executar("passar_para_equipe", dict(motivo="Paciente não pode em nenhum horário e não consegue se deslocar."))
    assert f.resultado == "equipe" and p.avisos[-1]["publico"] == "equipe" and "Procurar o paciente" in p.avisos[-1]["texto"]
    f.executar("encerrar_ligacao", dict(resumo="Equipe vai procurar."))


def test_falha_do_modelo_termina_com_a_equipe_avisada():
    p = cenario()
    did = decisao_vigente(p, "cf-a", "alto")
    ini = ligacao.iniciar("a1", did, p, ClienteFalso([fala("Olá.")]))

    def quebrado(*a):
        raise ErroModelo("sem crédito")

    r = ligacao.responder(ini["ligacao_id"], "oi", p, quebrado)
    assert r["encerrada"] and r["resultado"] == "equipe" and r["fala"] == ligacao.FALA_DE_CONTINGENCIA
    assert p.avisos[-1]["publico"] == "equipe"


def test_limite_de_falas_encerra_com_a_equipe():
    p = cenario()
    did = decisao_vigente(p, "cf-a", "alto")
    c = ClienteFalso([fala("Olá.")])
    lid = ligacao.iniciar("a1", did, p, c)["ligacao_id"]
    for _ in range(ligacao.MAX_TURNOS):
        c.roteiro = [fala("Pode repetir?")]
        assert not ligacao.responder(lid, "hã?", p, c)["encerrada"]
    r = ligacao.responder(lid, "hã?", p, c)
    assert r["encerrada"] and r["resultado"] == "equipe"


# ------------------------------------------------------------------ Twilio
def test_numero_brasileiro_e_normalizado_e_mascarado():
    assert tel.normalizar("(21) 99999-8888") == "+5521999998888" and tel.normalizar("+55 21 99999-8888") == "+5521999998888"
    assert tel.telefone_valido("+5521999998888") and not tel.telefone_valido("21999998888")
    assert tel.mascarar("+5521999998888") == "+55…8888"


def test_twilio_disca_com_a_url_de_voz_e_nao_levanta(monkeypatch):
    for v, x in (("TWILIO_ACCOUNT_SID", "ACteste"), ("TWILIO_AUTH_TOKEN", "segredo"), ("TWILIO_FROM", "+15550001111")):
        monkeypatch.setenv(v, x)
    pedidos = []

    class Http:
        status_code = 201

        def post(self, url, **kw):
            pedidos.append((url, kw))
            return self

        def json(self):
            return {"sid": "CA123"}

    r = tel.ligar("+5521999998888", "https://exemplo.org/voz/abc/inicio", cliente=Http())
    assert r == {"ok": True, "sid": "CA123"}
    url, kw = pedidos[0]
    assert url.endswith("/Accounts/ACteste/Calls.json") and kw["auth"] == ("ACteste", "segredo")
    assert kw["data"] == {"To": "+5521999998888", "From": "+15550001111",
                          "Url": "https://exemplo.org/voz/abc/inicio", "Method": "POST"}

    class Fora:
        def post(self, *a, **k):
            raise TimeoutError()

    assert not tel.ligar("+5521999998888", "https://x", cliente=Fora())["ok"]
    monkeypatch.delenv("TWILIO_FROM")
    assert "não configurada" in tel.ligar("+5521999998888", "https://x", cliente=Fora())["motivo"]


def test_twiml_fala_em_portugues_ouve_e_escapa_o_texto():
    x = tel.twiml_falar_e_ouvir("Posso remarcar <hoje> & amanhã?", "https://exemplo.org/voz/abc/fala")
    assert '<Gather input="speech" language="pt-BR"' in x and 'action="https://exemplo.org/voz/abc/fala"' in x
    assert "&lt;hoje&gt; &amp; amanhã" in x and '<Say language="pt-BR">' in x and "actionOnEmptyResult" in x
    assert "<Hangup/>" in tel.twiml_falar_e_desligar("Até logo.")


# ------------------------------------------------------------------ rotas
@pytest.fixture
def mundo(monkeypatch):
    from app import limites
    limites.limitador = limites.Limitador(40, 10)
    for v in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM", "BASE_URL", "RAILWAY_PUBLIC_DOMAIN",
              "ELEVENLABS_API_KEY"):  # nenhum teste gasta crédito de voz
        monkeypatch.delenv(v, raising=False)
    p = sqlite_do_cenario()
    falso = ClienteFalso([])
    servicos.configurar(p, chamar=falso, fundo=lambda t: t())
    yield p, falso
    servicos.configurar(None)


def test_rota_recusa_sem_fechamento_e_abre_a_ligacao_simulada_com_a_unidade_fechada(mundo):
    p, falso = mundo
    assert cliente.post("/atendimentos/nao-existe/ligacao", json={}).status_code == 404
    assert cliente.post("/atendimentos/a1/ligacao", json={}).status_code == 409  # sem decisão valendo
    decisao_vigente(p, "cf-a", "alto")
    assert isinstance(p.decisao_vigente("cf-a"), DecisaoVigente)
    assert cliente.post("/atendimentos/a1/ligacao", json={"telefone": "123"}).status_code == 422

    falso.roteiro = [fala("Olá, aqui é a assistente virtual da unidade.")]
    r = cliente.post("/atendimentos/a1/ligacao", json={"telefone": "(21) 99999-8888"})
    assert r.status_code == 201
    j = r.json()
    assert j["canal"] == "navegador" and "não configurada" in j["discagem"] and j["telefone"] == "+55…8888"
    assert j["primeira_fala"].startswith("Olá") and j["pagina"].endswith(f"/ligacao/{j['ligacao_id']}")
    lid = j["ligacao_id"]

    pagina = cliente.get(f"/ligacao/{lid}")
    assert pagina.status_code == 200 and "Ligação simulada" in pagina.text and "Dados fictícios" in pagina.text
    falso.roteiro = [fala("Você prefere remarcar ou ser atendido hoje em outra unidade?")]
    r = cliente.post(f"/ligacao/{lid}/fala", json={"texto": "sou eu"})
    assert r.status_code == 200 and "remarcar" in r.json()["fala"]
    e = cliente.get(f"/ligacao/{lid}/estado").json()
    assert len(e["transcricao"]) == 3 and e["origem"] == "sintetico"
    assert "21999998888" not in str(e) and "99999" not in p.carregar_conversa(lid).__repr__()  # número não é gravado
    assert cliente.get("/ligacao/nao-existe/estado").status_code == 404


def test_webhooks_de_voz_devolvem_twiml_e_desligam_no_fim(mundo):
    p, falso = mundo
    decisao_vigente(p, "cf-a", "alto")
    falso.roteiro = [fala("Olá, aqui é a assistente virtual da unidade.")]
    lid = cliente.post("/atendimentos/a1/ligacao", json={}).json()["ligacao_id"]

    r = cliente.post(f"/voz/{lid}/inicio")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/xml")
    assert "<Gather" in r.text and "assistente virtual" in r.text and f"/voz/{lid}/fala" in r.text

    falso.roteiro = [usa(("passar_para_equipe", dict(motivo="Paciente pediu para falar com uma pessoa."))),
                     usa(("encerrar_ligacao", dict(resumo="Equipe vai procurar."))),
                     fala("A equipe da unidade vai procurar você. Até logo.")]
    r = cliente.post(f"/voz/{lid}/fala", data={"SpeechResult": "quero falar com uma pessoa"})
    assert "<Hangup/>" in r.text and "equipe da unidade" in r.text and "<Gather" not in r.text
    assert cliente.get(f"/ligacao/{lid}/estado").json()["resultado"] == "equipe"
    assert "<Hangup/>" in cliente.post("/voz/nao-existe/inicio").text


def test_ligacao_nao_encaminha_gestante_para_viagem_longa():
    """Regra de encaminhamento também na ligação: outras_unidades vazia com o próximo passo, e o freio."""
    import json as _json
    from app.ferramentas import ErroFerramenta as _Erro
    from app.ferramentas.ligacao import FerramentasL
    from tests.fakes import cenario, decisao_vigente

    p = cenario()
    did = decisao_vigente(p, "cf-a", "alto")
    p.rota = lambda origem, destino: {"duracao_min": 60, "linha": "999", "resumo": "linha 999", "origem": "sintetico"}
    f = FerramentasL(p, "exec-l", p.obter_decisao(did), "a1")  # a1: pré-natal
    r = _json.loads(f.executar("outras_unidades", {})[0])
    assert r["opcoes"] == [] and "marcar_horario" in r["proximo_passo"]
    with pytest.raises(_Erro, match="limite de 30 min"):
        f.executar("encaminhar_para_unidade", {"unidade_destino_id": "cf-c"})
