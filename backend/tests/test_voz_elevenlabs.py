"""Voz da ligação pelo ElevenLabs: síntese, cache de áudio, rota do MP3, TwiML com <Play> e página simulada.

Nenhum teste chama o ElevenLabs: o cliente HTTP é falso ou a síntese é trocada por monkeypatch.
"""
import httpx
import pytest
from fastapi.testclient import TestClient

from app import servicos
from app.agente import ligacao
from app.clients import telefonia_twilio as tel
from app.clients import voz_elevenlabs as voz
from app.main import app
from tests.fakes import decisao_vigente
from tests.test_contrato import sqlite_do_cenario
from tests.test_loop import ClienteFalso, usa

cliente = TestClient(app)
MP3 = b"ID3\x04\x00fake-mp3"


def fala(texto):
    from app.agente.modelo import Resposta
    return Resposta("end_turn", [{"type": "text", "text": texto}])


@pytest.fixture(autouse=True)
def sem_chave(monkeypatch):
    """A chave pode estar no ambiente de quem roda os testes: nenhum teste deve gastar crédito."""
    for v in ("ELEVENLABS_API_KEY", "ELEVENLABS_VOICE_ID", "ELEVENLABS_MODELO"):
        monkeypatch.delenv(v, raising=False)
    voz.limpar()
    yield
    voz.limpar()


class Http:
    def __init__(self, status=200, corpo=MP3, erro=None):
        self.status, self.corpo, self.erro, self.pedidos = status, corpo, erro, []

    def post(self, url, **kw):
        self.pedidos.append((url, kw))
        if self.erro:
            raise self.erro
        return httpx.Response(self.status, content=self.corpo)


# ------------------------------------------------------------------ cliente
def test_sem_chave_nao_sintetiza_nem_chama_a_rede(monkeypatch):
    h = Http()
    assert not voz.configurado() and voz.sintetizar("Olá", cliente=h) is None and not h.pedidos


def test_sintetiza_mp3_com_a_voz_e_o_modelo_e_nao_vaza_a_chave(monkeypatch, caplog):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "chave-secreta")
    h = Http()
    assert voz.configurado() and voz.sintetizar("Olá, aqui é da Clínica.", cliente=h) == MP3
    url, kw = h.pedidos[0]
    assert url.endswith(f"/v1/text-to-speech/{voz.VOZ_PADRAO}")
    assert kw["headers"]["xi-api-key"] == "chave-secreta" and kw["params"]["output_format"].startswith("mp3_")
    assert kw["json"]["text"] == "Olá, aqui é da Clínica." and kw["json"]["model_id"] == voz.MODELO_PADRAO
    assert kw["timeout"] <= 5

    for ruim in (Http(status=401, corpo=b'{"detail":"x"}'), Http(corpo=b""),
                 Http(erro=httpx.ReadTimeout("demorou")), Http(erro=RuntimeError("qualquer"))):
        assert voz.sintetizar("Olá", cliente=ruim) is None  # nunca levanta
    assert "chave-secreta" not in caplog.text


