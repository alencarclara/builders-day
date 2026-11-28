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


# ------------------------------------------------------------------ encaminhamento do paciente
def _clinicas_citadas():
    return [u for u in cliente.get("/api/unidades").json()["unidades"] if u["gabarito"]]


def test_encaminhar_vale_para_qualquer_unidade_citada_e_qualquer_hora():
    """Para cada unidade do gabarito, em horários diferentes, o destino é outra unidade da atenção
    primária, fora de alto e crítico naquele horário, e a rota começa na origem e termina no destino."""
    from app.contratos import Unidade
    from app.ferramentas import no_escopo

    for hora in ("06:00", "07:00", "09:30"):
        nivel_agora = {x["unidade_id"]: x["nivel"] for x in
                       cliente.get("/api/risco", params={"dia": "2025-01-24", "hora": hora}).json()["unidades"]}
        for u in _clinicas_citadas():
            r = cliente.get("/api/encaminhar", params={"origem": u["id"], "dia": "2025-01-24", "hora": hora})
            assert r.status_code == 200, (u["id"], hora, r.text)
            c = r.json()
            d = c["destino_unidade"]
            assert d is not None, (u["id"], hora, c.get("motivo"))
            assert d["id"] != u["id"]
            assert no_escopo(Unidade(id=d["id"], nome=d["nome"], lat=d["lat"], lon=d["lon"],
                                     servicos=[], hora_abertura="07:00"))
            assert c["nivel_destino"] in ("baixo", "medio")
            assert nivel_agora[d["id"]] == c["nivel_destino"]
            assert c["geometria"][0] == [u["lon"], u["lat"]]
            assert c["geometria"][-1] == [d["lon"], d["lat"]]
            assert all(x["id"] != d["id"] for x in c["descartadas"])


def test_encaminhar_respeita_o_servico():
    u = _clinicas_citadas()[0]
    c = cliente.get("/api/encaminhar", params={"origem": u["id"], "hora": "07:00", "servico": "pre-natal"}).json()
    por_id = {x["id"]: x for x in cliente.get("/api/unidades").json()["unidades"]}
    assert "pre-natal" in por_id[c["destino_unidade"]["id"]]["servicos"]


def test_encaminhar_unidade_inexistente_da_404_e_hora_invalida_da_422():
    assert cliente.get("/api/encaminhar", params={"origem": "nao-existe"}).status_code == 404
    u = _clinicas_citadas()[0]
    assert cliente.get("/api/encaminhar", params={"origem": u["id"], "hora": "25:99"}).status_code == 422


def test_encaminhar_cobre_toda_a_atencao_primaria():
    """Toda CF e CMS do cadastro tem destino às 07:00; a única exceção é coordenada fora do município,
    e aí a resposta diz que o cadastro está errado em vez de inventar um destino."""
    from app.api.dados import _no_municipio
    from app.contratos import Unidade
    from app.ferramentas import no_escopo

    todas = cliente.get("/api/unidades").json()["unidades"]
    ap = [u for u in todas if no_escopo(Unidade(id=u["id"], nome=u["nome"], lat=u["lat"], lon=u["lon"],
                                                servicos=[], hora_abertura="07:00"))]
    assert len(ap) > 200
    for u in ap:
        c = cliente.get("/api/encaminhar", params={"origem": u["id"], "hora": "07:00"}).json()
        if _no_municipio(u):
            assert c["destino_unidade"] is not None, u["id"]
            assert _no_municipio(c["destino_unidade"])
        else:
            assert c["destino_unidade"] is None and "cadastro" in c["motivo"]


def test_encaminhar_sem_dado_de_tiroteio_nao_indica_destino(monkeypatch):
    """Fogo Cruzado fora do ar não pode virar 'zero tiroteios': sem o dado, não há destino seguro."""
    from app.api import dados

    monkeypatch.setattr(dados, "_tiroteios_do_dia", lambda dia: ([], "indisponivel"))
    u = _clinicas_citadas()[0]
    c = cliente.get("/api/encaminhar", params={"origem": u["id"], "hora": "07:00"}).json()
    assert c["destino_unidade"] is None and "Fogo Cruzado" in c["motivo"]


def test_encaminhar_descarta_linha_perto_de_tiroteio_e_aplica_limite_de_gestante(monkeypatch):
    from app.api import dados
    from app.clients import transito

    u = _clinicas_citadas()[0]
    x = (-23.05, -43.60)  # ponto longe de toda unidade: só a linha 1 passa por ele

    def rota_falsa(origem, destino, quando=None, gtfs=None):
        um = {"linha": "1", "duracao_min": 20, "caminhada_m": 100, "resumo": "linha 1", "origem": "historico",
              "embarque": {"lat": origem[0], "lon": origem[1]}, "desembarque": {"lat": destino[0], "lon": destino[1]},
              "pontos": [list(origem), [x[0] + 0.002, x[1]], list(destino)]}  # ~220 m do tiroteio
        dois = {**um, "linha": "2", "duracao_min": 45, "pontos": [list(origem), list(destino)]}
        return {**um, "opcoes": [um, dois]}

    monkeypatch.setattr(transito, "rota", rota_falsa)
    monkeypatch.setattr(dados, "_tiroteios_do_dia", lambda dia: (
        [{"id": "tx", "quando": "2025-01-24T09:30:00+00:00", "lat": x[0], "lon": x[1]}], "historico"))
    c = cliente.get("/api/encaminhar", params={"origem": u["id"], "hora": "07:00"}).json()
    motivos = [d["motivo"] for d in c["descartadas"]]
    assert any("Linha 1 descartada: passa a 22" in m and "registrado às 06:30" in m for m in motivos), motivos
    assert c["destino_unidade"] is not None and c["linha"] == "2" and c["duracao_min"] == 45
    c = cliente.get("/api/encaminhar", params={"origem": u["id"], "hora": "07:00", "servico": "pre-natal"}).json()
    motivos = [d["motivo"] for d in c["descartadas"]]
    assert any("45 min acima do limite de 30 min para gestante" in m for m in motivos), motivos
    assert c["destino_unidade"] is None and "opcoes" not in c
