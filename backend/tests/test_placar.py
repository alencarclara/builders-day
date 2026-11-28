"""Placar da Validação com dado sintético pequeno, e com os arquivos de data/ se existirem."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.contratos import Tiroteio, Unidade
from app.regra import placar as pl

# 0,001 grau de latitude ~ 111 m
CITADA = Unidade("0000001", "SMS CF CITADA", -22.850, -43.270)
CITADA_MEDIO = Unidade("0000002", "SMS CF OUTRA", -22.870, -43.270)
VIZINHA = Unidade("0000003", "SMS CF VIZINHA", -22.860, -43.270)   # ~1,1 km das citadas
LONGE = Unidade("0000004", "SMS CF LONGE", -22.990, -43.270)       # ~13 km: fora do controle
HOSPITAL = Unidade("0000005", "HOSPITAL PERTO", -22.851, -43.270)  # não é clínica
UNIDADES = [CITADA, CITADA_MEDIO, VIZINHA, LONGE, HOSPITAL]

GABARITO = [
    {"unidade_id": "0000001", "nome": "CF Citada", "acao_observada": "adiou a abertura",
     "nivel_esperado": "alto", "fonte": "teste"},
    {"unidade_id": "0000002", "nome": "CF Outra", "acao_observada": "suspendeu visitas",
     "nivel_esperado": "medio", "fonte": "teste"},
]
# 05:00 no Rio, sem ação policial e sem vítima, a ~100 m da citada: alto (G2) na abertura das 7h
TIROTEIOS = [Tiroteio("t1", datetime(2025, 1, 24, 8, 0, tzinfo=timezone.utc), -22.8509, -43.270)]


def test_placar_conta_acertos_e_controle():
    p = pl.placar(UNIDADES, TIROTEIOS, GABARITO)
    por_id = {l["unidade_id"]: l for l in p["unidades"]}
    assert por_id["0000001"]["nivel_regra"] == "alto" and por_id["0000001"]["acertou"]
    # a 2,2 km do tiroteio: baixo, esperado médio -> erro de um nível para baixo
    assert por_id["0000002"]["nivel_regra"] == "baixo" and por_id["0000002"]["erro_niveis"] == -1
    assert por_id["0000003"]["controle"] is True
    assert "0000004" not in por_id and "0000005" not in por_id
    assert (p["citadas_acerto_exato"], p["citadas_ate_um_nivel"], p["citadas_total"]) == (1, 2, 2)
    assert p["origem"] == "historico"


def test_avalia_no_horario_de_abertura_local():
    p = pl.placar(UNIDADES, TIROTEIOS, GABARITO)
    assert p["unidades"][0]["avaliado_em"] == "2025-01-24T10:00:00+00:00"  # 07:00 no Rio


def test_horario_unico_ignora_tiroteio_futuro():
    cedo = datetime(2025, 1, 24, 7, 0, tzinfo=timezone.utc)  # antes do tiroteio
    p = pl.placar(UNIDADES, TIROTEIOS, GABARITO, horario=cedo)
    assert all(l["nivel_regra"] == "baixo" for l in p["unidades"])
    assert p["unidades"][0]["tiroteio_mais_perto_m"] is None


def test_controle_pelo_tipo_cnes():
    tipos = {u.id: pl.TIPO_CLINICA for u in UNIDADES}
    tipos["0000003"] = "Hospital geral"
    p = pl.placar(UNIDADES, TIROTEIOS, GABARITO, tipos=tipos)
    assert all(not l["controle"] for l in p["unidades"] if l["unidade_id"] == "0000003")
    assert p["controle_total"] == 1  # só o HOSPITAL PERTO, marcado como clínica no teste


def test_unidade_do_gabarito_fora_do_cadastro():
    p = pl.placar([CITADA], TIROTEIOS, GABARITO)
    assert p["faltando_no_cadastro"] == ["0000002"]


@pytest.mark.skipif(not (pl.dados_dir() / "gabarito_2025-01-24.csv").exists(),
                    reason="dados de data/ ausentes")
def test_placar_do_dia_com_dados_reais():
    p = pl.placar_do_dia()
    assert p["citadas_total"] == 6 and p["controle_total"] > 0
    assert p["faltando_no_cadastro"] == []