def test_texto_longo_ou_vazio_e_recusado(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    h = Http()
    assert voz.sintetizar("x" * (voz.MAX_CARACTERES + 1), cliente=h) is None
    assert voz.sintetizar("   ", cliente=h) is None and not h.pedidos


def test_cache_guarda_por_id_aleatorio_e_tem_limite():
    a, b = voz.guardar(b"1"), voz.guardar(b"1")
    assert a != b and len(a) >= 16 and voz.obter(a) == b"1"
    for _ in range(voz.MAX_AUDIOS):
        voz.guardar(b"x")
    assert voz.obter(a) is None and voz.obter("nao-existe") is None


# ------------------------------------------------------------------ TwiML
def test_twiml_toca_o_audio_quando_existe_e_diz_quando_nao():
    x = tel.twiml_falar_e_ouvir("Olá", "https://ex.org/voz/a/fala", "https://ex.org/voz/audio/abc.mp3")
    assert "<Gather" in x and "<Play>https://ex.org/voz/audio/abc.mp3</Play>" in x and "<Say" not in x
    assert "<Say" in tel.twiml_falar_e_ouvir("Olá", "https://ex.org/voz/a/fala") and "<Play>" not in tel.twiml_falar_e_ouvir(
        "Olá", "https://ex.org/voz/a/fala")
    assert "<Play>u</Play><Hangup/>" in tel.twiml_falar_e_desligar("Até logo.", "u")
    assert "<Play>u</Play>" in tel.twiml_esperar("https://ex.org/c", "u")


# ------------------------------------------------------------------ rotas
@pytest.fixture
def mundo(monkeypatch):
    from app import limites
    limites.limitador = limites.Limitador(40, 10)
    for v in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM", "RAILWAY_PUBLIC_DOMAIN"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("BASE_URL", "https://exemplo.org")
    p = sqlite_do_cenario()
    falso = ClienteFalso([])
    servicos.configurar(p, chamar=falso, fundo=lambda t: t())
    decisao_vigente(p, "cf-a", "alto")
    yield p, falso
    servicos.configurar(None)


class ExecutorNaHora:
    """Roda a tarefa na hora: nada fica em segundo plano depois do teste (quando a chave real volta ao ambiente)."""

    def submit(self, fn, *a):
        from concurrent.futures import Future
        f = Future()
        try:
            f.set_result(fn(*a))
        except Exception as e:
            f.set_exception(e)
        return f


@pytest.fixture(autouse=True)
def executor_na_hora(monkeypatch):
    from app.api import ligacao as api
    monkeypatch.setattr(api, "_executor", ExecutorNaHora())


@pytest.fixture
def com_voz(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    ditos = []

    def falso(texto, **kw):
        ditos.append(texto)
        return MP3 + texto.encode()

    monkeypatch.setattr(voz, "sintetizar", falso)
    return ditos


def _abrir(falso):
    falso.roteiro = [fala("Olá, aqui é a assistente virtual da unidade.")]
    r = cliente.post("/atendimentos/a1/ligacao", json={})
    assert r.status_code == 201
    return r.json()


def test_rota_do_audio_serve_mp3_e_404_sem_id():
    aid = voz.guardar(MP3)
    r = cliente.get(f"/voz/audio/{aid}.mp3")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content == MP3
    assert cliente.get("/voz/audio/nao-existe.mp3").status_code == 404


def test_telefone_toca_a_voz_do_elevenlabs_sintetizada_antes_do_webhook(mundo, com_voz):
    p, falso = mundo
    j = _abrir(falso)
    lid = j["ligacao_id"]
    assert com_voz[0].startswith("Olá, aqui é")  # sintetizada ao abrir a ligação
    assert j["audio_url"].startswith("https://exemplo.org/voz/audio/")
    assert tel.ESPERE in com_voz and ligacao.FALA_DE_CONTINGENCIA in com_voz  # frases fixas, uma vez
    assert voz.fixo_pronto(tel.ESPERE) and "<Play>https://exemplo.org/voz/audio/" in cliente.post(
        "/voz/nao-existe/continua").text  # sem tarefa: contingência com a voz pronta

    r = cliente.post(f"/voz/{lid}/inicio")
    assert "<Play>https://exemplo.org/voz/audio/" in r.text and "<Say" not in r.text and "<Gather" in r.text
    audio = cliente.get(r.text.split("<Play>https://exemplo.org")[1].split("</Play>")[0])
    assert audio.headers["content-type"] == "audio/mpeg" and audio.content.endswith("unidade.".encode())

    falso.roteiro = [fala("Você prefere remarcar?")]
    r = cliente.post(f"/voz/{lid}/fala", data={"SpeechResult": "sou eu"})
    assert "<Play>https://exemplo.org/voz/audio/" in r.text and "<Say" not in r.text
    assert "Você prefere remarcar?" in com_voz


def test_telefone_volta_ao_say_sem_chave_ou_com_falha_da_sintese(mundo, monkeypatch):
    p, falso = mundo
    lid = _abrir(falso)["ligacao_id"]
    r = cliente.post(f"/voz/{lid}/inicio")
    assert "<Say" in r.text and "<Play>" not in r.text  # sem chave: hoje

    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    monkeypatch.setattr(voz, "sintetizar", lambda texto, **kw: None)  # síntese falhou
    falso.roteiro = [fala("Você prefere remarcar?")]
    r = cliente.post(f"/voz/{lid}/fala", data={"SpeechResult": "sou eu"})
    assert "<Say" in r.text and "Você prefere remarcar?" in r.text and "<Play>" not in r.text


def test_pagina_simulada_recebe_audio_url_so_com_a_voz_configurada(mundo, monkeypatch):
    p, falso = mundo
    j = _abrir(falso)
    lid = j["ligacao_id"]
    assert "audio_url" not in j
    falso.roteiro = [fala("Você prefere remarcar?")]
    r = cliente.post(f"/ligacao/{lid}/fala", json={"texto": "sou eu"}).json()
    assert r["fala"] == "Você prefere remarcar?" and "audio_url" not in r
    assert "audio_url" not in cliente.get(f"/ligacao/{lid}/estado").json()

    ditos = []
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    monkeypatch.setattr(voz, "sintetizar", lambda texto, **kw: ditos.append(texto) or MP3)
    falso.roteiro = [fala("Tenho horário amanhã.")]
    r = cliente.post(f"/ligacao/{lid}/fala", json={"texto": "quero remarcar"}).json()
    assert r["audio_url"].startswith("https://exemplo.org/voz/audio/") and ditos == ["Tenho horário amanhã."]
    e = cliente.get(f"/ligacao/{lid}/estado").json()
    assert e["audio_url"] == r["audio_url"] and len(ditos) == 1  # o estado reaproveita, não sintetiza de novo

    pagina = cliente.get(f"/ligacao/{lid}").text
    assert "new Audio(" in pagina and "speechSynthesis" in pagina and "Ouvir" in pagina and "Ligação simulada" in pagina


def test_saude_mostra_a_voz(monkeypatch):
    assert cliente.get("/saude").json()["servicos"]["voz_elevenlabs"] == "sem_chave"
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    assert cliente.get("/saude").json()["servicos"]["voz_elevenlabs"] == "configurado"
