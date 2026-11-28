"""Cliente do Fogo Cruzado contra uma API falsa (httpx.MockTransport): sem rede."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.clients import fogo_cruzado as fc
from app.clients.fogo_cruzado import ErroFogoCruzado, FogoCruzado
from app.db import PlataformaSQLite

RJ = "b111ffbe-17b3-4ad0-8f2a-2038745d1d13"
AGORA = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)


def ocorrencia(id_, minutos_atras=30, lat="-22.8500000000", lon="-43.2500000000", policia=False, vitimas=0):
    return {"id": id_, "latitude": lat, "longitude": lon, "policeAction": policia,
            # como a API manda: hora de Brasília com "Z" no fim
            "date": (AGORA - timedelta(minutes=minutos_atras)).astimezone(fc.FUSO_BRASILIA)
                    .strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "victims": [{"situation": "Dead"}] * vitimas}


class ApiFalsa:
    def __init__(self, paginas, falhas=0, token_vencido=False):
        self.paginas, self.falhas, self.token_vencido = paginas, falhas, token_vencido
        self.pedidos = []
        self.logins = 0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.pedidos.append(req)
        caminho = req.url.path.removeprefix("/api/v2")
        if caminho == "/auth/login":
            self.logins += 1
            return httpx.Response(201, json={"data": {"accessToken": f"tok{self.logins}", "expiresIn": 3600}})
        if self.token_vencido and req.headers.get("Authorization") == "Bearer tok1":
            return httpx.Response(401, json={"msg": "expired"})
        if self.falhas:
            self.falhas -= 1
            return httpx.Response(503)
        if caminho == "/states":
            return httpx.Response(200, json={"data": [{"id": "x", "name": "Pernambuco"}, {"id": RJ, "name": "Rio de Janeiro"}]})
        if caminho == "/occurrences":
            pagina = int(req.url.params["page"])
            return httpx.Response(200, json={"data": self.paginas[pagina - 1],
                                             "pageMeta": {"page": pagina, "hasNextPage": pagina < len(self.paginas)}})
        return httpx.Response(404)


def cliente(api):
    return FogoCruzado("time@exemplo.org", "senha", cliente=httpx.Client(transport=httpx.MockTransport(api)),
                       espera_s=0)


def test_login_estado_paginas_e_conversao():
    api = ApiFalsa([[ocorrencia("a", policia=True, vitimas=2)], [ocorrencia("b", 90)]])
    tiros = cliente(api).buscar(AGORA - timedelta(hours=3), AGORA)
    assert [t.id for t in tiros] == ["a", "b"]
    a = tiros[0]
    assert a.acao_policial and a.vitimas == 2 and a.lat == -22.85
    assert a.quando == AGORA - timedelta(minutes=30) and a.quando.tzinfo is not None
    occ = [r for r in api.pedidos if r.url.path.endswith("/occurrences")][0]
    assert occ.url.params["idState"] == RJ and occ.url.params["initialdate"] == "2026-11-28"
    assert occ.headers["Authorization"] == "Bearer tok1"
    assert api.logins == 1


def test_dado_ruidoso_e_descartado_e_a_busca_segue():
    api = ApiFalsa([[ocorrencia("ok"), ocorrencia("ok"), ocorrencia("sem-lat", lat=""),
                     ocorrencia("zero", lat="0", lon="0"), {"id": "sem-data", "latitude": "-22", "longitude": "-43"},
                     {**ocorrencia("hora-ruim"), "date": "ontem"}, ocorrencia("fora-da-janela", minutos_atras=600)]])
    assert [t.id for t in cliente(api).buscar(AGORA - timedelta(hours=3), AGORA)] == ["ok"]


def test_token_vencido_entra_de_novo():
    api = ApiFalsa([[ocorrencia("a")]], token_vencido=True)
    assert len(cliente(api).buscar(AGORA - timedelta(hours=1), AGORA)) == 1
    assert api.logins == 2


def test_erro_passageiro_tenta_de_novo():
    api = ApiFalsa([[ocorrencia("a")]], falhas=2)
    assert len(cliente(api).buscar(AGORA - timedelta(hours=1), AGORA)) == 1


def test_api_fora_vira_erro():
    with pytest.raises(ErroFogoCruzado):
        cliente(ApiFalsa([[]], falhas=99)).buscar(AGORA - timedelta(hours=1), AGORA)


def test_tempo_limite_vira_erro():
    def lento(req):
        raise httpx.ReadTimeout("lento", request=req)
    with pytest.raises(ErroFogoCruzado):
        cliente(lento).buscar(AGORA - timedelta(hours=1), AGORA)


def test_data_com_z_ou_sem_fuso_e_hora_de_brasilia():
    esperado = datetime(2025, 1, 24, 9, 40, tzinfo=timezone.utc)  # 06:40 em Brasília
    assert fc.ler_data("2025-01-24T06:40:00.000Z") == esperado
    assert fc.ler_data("2025-01-24T06:40:00") == esperado
    assert fc.ler_data("2025-01-24T06:40:00-03:00") == esperado


def test_do_ambiente(monkeypatch):
    monkeypatch.delenv("FOGO_CRUZADO_EMAIL", raising=False)
    assert FogoCruzado.do_ambiente() is None
    monkeypatch.setenv("FOGO_CRUZADO_EMAIL", "a")
    monkeypatch.setenv("FOGO_CRUZADO_PASSWORD", "b")
    assert isinstance(FogoCruzado.do_ambiente(), FogoCruzado)


# ------------------------------------------------------------ plataforma + cliente
def test_plataforma_ao_vivo_grava_no_cache_e_cai_para_o_cache():
    api = ApiFalsa([[ocorrencia("a")]])
    s = PlataformaSQLite(":memory:", agora=lambda: AGORA, fogo_cruzado=cliente(api))
    tiros, origem = s.buscar_tiroteios(-22.85, -43.25, 500, AGORA - timedelta(hours=1), AGORA)
    assert origem == "ao_vivo" and [t.id for t in tiros] == ["a"]

    # a API cai depois da janela de dois minutos: a mesma busca sai do cache, marcada como cache
    api.falhas = 99
    s._sincronizado = None
    tiros, origem = s.buscar_tiroteios(-22.85, -43.25, 500, AGORA - timedelta(hours=1), AGORA)
    assert origem == "cache" and [t.id for t in tiros] == ["a"]


def test_plataforma_nao_consulta_de_novo_dentro_de_dois_minutos():
    api = ApiFalsa([[ocorrencia("a")]])
    s = PlataformaSQLite(":memory:", agora=lambda: AGORA, fogo_cruzado=cliente(api))
    for _ in range(3):
        s.buscar_tiroteios(-22.85, -43.25, 500, AGORA - timedelta(hours=1), AGORA)
    assert sum(r.url.path.endswith("/occurrences") for r in api.pedidos) == 1
