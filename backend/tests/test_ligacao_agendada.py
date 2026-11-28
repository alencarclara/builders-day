"""Ligação agendada: o gerente marca a hora, a página /l/{codigo} "toca" no celular de quem testa e, ao
atender, a conversa é a mesma da ligação simulada. Simulação do Twilio: nenhum telefone real toca.

Nenhum teste chama o modelo nem o ElevenLabs: modelo falso, plataforma SQLite em memória e relógio controlado.
"""
import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import servicos
from app.agente.modelo import Resposta
from app.clients import voz_elevenlabs as voz
from app.main import app
from tests.fakes import AGORA, decisao_vigente
from tests.test_contrato import sqlite_do_cenario
from tests.test_loop import ClienteFalso

cliente = TestClient(app)
# AGORA = 24/01/2025 09:40 UTC = 06:40 em Brasília. "07:00" é 20 minutos depois.
HORA = AGORA + timedelta(minutes=20)


def fala(texto):
    return Resposta("end_turn", [{"type": "text", "text": texto}])


@pytest.fixture
def mundo(monkeypatch):
    from app import limites
    from app.api import ligacao_agendada as la
    limites.limitador = limites.Limitador(40, 10)
    la.limitador_de_agendamento = limites.Limitador(40, 20)
    for v in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM", "BASE_URL", "RAILWAY_PUBLIC_DOMAIN",
              "ELEVENLABS_API_KEY"):  # nenhum teste gasta crédito de voz
        monkeypatch.delenv(v, raising=False)
    p = sqlite_do_cenario()
    relogio = {"t": AGORA}
    p._agora = lambda: relogio["t"]
    falso = ClienteFalso([])
    servicos.configurar(p, chamar=falso, fundo=lambda t: t())
    yield p, falso, relogio
    servicos.configurar(None)


def agendar(hora="07:00", atendimento="a1"):
    return cliente.post(f"/atendimentos/{atendimento}/ligacao-agendada", json={"hora": hora})


def test_agendar_devolve_o_contrato_e_nao_conta_execucao(mundo):
    from app import limites
    p, _, _ = mundo
    decisao_vigente(p, "cf-a", "alto")
    limites.limitador = limites.Limitador(0, 0)  # criar não chama o modelo: não entra no limite de custo
    r = agendar()
    assert r.status_code == 201
    j = r.json()
    assert set(j) == {"id", "codigo", "hora", "status", "pagina"}
    assert re.fullmatch(r"[A-HJ-NP-Z2-9]{8}", j["codigo"])
    assert j["hora"] == "2025-01-24T07:00:00-03:00" and j["status"] == "agendada"
    assert j["pagina"].startswith("http") and j["pagina"].endswith("/ligacao")  # endereço único, sem código


def test_agendar_recusa_atendimento_inexistente_unidade_aberta_e_hora_ruim(mundo):
    p, _, _ = mundo
    assert agendar(atendimento="nao-existe").status_code == 404
    assert agendar().status_code == 409  # sem decisão valendo
    decisao_vigente(p, "cf-a", "medio")
    r = agendar()
    assert r.status_code == 409 and "alto ou crítico" in r.json()["detail"]
    decisao_vigente(p, "cf-a", "critico")
    for ruim in ("7h", "25:00", "07:60", "", "07:00:00"):
        assert agendar(ruim).status_code == 422, ruim
    assert agendar("06:38").status_code == 422  # mais de 1 minuto no passado
    assert agendar("06:39").status_code == 201  # 1 minuto de folga


def test_nao_agenda_duas_ligacoes_ativas_para_o_mesmo_atendimento(mundo):
    p, _, relogio = mundo
    decisao_vigente(p, "cf-a", "alto")
    codigo = agendar().json()["codigo"]
    r = agendar("08:00")
    assert r.status_code == 409 and "já" in r.json()["detail"]
    relogio["t"] = HORA  # tocando também bloqueia
    assert agendar("08:00").status_code == 409
    assert cliente.post(f"/l/{codigo}/cancelar").status_code == 200
    assert agendar("08:00").status_code == 201  # cancelada libera


def test_ligacao_perdida_libera_novo_agendamento(mundo):
    p, _, relogio = mundo
    decisao_vigente(p, "cf-a", "alto", minutos=180)
    agendar()
    relogio["t"] = HORA + timedelta(minutes=16)
    assert agendar("08:00").status_code == 201


def test_limite_por_ip_no_agendamento(mundo):
    from app import limites
    from app.api import ligacao_agendada as la
    p, _, _ = mundo
    decisao_vigente(p, "cf-a", "alto")
    la.limitador_de_agendamento = limites.Limitador(40, 1)
    codigo = agendar().json()["codigo"]
    cliente.post(f"/l/{codigo}/cancelar")
    assert agendar().status_code == 429


