from datetime import timedelta

from app.contratos import Relato, Tiroteio, Unidade
from app.regra.guarda import avaliar, distancia_m
from tests.fakes import AGORA, norte

LAT, LON = -22.85, -43.25
U = Unidade("u", "CF teste", LAT, LON)


def tiro(id, metros, min_atras, policial=False, vitimas=0):
    return Tiroteio(id, AGORA - timedelta(minutes=min_atras), norte(LAT, metros), LON, policial, vitimas)


def test_distancia():
    assert abs(distancia_m(LAT, LON, norte(LAT, 500), LON) - 500) < 5


def test_baixo_sem_nada():
    assert avaliar(U, [], [], AGORA).nivel == "baixo"


def test_critico_acao_policial_perto_e_recente():
    r = avaliar(U, [tiro("t", 250, 60, policial=True)], [], AGORA)
    assert (r.nivel, r.regra_id) == ("critico", "G1a")


def test_acao_policial_fora_do_raio_critico_vira_alto():
    assert avaliar(U, [tiro("t", 450, 60, policial=True)], [], AGORA).nivel == "alto"


def test_critico_vitima():
    r = avaliar(U, [tiro("t", 480, 100, vitimas=1)], [], AGORA)
    assert (r.nivel, r.regra_id) == ("critico", "G1b")


def test_alto_3h_antes_da_abertura():
    # AGORA = 06:40; abertura 07:00; a janela começa às 04:00. Tiroteio às 04:10 conta.
    assert avaliar(U, [tiro("t", 400, 150)], [], AGORA).nivel == "alto"


def test_alto_depois_da_abertura_usa_ultimas_3h():
    tarde = AGORA + timedelta(hours=8)  # 14:40
    velho = Tiroteio("t", AGORA - timedelta(minutes=60), norte(LAT, 400), LON)  # 05:40
    assert avaliar(U, [velho], [], tarde).nivel == "baixo"
    recente = Tiroteio("t2", tarde - timedelta(minutes=30), norte(LAT, 400), LON)
    assert avaliar(U, [recente], [], tarde).nivel == "alto"


def test_medio_tiroteio_ate_1km_em_6h():
    r = avaliar(U, [tiro("t", 900, 300)], [], AGORA)
    assert (r.nivel, r.regra_id) == ("medio", "G3a")


def test_medio_so_relato():
    rel = Relato("r", "u", "tiros", AGORA - timedelta(minutes=10))
    r = avaliar(U, [], [rel], AGORA)
    assert (r.nivel, r.regra_id) == ("medio", "G3b")


def test_relato_de_outra_unidade_nao_conta():
    assert avaliar(U, [], [Relato("r", "outra", "tiros", AGORA)], AGORA).nivel == "baixo"


def test_dado_ruidoso_duplicado_futuro_sem_coordenada():
    futuro = Tiroteio("f", AGORA + timedelta(minutes=5), norte(LAT, 100), LON, True)
    sem_coord = Tiroteio("s", AGORA, None, None, True)
    dup = [tiro("t", 950, 30), tiro("t", 950, 30)]
    r = avaliar(U, [futuro, sem_coord, *dup], [], AGORA)
    assert r.nivel == "medio" and len(r.evidencias) == 1
