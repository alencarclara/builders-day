import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("gerar_agenda", Path(__file__).resolve().parents[2] / "scripts" / "gerar_agenda.py")
gerar_agenda = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gerar_agenda)


def test_agenda_e_reprodutivel_e_sem_dado_pessoal():
    unidades = [{"id": "1", "lat": "-22.85", "lon": "-43.25"}, {"id": "2", "lat": "-22.86", "lon": "-43.26"}]
    a, b = gerar_agenda.gerar(unidades), gerar_agenda.gerar(unidades)
    assert a == b and len(a) == 2 * gerar_agenda.POR_UNIDADE
    assert all(x["paciente"].startswith("Paciente ") for x in a)
    assert {x["tipo"] for x in a} == {"visita", "consulta"}
    assert all(x["microarea"] for x in a if x["tipo"] == "visita")