def test_agenda_traz_a_ligacao_agendada_mais_recente(mundo):
    p, _, _ = mundo
    decisao_vigente(p, "cf-a", "alto")
    itens = {a["id"]: a for a in cliente.get("/unidades/cf-a/agenda").json()["atendimentos"]}
    assert all(a["ligacao_agendada"] is None for a in itens.values())
    primeiro = agendar().json()
    cliente.post(f"/l/{primeiro['codigo']}/cancelar")
    j = agendar("07:30").json()
    itens = {a["id"]: a for a in cliente.get("/unidades/cf-a/agenda").json()["atendimentos"]}
    la = itens["a1"]["ligacao_agendada"]
    assert la == {"codigo": j["codigo"], "hora": "2025-01-24T07:30:00-03:00", "status": "agendada",
                  "pagina": j["pagina"]}
    assert sum(1 for a in itens.values() if a["ligacao_agendada"]) == 1


def test_estado_anda_de_agendada_para_tocando_e_perdida(mundo):
    p, _, relogio = mundo
    decisao_vigente(p, "cf-a", "alto", minutos=180)
    codigo = agendar().json()["codigo"]
    e = cliente.get(f"/l/{codigo}/estado").json()
    assert e["status"] == "agendada" and e["hora"] == "2025-01-24T07:00:00-03:00"
    assert e["agora"] == "2025-01-24T06:40:00-03:00" and e["ligacao_id"] is None
    assert "Clínica da Família A" in e["unidade"] and e["paciente"] and e["servico"] == "pre-natal"
    relogio["t"] = HORA
    assert cliente.get(f"/l/{codigo}/estado").json()["status"] == "tocando"
    relogio["t"] = HORA + timedelta(minutes=14, seconds=59)
    assert cliente.get(f"/l/{codigo}/estado").json()["status"] == "tocando"
    relogio["t"] = HORA + timedelta(minutes=15)
    assert cliente.get(f"/l/{codigo}/estado").json()["status"] == "perdida"
    assert cliente.post(f"/l/{codigo}/atender").status_code == 409
    assert cliente.post(f"/l/{codigo}/cancelar").status_code == 409
    assert cliente.get("/l/NAOEXISTE/estado").status_code == 404


def test_atender_so_na_hora_abre_a_ligacao_uma_vez(mundo):
    p, falso, relogio = mundo
    decisao_vigente(p, "cf-a", "alto")
    codigo = agendar().json()["codigo"]
    relogio["t"] = HORA - timedelta(minutes=2)
    r = cliente.post(f"/l/{codigo}/atender")
    assert r.status_code == 409 and not falso.chamadas  # antes da hora, nada roda
    relogio["t"] = HORA - timedelta(seconds=20)  # folga para relógio adiantado do celular
    falso.roteiro = [fala("Olá, aqui é a assistente virtual da Clínica da Família A. Falo com o Paciente 1?")]
    r = cliente.post(f"/l/{codigo}/atender")
    assert r.status_code == 200
    j = r.json()
    assert j["ligacao_id"] and j["fala"].startswith("Olá") and "audio_url" not in j
    e = cliente.get(f"/l/{codigo}/estado").json()
    assert e["status"] == "atendida" and e["ligacao_id"] == j["ligacao_id"]
    assert cliente.post(f"/l/{codigo}/atender").status_code == 409
    assert cliente.post(f"/l/{codigo}/cancelar").status_code == 409
    # dali em diante a página conversa pelas rotas da ligação simulada
    falso.roteiro = [fala("Você prefere remarcar?")]
    r = cliente.post(f"/ligacao/{j['ligacao_id']}/fala", json={"texto": "sou eu"})
    assert r.status_code == 200 and "remarcar" in r.json()["fala"]
    assert len(cliente.get(f"/ligacao/{j['ligacao_id']}/estado").json()["transcricao"]) == 3
    item = next(a for a in cliente.get("/unidades/cf-a/agenda").json()["atendimentos"] if a["id"] == "a1")
    assert item["ligacao_agendada"]["status"] == "atendida"


def test_atender_confere_de_novo_o_nivel_e_entra_no_limite(mundo):
    from app import limites
    p, falso, relogio = mundo
    decisao_vigente(p, "cf-a", "alto")
    codigo = agendar().json()["codigo"]
    relogio["t"] = HORA
    decisao_vigente(p, "cf-a", "medio")  # a unidade reabriu antes da hora
    r = cliente.post(f"/l/{codigo}/atender")
    assert r.status_code == 409 and "alto ou crítico" in r.json()["detail"] and not falso.chamadas
    decisao_vigente(p, "cf-a", "alto")
    limites.limitador = limites.Limitador(0, 0)
    assert cliente.post(f"/l/{codigo}/atender").status_code == 429
    assert cliente.get(f"/l/{codigo}/estado").json()["status"] == "tocando"  # 429 não consome a ligação


