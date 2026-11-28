"""Envio real dos avisos (Resend e Twilio simulados): só para o contato de quem testa, com trava e limite."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app import servicos
from app.clients import avisos as canal
from app.main import app
from app.agente.modelo import ErroModelo
from tests.fakes import decisao_vigente
from tests.test_contrato import sqlite_do_cenario

cliente = TestClient(app)


class Correio:
    """Faz o papel do Resend e da Twilio: guarda o que foi pedido e responde como mandarem."""
    def __init__(self, sms_codigo=None):
        self.pedidos, self.sms_codigo = [], sms_codigo

    def __call__(self, url, **kw):
        self.pedidos.append((url, kw))
        req = httpx.Request("POST", url)
        if "twilio" in url and self.sms_codigo:
            return httpx.Response(400, json={"code": self.sms_codigo}, request=req)
        return httpx.Response(200, json={"id": "ok"}, request=req)


@pytest.fixture
def ambiente(monkeypatch):
    for k, v in {"RESEND_API_KEY": "re_x", "EMAIL_FROM": "avisos@lepv.org", "TWILIO_ACCOUNT_SID": "ACx",
                 "TWILIO_AUTH_TOKEN": "t", "TWILIO_FROM": "+15550001111", "TWILIO_TRIAL": "1"}.items():
        monkeypatch.setenv(k, v)
    from app import limites
    limites.limitador = limites.Limitador(40, 10)
    p = sqlite_do_cenario()

    def quebrado(*a):
        raise ErroModelo("sem modelo no teste")
    servicos.configurar(p, chamar=quebrado, fundo=lambda t: t())
    yield p
    servicos.configurar(None)


def preparar(p, email="jurado@exemplo.org", celular="+5521999990000", status="vigente"):
    did = decisao_vigente(p, "cf-a", "alto") if status == "vigente" else p.salvar_decisao({
        "execucao_id": "exec-0", "unidade_id": "cf-a", "nivel_agente": "alto", "status": "pendente_aprovacao"})
    eid = p._q("SELECT execucao_id FROM decisoes WHERE id = ?", (did,))[0]["execucao_id"]
    p.salvar_contato(eid, email, celular)
    aid = p.salvar_aviso({"execucao_id": "exec-b", "decisao_id": did, "unidade_id": "cf-a", "publico": "paciente",
                          "atendimento_id": "a1", "unidade_destino_id": None,
                          "texto": "Paciente 1: atendimento de hoje suspenso por segurança. Escolha: /r/abc"})
    return aid


def test_email_sai_e_sms_do_trial_fica_nao_enviado_sem_chamar_a_twilio(ambiente, monkeypatch):
    correio = Correio()
    monkeypatch.setattr(canal.httpx, "post", correio)
    aid = preparar(ambiente)
    r = servicos.enviar_aviso(aid, ambiente)
    assert r == [{"canal": "email", "status": "enviado", "motivo": ""},
                 {"canal": "sms", "status": "nao_enviado", "motivo": canal.MOTIVO_TRIAL}]
    assert [u for u, _ in correio.pedidos] == ["https://api.resend.com/emails"]  # a Twilio não é chamada
    kw = correio.pedidos[0][1]
    assert kw["json"]["to"] == ["jurado@exemplo.org"] and "TESTE" in kw["json"]["text"]
    assert kw["json"]["subject"].startswith("[Teste · Copiloto] Aviso ao paciente")
    [aviso] = [a for a in cliente.get("/avisos").json() if a["id"] == aid]
    assert {e["canal"]: e["destino"] for e in aviso["envios"]} == {"email": "j***@exemplo.org",
                                                                   "sms": "+5521****0000"}


def test_com_upgrade_o_sms_sai_sem_acento(ambiente, monkeypatch):
    monkeypatch.setenv("TWILIO_TRIAL", "0")
    correio = Correio()
    monkeypatch.setattr(canal.httpx, "post", correio)
    r = servicos.enviar_aviso(preparar(ambiente), ambiente)
    assert r[1] == {"canal": "sms", "status": "enviado", "motivo": ""}
    sms = correio.pedidos[1][1]["data"]
    assert sms["To"] == "+5521999990000" and "seguranca" in sms["Body"]  # sem acento no SMS


def test_recusa_do_trial_pela_twilio_vira_motivo_legivel(ambiente, monkeypatch):
    monkeypatch.setenv("TWILIO_TRIAL", "0")  # alguém desligou o aviso sem fazer upgrade
    monkeypatch.setattr(canal.httpx, "post", Correio(sms_codigo=572006))
    assert servicos.enviar_aviso(preparar(ambiente), ambiente)[1]["motivo"] == canal.MOTIVO_TRIAL


def test_nada_sai_com_decisao_esperando_o_gerente(ambiente, monkeypatch):
    correio = Correio()
    monkeypatch.setattr(canal.httpx, "post", correio)
    r = servicos.enviar_aviso(preparar(ambiente, status="pendente"), ambiente)
    assert correio.pedidos == [] and all(x["status"] == "nao_enviado" for x in r)
    assert "espera o gerente" in r[0]["motivo"]


def test_limite_por_contato(ambiente, monkeypatch):
    monkeypatch.setenv("TWILIO_TRIAL", "0")
    monkeypatch.setattr(canal.httpx, "post", Correio())
    monkeypatch.setattr(servicos, "LIMITE_SMS_HORA", 1)
    servicos.enviar_aviso(preparar(ambiente), ambiente)
    r = servicos.enviar_aviso(preparar(ambiente), ambiente)
    assert r[1] == {"canal": "sms", "status": "nao_enviado", "motivo": "limite de 1 envios por hora para este contato"}


def test_sem_contato_fica_so_na_caixa_de_saida(ambiente, monkeypatch):
    correio = Correio()
    monkeypatch.setattr(canal.httpx, "post", correio)
    did = decisao_vigente(ambiente, "cf-a", "alto")
    aid = ambiente.salvar_aviso({"execucao_id": "e", "decisao_id": did, "unidade_id": "cf-a", "publico": "equipe",
                                 "texto": "Bom dia."})
    assert servicos.enviar_aviso(aid, ambiente) == [] and correio.pedidos == []


def test_sms_so_para_aviso_ao_paciente(ambiente, monkeypatch):
    correio = Correio()
    monkeypatch.setattr(canal.httpx, "post", correio)
    aid = preparar(ambiente)
    ambiente._x("UPDATE avisos SET dados = json_set(dados, '$.publico', 'equipe') WHERE id = ?", (aid,))
    assert [x["canal"] for x in servicos.enviar_aviso(aid, ambiente)] == ["email"]


def test_sem_chaves_vira_nao_enviado(ambiente, monkeypatch):
    for k in ("RESEND_API_KEY", "TWILIO_ACCOUNT_SID"):
        monkeypatch.delenv(k)
    r = servicos.enviar_aviso(preparar(ambiente), ambiente)
    assert [x["motivo"] for x in r] == ["envio de e-mail desligado (sem chave do Resend)",
                                        "envio de SMS desligado (sem chave da Twilio)"]


def test_twilio_fora_do_ar_nao_derruba(ambiente, monkeypatch):
    monkeypatch.setenv("TWILIO_TRIAL", "0")

    def caiu(url, **kw):
        raise httpx.ConnectTimeout("lento")
    monkeypatch.setattr(canal.httpx, "post", caiu)
    monkeypatch.setattr(canal.time, "sleep", lambda s: None)
    r = servicos.enviar_aviso(preparar(ambiente), ambiente)
    assert all(x["status"] == "nao_enviado" and "indisponível" in x["motivo"] for x in r)


def test_relato_com_contato_avisa_que_no_trial_so_o_email_chega(ambiente):
    r = cliente.post("/relatos", json={"unidade_id": "cf-a", "texto": "tiros perto", "contato_email": "j@x.org",
                                       "contato_celular": "(21) 99999-0000"})
    assert r.status_code == 202
    envio = r.json()["envio"]
    assert envio["email"] == "j***@x.org" and envio["celular"] == "+5521****0000"
    assert "apenas o e-mail será enviado" in envio["aviso"]
    eid = r.json()["execucao_id"]
    assert ambiente._q("SELECT celular FROM contatos_teste WHERE execucao_id = ?", (eid,))[0]["celular"] == "+5521999990000"


def test_contato_invalido_e_recusado_antes_de_criar_execucao(ambiente):
    antes = len(ambiente._q("SELECT id FROM execucoes"))
    r = cliente.post("/relatos", json={"unidade_id": "cf-a", "texto": "tiros", "contato_celular": "123"})
    assert r.status_code == 422 and len(ambiente._q("SELECT id FROM execucoes")) == antes


def test_canais_para_a_tela(ambiente):
    c = cliente.get("/avisos/canais").json()
    assert c["email"]["ativo"] and c["sms"]["trial"] and not c["sms"]["ativo"]
    assert "apenas o e-mail será enviado" in c["sms"]["texto"]


def test_salvar_aviso_dispara_o_envio():
    from app.db import PlataformaSQLite
    chamados = []
    p = PlataformaSQLite(":memory:", ao_salvar_aviso=chamados.append)
    aid = p.salvar_aviso({"execucao_id": "e", "texto": "oi"})
    assert chamados == [aid]


def test_formatos():
    assert canal.normalizar_celular("21 99999-0000") == "+5521999990000"
    assert canal.normalizar_celular("+55 (21) 3333-4444") == "+552133334444"
    assert canal.normalizar_celular("999") is None
    assert canal.normalizar_email("a@b") is None and canal.normalizar_email(" a@b.org ") == "a@b.org"
    assert canal.sem_acentos("Atenção: visita remarcada às 9h") == "Atencao: visita remarcada as 9h"
