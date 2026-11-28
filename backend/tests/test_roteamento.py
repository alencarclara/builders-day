"""rota() e localizar() da plataforma: ligados aos clientes, e None em qualquer falha."""
from datetime import datetime, timezone

import pytest

from app.clients import geocodificacao
from app.db import PlataformaSQLite

PERTO = (-22.8648, -43.2686)


class Http:
    def __init__(self, resposta=None, erro=None):
        self.resposta, self.erro, self.chamadas = resposta, erro, []

    def get(self, url, **kw):
        self.chamadas.append(kw)
        if self.erro:
            raise self.erro
        return self

    def raise_for_status(self):
        pass

    def json(self):
        return self.resposta


@pytest.fixture(autouse=True)
def sem_cache_nem_espera(monkeypatch):
    geocodificacao._cache.clear()
    monkeypatch.setattr(geocodificacao, "INTERVALO_S", 0)


def lugar(dlat, nome="Rua Exemplo"):
    return {"lat": str(PERTO[0] + dlat), "lon": str(PERTO[1]), "name": nome,
            "display_name": f"{nome}, Bairro Exemplo, Rio de Janeiro"}


def test_localizar_devolve_ponto_sem_bairro_e_usa_cache():
    http = Http([lugar(0.001)])
    r = geocodificacao.localizar("  rua   exemplo ", PERTO, cliente=http)
    assert r["descricao"] == "Rua Exemplo" and not r["ambiguo"] and r["origem"] == "ao_vivo"
    assert "Bairro" not in r["descricao"]
    assert http.chamadas[0]["params"]["q"] == "rua exemplo" and http.chamadas[0]["params"]["bounded"] == 1
    geocodificacao.localizar("rua exemplo", PERTO, cliente=http)
    assert len(http.chamadas) == 1  # a segunda veio do cache


def test_localizar_marca_ambiguo_quando_ha_dois_lugares_distantes():
    r = geocodificacao.localizar("praça", PERTO, cliente=Http([lugar(0.001, "Praça A"), lugar(0.009, "Praça B")]))
    assert r["ambiguo"] and r["descricao"] == "Praça A"


def test_localizar_devolve_none_sem_resultado_longe_demais_sujo_ou_com_erro():
    assert geocodificacao.localizar("campinho", PERTO, cliente=Http([])) is None
    assert geocodificacao.localizar("outro lugar", PERTO, cliente=Http([lugar(0.5)])) is None  # a 55 km
    assert geocodificacao.localizar("lugar sujo", PERTO, cliente=Http([{"lat": "x"}])) is None
    assert geocodificacao.localizar("fora do ar", PERTO, cliente=Http(erro=TimeoutError())) is None
    assert geocodificacao.localizar("ab", PERTO, cliente=Http(erro=AssertionError("não deveria chamar"))) is None


def test_erro_do_servico_nao_fica_no_cache():
    assert geocodificacao.localizar("rua exemplo", PERTO, cliente=Http(erro=TimeoutError())) is None
    assert geocodificacao.localizar("rua exemplo", PERTO, cliente=Http([lugar(0.001)])) is not None


def test_plataforma_sem_servicos_devolve_none():
    p = PlataformaSQLite()
    assert p.rota(PERTO, PERTO) is None and p.localizar("rua", PERTO) is None


def test_plataforma_repassa_o_relogio_para_a_rota_e_engole_falhas():
    ref = datetime(2025, 1, 24, 10, 0, tzinfo=timezone.utc)
    vistos = []

    def rotas(origem, destino, quando):
        vistos.append(quando)
        return {"duracao_min": 12, "resumo": "Linha 000", "origem": "historico"}

    p = PlataformaSQLite(agora=lambda: ref, rotas=rotas, geocodificador=lambda t, perto: {"lat": 1, "lon": 2})
    assert p.rota(PERTO, PERTO)["duracao_min"] == 12 and vistos == [ref]
    assert p.localizar("rua", PERTO) == {"lat": 1, "lon": 2}

    def quebra(*a):
        raise RuntimeError("fora do ar")

    q = PlataformaSQLite(rotas=quebra, geocodificador=quebra)
    assert q.rota(PERTO, PERTO) is None and q.localizar("rua", PERTO) is None