def test_atender_devolve_a_voz_do_elevenlabs_pelo_mesmo_caminho(mundo, monkeypatch):
    p, falso, relogio = mundo
    decisao_vigente(p, "cf-a", "alto")
    codigo = agendar().json()["codigo"]
    relogio["t"] = HORA
    monkeypatch.setattr(voz, "configurado", lambda: True)
    monkeypatch.setattr(voz, "falar", lambda texto: "a" * 20)
    monkeypatch.setattr(voz, "fixo_pronto", lambda frase: "b" * 20)
    falso.roteiro = [fala("Olá.")]
    j = cliente.post(f"/l/{codigo}/atender").json()
    assert j["audio_url"].endswith("/voz/audio/" + "a" * 20 + ".mp3")


def test_cancelar_e_recusar(mundo):
    p, _, relogio = mundo
    decisao_vigente(p, "cf-a", "alto")
    codigo = agendar().json()["codigo"]
    r = cliente.post(f"/l/{codigo}/cancelar")
    assert r.status_code == 200 and r.json()["status"] == "cancelada"
    assert cliente.get(f"/l/{codigo}/estado").json()["status"] == "cancelada"
    assert cliente.post(f"/l/{codigo}/cancelar").status_code == 409
    relogio["t"] = HORA
    assert cliente.post(f"/l/{codigo}/atender").status_code == 409
    codigo = agendar("07:10").json()["codigo"]
    relogio["t"] = HORA + timedelta(minutes=10)  # tocando: Recusar na página
    assert cliente.post(f"/l/{codigo}/cancelar").json()["status"] == "cancelada"
    assert cliente.post("/l/NAOEXISTE/cancelar").status_code == 404


def test_pagina_do_celular(mundo):
    p, _, _ = mundo
    decisao_vigente(p, "cf-a", "alto")
    codigo = agendar().json()["codigo"]
    r = cliente.get(f"/l/{codigo}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "Ligação simulada: no produto real ela chega pelo telefone (Twilio). Pacientes e dados fictícios." in r.text
    assert "Ativar para receber a ligação" in r.text and "wakeLock" in r.text and f'"{codigo}"' in r.text
    assert "http://" not in r.text.replace("http://www.w3.org", "") and "https://" not in r.text  # nada externo
    r = cliente.get("/l/NAOEXISTE")
    assert r.status_code == 404 and "não encontrada" in r.text and "Twilio" in r.text


# ------------------------------------------------------------------ endereço único, sem código
def test_pagina_unica_sem_codigo(mundo):
    r = cliente.get("/ligacao")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "Ligação simulada: no produto real ela chega pelo telefone (Twilio)." in r.text
    assert "Ativar para receber a ligação" in r.text and "CODIGO = null" in r.text
    assert "/ligacao-agendada/proxima" in r.text


def test_proxima_ligacao_e_a_mais_cedo_ainda_ativa(mundo):
    p, _, relogio = mundo
    assert cliente.get("/ligacao-agendada/proxima").json() == {"codigo": None}
    decisao_vigente(p, "cf-a", "alto", minutos=180)
    tarde = agendar("07:30", "a1").json()["codigo"]
    cedo = agendar("07:00", "a2").json()["codigo"]
    assert cliente.get("/ligacao-agendada/proxima").json()["codigo"] == cedo
    relogio["t"] = HORA + timedelta(minutes=1)  # 07:01: a das 07:00 está tocando, continua sendo a próxima
    assert cliente.get("/ligacao-agendada/proxima").json()["codigo"] == cedo
    cliente.post(f"/l/{cedo}/cancelar")
    assert cliente.get("/ligacao-agendada/proxima").json()["codigo"] == tarde
    relogio["t"] = HORA + timedelta(minutes=46)  # 07:46: a das 07:30 ficou perdida
    assert cliente.get("/ligacao-agendada/proxima").json() == {"codigo": None}


def test_opcoes_lista_so_atendimentos_de_unidade_em_alto_ou_critico_sem_ligacao_ativa(mundo):
    p, _, _ = mundo
    assert cliente.get("/ligacao-agendada/opcoes").json()["atendimentos"] == []  # nada fechado
    decisao_vigente(p, "cf-a", "medio")
    assert cliente.get("/ligacao-agendada/opcoes").json()["atendimentos"] == []
    decisao_vigente(p, "cf-a", "alto")
    j = cliente.get("/ligacao-agendada/opcoes").json()
    ids = [a["id"] for a in j["atendimentos"]]
    assert "a1" in ids and j["origem"] == "sintetico"
    a1 = next(a for a in j["atendimentos"] if a["id"] == "a1")
    assert {"id", "paciente", "servico", "hora", "unidade"} <= set(a1)
    assert re.fullmatch(r"\d{2}:\d{2}", j["sugestao"])  # hora sugerida para o campo, em Brasília
    agendar()
    assert "a1" not in [a["id"] for a in cliente.get("/ligacao-agendada/opcoes").json()["atendimentos"]]


def test_pagina_do_celular_tem_o_formulario_de_agendar():
    r = cliente.get("/ligacao")
    assert r.status_code == 200
    assert 'id="agendar"' in r.text and 'type="time"' in r.text and "/ligacao-agendada/opcoes" in r.text
