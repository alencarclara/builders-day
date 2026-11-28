"""Rota pelo GTFS planejado: GTFS sintético mínimo e, se existir, o arquivo real."""
from __future__ import annotations

import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.clients import transito

LAT = -22.85
# uma linha reta leste-oeste; 0,001 grau de longitude ~ 102 m nesta latitude
LONS = [-43.300, -43.295, -43.290, -43.285, -43.280]
SEXTA_7H = datetime(2025, 1, 24, 10, 0, tzinfo=timezone.utc)  # 07:00 no Rio, sexta-feira
SABADO_7H = datetime(2025, 1, 25, 10, 0, tzinfo=timezone.utc)


def _gtfs(tmp_path: Path) -> Path:
    arquivos = {
        "routes.txt": "route_id,route_short_name,route_long_name\nR1,100,Centro - Bairro\n"
                      "R2,SN1,Noturna\n",
        "trips.txt": "route_id,service_id,trip_id\nR1,U,T1\nR2,U,T2\n",
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n"
                     + "".join(f"S{i},Ponto {i},{LAT},{lon}\n" for i, lon in enumerate(LONS)),
        "stop_times.txt": "trip_id,stop_id,stop_sequence\n"
                          + "".join(f"T1,S{i},{i + 1}\n" for i in range(5))
                          + "".join(f"T2,S{i},{i + 1}\n" for i in range(5)),
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday\n"
                        "U,1,1,1,1,1,0,0\n",
        # T1 roda das 5h às 22h a cada 10 min; T2 só de madrugada
        "frequencies.txt": "trip_id,start_time,end_time,headway_secs\n"
                           "T1,05:00:00,22:00:00,600\nT2,00:00:00,04:00:00,1800\n",
    }
    caminho = tmp_path / "gtfs.zip"
    with zipfile.ZipFile(caminho, "w") as z:
        for nome, texto in arquivos.items():
            z.writestr(nome, texto)
    return caminho


@pytest.fixture
def gtfs(tmp_path):
    return transito.Gtfs(_gtfs(tmp_path))


def test_rota_direta_com_duracao_e_origem(gtfs):
    r = transito.rota((LAT, LONS[0]), (LAT, LONS[3]), SEXTA_7H, gtfs=gtfs)
    assert r["origem"] == "historico"
    assert r["linha"] == "100" and r["paradas"] == 3
    assert r["intervalo_min"] == 10
    # caminhada 0 + 3 paradas x 1,3 + metade de 10 min
    assert r["duracao_min"] == pytest.approx(3 * 1.3 + 5, abs=0.1)
    assert "Linha 100" in r["resumo"] and "Ponto 0" in r["resumo"] and "Ponto 3" in r["resumo"]


def test_sentido_contrario_nao_tem_rota(gtfs):
    assert transito.rota((LAT, LONS[3]), (LAT, LONS[0]), SEXTA_7H, gtfs=gtfs) is None


def test_fora_do_tipo_de_dia_nao_tem_rota(gtfs):
    assert transito.rota((LAT, LONS[0]), (LAT, LONS[3]), SABADO_7H, gtfs=gtfs) is None


def test_linha_noturna_so_de_madrugada(gtfs):
    madrugada = datetime(2025, 1, 24, 5, 0, tzinfo=timezone.utc)  # 02:00 no Rio
    r = transito.rota((LAT, LONS[0]), (LAT, LONS[3]), madrugada, gtfs=gtfs)
    assert r["linha"] == "SN1"
    dia = transito.rota((LAT, LONS[0]), (LAT, LONS[3]), SEXTA_7H, gtfs=gtfs)
    assert [a["linha"] for a in dia["alternativas"]] == []


def test_longe_de_qualquer_ponto_nao_tem_rota(gtfs):
    assert transito.rota((-22.0, -43.0), (LAT, LONS[3]), SEXTA_7H, gtfs=gtfs) is None


def test_sem_arquivo_devolve_none(tmp_path):
    assert transito.carregar(tmp_path / "nao_existe.zip") is None


def test_carrega_uma_vez(tmp_path):
    caminho = _gtfs(tmp_path)
    assert transito.carregar(caminho) is transito.carregar(caminho)


REAL = transito.dados_dir() / transito.ARQUIVO


@pytest.mark.skipif(not REAL.exists(), reason="GTFS real ausente")
def test_gtfs_real_felippe_cardoso_ate_zilda_arns():
    r = transito.rota((-22.84261, -43.27896), (-22.8636262, -43.2685351), SEXTA_7H)
    assert r is not None and r["origem"] == "historico"
    assert 5 < r["duracao_min"] < 60


def test_paradas_da_viagem_entre_embarque_e_desembarque(gtfs):
    assert [p.id for p in gtfs.paradas_da_viagem("T1", 2, 4)] == ["S1", "S2", "S3"]
    r = transito.rota((LAT, LONS[0]), (LAT, LONS[3]), SEXTA_7H, gtfs=gtfs)
    assert r["pontos"] == [[LAT, lon] for lon in LONS[:4]]  # embarque, as duas do meio e desembarque
    assert r["opcoes"][0]["linha"] == "100" and r["opcoes"][0]["pontos"] == r["pontos"]
