from fastapi.testclient import TestClient

from app.main import app

cliente = TestClient(app)


def test_saude_responde_sem_chaves(monkeypatch):
    for var in ("FOGO_CRUZADO_EMAIL", "FOGO_CRUZADO_PASSWORD", "OPENROUTER_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    r = cliente.get("/saude")
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["status"] == "ok"
    assert corpo["relogio"]["modo"] == "ao_vivo"
    assert corpo["servicos"]["fogo_cruzado"] == "sem_chave"
    assert corpo["servicos"]["modelo_agente"] == "sem_chave"


def test_saude_ve_servico_configurado(monkeypatch):
    monkeypatch.setenv("FOGO_CRUZADO_EMAIL", "x")
    monkeypatch.setenv("FOGO_CRUZADO_PASSWORD", "y")
    assert cliente.get("/saude").json()["servicos"]["fogo_cruzado"] == "configurado"


def test_saude_nao_expoe_valores(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "segredo-de-teste")
    assert "segredo-de-teste" not in cliente.get("/saude").text


def test_pagina_inicial_responde():
    assert cliente.get("/").status_code == 200
