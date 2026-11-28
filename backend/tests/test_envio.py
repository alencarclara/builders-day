"""Envio real de avisos por e-mail: cliente do Resend, travas e rota."""
import pytest
from fastapi.testclient import TestClient

from app import envio, servicos
from app.clients import email_resend
from app.contratos import Gatilho
from app.main import app
from tests.test_contrato import sqlite_do_cenario

cliente = TestClient(app)
PARA = "pessoa@exemplo.org"


class Http:
    def __init__(self, status=200, corpo=None, erro=None):
        self.status_code, self._corpo, self.erro, self.pedidos = status, corpo or {"id": "email-1"}, erro, []

    def post(self, url, **kw):
        self.pedidos.append(kw)
        if self.erro:
            raise self.erro
        return self

    def json(self):
        return self._corpo


@pytest.fixture
def chaves(monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "re_teste")
    monkeypatch.setenv("EMAIL_FROM", "avisos@exemplo.org")
    monkeypatch.setattr(email_resend.time, "sleep", lambda s: None)


def test_resend_manda_remetente_destinatario_e_texto(chaves):
    http = Http()
    r = email_resend.enviar(PARA, "Assunto", "Texto do aviso", cliente=http)
    assert r == {"enviado": True, "id": "email-1"}
    corpo = http.pedidos[0]["json"]
    assert corpo == {"from": "avisos@exemplo.org", "to": [PARA], "subject": "Assunto", "text": "Texto do aviso"}
    assert http.pedidos[0]["headers"]["Authorization"] == "Bearer re_teste"


def test_resend_sem_chave_recusado_ou_fora_do_ar_nao_levanta(chaves, monkeypatch):
    recusado = Http(403, {"message": "You can only send testing emails to your own email address"})
    r = email_resend.enviar(PARA, "a", "b", cliente=recusado)
    assert not r["enviado"] and "403" in r["motivo"] and "own email" in r["motivo"] and len(recusado.pedidos) == 1
    fora = Http(erro=TimeoutError())
    r = email_resend.enviar(PARA, "a", "b", cliente=fora)
    assert not r["enviado"] and "sem resposta" in r["motivo"] and len(fora.pedidos) == email_resend.TENTATIVAS
    monkeypatch.delenv("RESEND_API_KEY")
    assert "não configurado" in email_resend.enviar(PARA, "a", "b", cliente=Http(erro=AssertionError()))["motivo"]


@pytest.fixture
def p():
    from app import limites
    limites.limitador_de_envio = limites.Limitador(30, 5)
    s = sqlite_do_cenario()
    servicos.configurar(s, fundo=lambda t: t())
    yield s
    servicos.configurar(None)


def execucao_com_avisos(p, status="concluida"):
    eid = p.criar_execucao(Gatilho("fase_b", "cf-a", decisao_id="dec-x"))
    base = dict(execucao_id=eid, decisao_id="dec-x", unidade_id="cf-a", unidade_destino_id=None, criado_em=p.agora())
    p.salvar_aviso({**base, "publico": "equipe", "atendimento_id": None, "texto": "Equipe: abertura adiada. Avaliação às 07:40."})
    p.salvar_aviso({**base, "publico": "paciente", "atendimento_id": "a1", "texto": "Paciente 1: versão antiga do aviso."})
    p.salvar_aviso({**base, "publico": "paciente", "atendimento_id": "a1", "texto": "Paciente 1: seu pré-natal será na Clínica C."})
    p.salvar_aviso({**base, "publico": "paciente", "atendimento_id": "a2", "texto": "Paciente 2: escolha o novo horário."})
    p.finalizar_execucao(eid, status, "resumo")
    return eid


def test_so_sai_o_aviso_mais_recente_de_cada_publico_e_atendimento(p):
    eid = execucao_com_avisos(p)
    enviados = []
    r = envio.enviar_avisos(p, eid, PARA, lambda para, assunto, texto: (enviados.append((para, assunto, texto)),
                                                                       {"enviado": True, "id": "x"})[1])
    assert r["ok"] and r["enviados"] == 3 and len(enviados) == 3
    textos = " ".join(t for _, _, t in enviados)
    assert "versão antiga" not in textos and "Clínica C" in textos
    assert all(para == PARA and "[Teste · Programa Acesso]" in assunto and "Dados fictícios" in texto
               for para, assunto, texto in enviados)
    estados = {a["texto"][:18]: a["envio"] for a in p.listar_avisos(eid)}
    assert estados["Paciente 1: versão"] == "caixa_de_saida" and estados["Paciente 2: escolh"] == f"enviado:{PARA}"
    origens = {a["texto"][:18]: a["origem"] for a in cliente.get("/avisos").json()}
    assert origens["Paciente 1: versão"] == "simulado" and origens["Paciente 2: escolh"] == "ao_vivo"
    # pedir de novo não manda duas vezes ao mesmo endereço
    r2 = envio.enviar_avisos(p, eid, PARA, lambda *a: pytest.fail("não deveria enviar de novo"))
    assert r2["enviados"] == 0 and "já enviado" in r2["motivo"]


def test_execucao_nao_concluida_nao_envia_nada(p):
    eid = execucao_com_avisos(p, status="aguardando_humano")
    r = envio.enviar_avisos(p, eid, PARA, lambda *a: pytest.fail("não deveria enviar"))
    assert not r["ok"] and "concluída" in r["motivo"]


def test_falha_do_provedor_marca_nao_enviado_e_nao_quebra(p):
    eid = execucao_com_avisos(p)
    r = envio.enviar_avisos(p, eid, PARA, lambda *a: {"enviado": False, "motivo": "Resend respondeu 403"})
    assert not r["ok"] and r["enviados"] == 0 and "403" in r["motivo"]
    assert {a["envio"] for a in p.listar_avisos(eid)} == {"nao_enviado", "caixa_de_saida"}


def test_rota_valida_o_endereco_limita_por_ip_e_responde_sem_chave(p, monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    eid = execucao_com_avisos(p)
    assert cliente.post(f"/execucoes/{eid}/enviar-avisos", json={"email": "isto não é e-mail"}).status_code == 422
    assert cliente.post("/execucoes/nao-existe/enviar-avisos", json={"email": PARA}).status_code == 404
    r = cliente.post(f"/execucoes/{eid}/enviar-avisos", json={"email": PARA})
    assert r.status_code == 200 and r.json()["enviados"] == 0 and "não configurado" in r.json()["motivo"]
    for _ in range(4):
        cliente.post(f"/execucoes/{eid}/enviar-avisos", json={"email": PARA})
    assert cliente.post(f"/execucoes/{eid}/enviar-avisos", json={"email": PARA}).status_code == 429
