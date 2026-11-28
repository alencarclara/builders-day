from datetime import datetime, timedelta, timezone

import pytest

from app import relogio


@pytest.fixture(autouse=True)
def _ao_vivo():
    relogio.voltar_ao_vivo()
    yield
    relogio.voltar_ao_vivo()


def test_ao_vivo_e_utc_e_perto_da_hora_real():
    agora = relogio.agora()
    assert agora.tzinfo is not None and agora.utcoffset() == timedelta(0)
    assert abs((datetime.now(timezone.utc) - agora).total_seconds()) < 2
    assert relogio.modo() == "ao_vivo"


def test_simulado_parte_do_inicio_e_anda_mais_rapido(monkeypatch):
    real = [1000.0]
    monkeypatch.setattr(relogio.time, "monotonic", lambda: real[0])
    inicio = datetime(2025, 1, 24, 6, 0, tzinfo=relogio.FUSO_LOCAL)
    relogio.simular(inicio, velocidade=60)
    assert relogio.agora() == inicio
    real[0] += 10  # 10 s reais = 10 min simulados
    assert relogio.agora() == inicio + timedelta(minutes=10)
    assert relogio.modo() == "simulado"
    assert relogio.agora().utcoffset() == timedelta(0)


def test_voltar_ao_vivo():
    relogio.simular(datetime(2025, 1, 24, tzinfo=timezone.utc))
    relogio.voltar_ao_vivo()
    assert relogio.agora().year >= 2026


def test_rejeita_hora_sem_fuso_e_velocidade_invalida():
    with pytest.raises(ValueError):
        relogio.simular(datetime(2025, 1, 24))
    with pytest.raises(ValueError):
        relogio.simular(datetime(2025, 1, 24, tzinfo=timezone.utc), velocidade=0)


def test_local_e_horario_de_brasilia():
    assert relogio.local(datetime(2025, 1, 24, 9, 0, tzinfo=timezone.utc)).hour == 6
