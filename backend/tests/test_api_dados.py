from fastapi.testclient import TestClient

from app.main import app

cliente = TestClient(app)


def test_unidades_vem_do_cnes_com_origem_e_sem_bairro():
    r = cliente.get("/api/unidades")
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["origem"] == "historico"
    assert len(corpo["unidades"]) > 400
    u = corpo["unidades"][0]
    assert {"id", "nome", "tipo", "lat", "lon", "servicos"} <= set(u)
    assert "bairro" not in u
    citadas = [x for x in corpo["unidades"] if x["gabarito"]]
    assert len(citadas) == 6


def test_tiroteios_do_dia_historico_sem_bairro():
    r = cliente.get("/api/tiroteios", params={"dia": "2025-01-24"})
    corpo = r.json()
    assert r.status_code == 200
    assert corpo["origem"] == "historico"
    assert len(corpo["tiroteios"]) == 18
    assert all("bairro" not in t for t in corpo["tiroteios"])
    assert corpo["tiroteios"][0]["quando"].endswith("+00:00")


def test_tiroteios_dia_sem_dado_vem_vazio_com_origem():
    corpo = cliente.get("/api/tiroteios", params={"dia": "2024-01-01"}).json()
    assert corpo["tiroteios"] == [] and corpo["origem"]


def test_dia_invalido_da_422():
    assert cliente.get("/api/tiroteios", params={"dia": "ontem"}).status_code == 422


def test_agenda_ficticia_e_deterministica():
    a = cliente.get("/api/agenda", params={"dia": "2025-01-24"}).json()
    b = cliente.get("/api/agenda", params={"dia": "2025-01-24"}).json()
    assert a == b
    assert a["origem"] == "sintetico"
    itens = a["agenda"]
    assert len(itens) >= 6 * 3
    assert all(i["paciente"].startswith("Paciente ") for i in itens)
    assert {i["tipo"] for i in itens} <= {"visita", "consulta"}
    assert "6524486" in {i["unidade_id"] for i in itens}


def test_risco_por_unidade_no_horario():
    cedo = cliente.get("/api/risco", params={"dia": "2025-01-24", "hora": "03:00"}).json()
    assert all(u["nivel"] == "baixo" for u in cedo["unidades"])
    depois = cliente.get("/api/risco", params={"dia": "2025-01-24", "hora": "06:40"}).json()
    assert depois["origem"] == "historico"
    niveis = {u["unidade_id"]: u["nivel"] for u in depois["unidades"]}
    assert any(n != "baixo" for n in niveis.values())
    assert set(niveis.values()) <= {"baixo", "medio", "alto", "critico"}


def test_risco_hora_invalida_da_422():
    assert cliente.get("/api/risco", params={"hora": "25h"}).status_code == 422


def test_rota_unidade_inexistente_da_404():
    assert cliente.get("/api/rota", params={"origem": "x", "destino": "y"}).status_code == 404


def test_rota_sem_gtfs_cai_para_linha_reta(monkeypatch):
    from app.clients import transito
    monkeypatch.setattr(transito, "rota", lambda *a, **k: None)
    corpo = cliente.get("/api/rota", params={"origem": "6524486", "destino": "9107835"}).json()
    assert corpo["origem"] == "simulado"
    assert len(corpo["geometria"]) == 2
    assert corpo["destino_unidade"]["id"] == "9107835"


def test_rota_com_linha_inclui_pontos(monkeypatch):
    from app.clients import transito
    falsa = {"duracao_min": 20.0, "resumo": "Linha 1", "origem": "historico", "linha": "1",
             "embarque": {"id": "a", "nome": "A", "lat": -22.86, "lon": -43.27},
             "desembarque": {"id": "b", "nome": "B", "lat": -22.855, "lon": -43.265}}
    monkeypatch.setattr(transito, "rota", lambda *a, **k: falsa)
    corpo = cliente.get("/api/rota", params={"origem": "6524486", "destino": "9107835"}).json()
    assert corpo["linha"] == "1" and corpo["origem"] == "historico"
    assert len(corpo["geometria"]) == 4
