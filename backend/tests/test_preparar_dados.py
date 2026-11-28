"""scripts/preparar_dados.py e os arquivos que ele gera em data/."""
from __future__ import annotations

import csv
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
SCRIPT = RAIZ / "scripts" / "preparar_dados.py"
DADOS = RAIZ / "data"

pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="scripts/ fora da imagem")


@pytest.fixture(scope="module")
def prep():
    spec = importlib.util.spec_from_file_location("preparar_dados", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_tiroteio_vira_utc(prep):
    t = prep.tiroteio_utc({"id": "x", "when": "2025-01-24T04:30:00-03:00", "lat": -22.8,
                           "lon": -43.2, "police_action": True, "victims": 2})
    assert datetime.fromisoformat(t["quando"]) == datetime(2025, 1, 24, 7, 30, tzinfo=timezone.utc)
    assert t["acao_policial"] is True and t["vitimas"] == 2 and t["origem"] == "historico"


def test_tiroteio_sem_fuso_e_recusado(prep):
    with pytest.raises(ValueError):
        prep.tiroteio_utc({"id": "x", "when": "2025-01-24T04:30:00", "lat": 0, "lon": 0})


def test_unidades_com_padroes_e_sem_duplicata(prep):
    brutas = [
        {"cnes": "123", "nome": "CF A", "tipo": "Centro de saúde / Clínica da Família",
         "lat": -22.8, "lon": -43.2},
        {"cnes": "0000123", "nome": "CF A dup", "tipo": "Policlínica", "lat": 0, "lon": 0},
        {"cnes": "9", "nome": "UPA", "tipo": "UPA / pronto atendimento", "lat": -22.9, "lon": -43.3},
    ]
    linhas = prep.linhas_unidades(brutas)
    assert [l["id"] for l in linhas] == ["0000009", "0000123"]
    cf = linhas[1]
    assert cf["hora_abertura"] == "07:00"
    assert "pre-natal" in cf["servicos"].split(";")


def test_script_gera_os_arquivos(prep, tmp_path):
    assert prep.main(["--saida", str(tmp_path)]) == 0
    for nome in ("unidades.csv", "tiroteios_2025-01-24.json", "gabarito_2025-01-24.csv"):
        assert (tmp_path / nome).exists()


def test_dados_versionados_sao_coerentes():
    with open(DADOS / "unidades.csv", encoding="utf-8") as f:
        unidades = {r["id"]: r for r in csv.DictReader(f)}
    assert len(unidades) > 400 and all(len(i) == 7 for i in unidades)
    with open(DADOS / "gabarito_2025-01-24.csv", encoding="utf-8") as f:
        gabarito = list(csv.DictReader(f))
    assert len(gabarito) == 6
    assert all(g["unidade_id"] in unidades for g in gabarito)
    assert {g["nivel_esperado"] for g in gabarito} == {"alto", "medio"}
    tiroteios = json.loads((DADOS / "tiroteios_2025-01-24.json").read_text(encoding="utf-8"))
    assert len(tiroteios) == 18
    for t in tiroteios:
        q = datetime.fromisoformat(t["quando"])
        assert q.utcoffset().total_seconds() == 0
        assert q.date().isoformat() in ("2025-01-24", "2025-01-25")
