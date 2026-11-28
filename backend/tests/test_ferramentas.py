import json

import pytest

from app.contratos import DecisaoVigente, Tiroteio
from app.ferramentas import DEFINICOES, ErroFerramenta, Ferramentas
from tests.fakes import AGORA, cenario

BASE = dict(acoes=["adiar a abertura"], justificativa="tiroteios a menos de 500 m",
            ids_tiroteios=["t1", "t2"], ids_relatos=[], divergencia_da_regra="", reavaliar_em_min=60)


def nova():
    p = cenario()
    return p, Ferramentas(p, "exec-1")


def chamar(f, nome, **entrada):
    texto, _ = f.executar(nome, entrada)
    return json.loads(texto)


def test_esquemas_estritos():
    for d in DEFINICOES:
        s = d["input_schema"]
        assert d["strict"] and s["additionalProperties"] is False
        assert set(s["required"]) == set(s["properties"])


def test_buscar_tiroteios_marca_origem_e_descarta_ruido():
    p, f = nova()
    p.tiroteios += [p.tiroteios[0], Tiroteio("x", AGORA, None, None)]
    r = chamar(f, "buscar_tiroteios", unidade_id="cf-a", raio_m=1000, horas_atras=6)
    assert r["origem"] == "sintetico" and r["total"] == 2 and r["registros_descartados"] == 2


def test_registrar_exige_checar_regra_antes():
    _, f = nova()
    with pytest.raises(ErroFerramenta, match="checar_regra"):
        f.executar("registrar_decisao", dict(unidade_id="cf-a", nivel="alto", **BASE))


def test_alto_fica_pendente():
    p, f = nova()
    assert chamar(f, "checar_regra", unidade_id="cf-a", nivel_proposto="alto")["concorda"]
    r = chamar(f, "registrar_decisao", unidade_id="cf-a", nivel="alto", **BASE)
    assert r["status"] == "pendente_aprovacao"
    d = p.decisoes[0]
    assert d["nivel_regra"] == "alto" and d["regra_id"] == "R2" and d["origem_dados"] == "sintetico"


def test_divergencia_sem_justificativa_e_recusada():
    _, f = nova()
    chamar(f, "checar_regra", unidade_id="cf-a", nivel_proposto="medio")
    with pytest.raises(ErroFerramenta, match="divergencia_da_regra"):
        f.executar("registrar_decisao", dict(unidade_id="cf-a", nivel="medio", **BASE))


def test_divergencia_justificada_e_medio_vale_na_hora():
    p, f = nova()
    chamar(f, "checar_regra", unidade_id="cf-a", nivel_proposto="medio")
    r = chamar(f, "registrar_decisao", unidade_id="cf-a", nivel="medio",
               **{**BASE, "divergencia_da_regra": "há um morro entre o local e a unidade"})
    assert r["status"] == "vigente" and p.decisoes[0]["diverge_da_regra"]


def test_evidencia_inventada_e_recusada():
    _, f = nova()
    chamar(f, "checar_regra", unidade_id="cf-a", nivel_proposto="alto")
    with pytest.raises(ErroFerramenta, match="t999"):
        f.executar("registrar_decisao", dict(unidade_id="cf-a", nivel="alto",
                                             **{**BASE, "ids_tiroteios": ["t999"]}))


def test_reabertura_de_alto_fica_pendente():
    p, f = nova()
    p.vigentes["cf-c"] = DecisaoVigente("d0", "cf-c", "alto", "vigente")
    chamar(f, "checar_regra", unidade_id="cf-c", nivel_proposto="baixo")
    r = chamar(f, "registrar_decisao", unidade_id="cf-c", nivel="baixo",
               **{**BASE, "acoes": [], "ids_tiroteios": [], "justificativa": "sem registros em 6h"})
    assert r["status"] == "pendente_aprovacao" and p.decisoes[0]["reabertura"]


def test_unidade_inexistente_e_parametro_fora_do_limite():
    _, f = nova()
    with pytest.raises(ErroFerramenta, match="não existe"):
        f.executar("ler_relatos", dict(unidade_id="nada", horas_atras=3))
    with pytest.raises(ErroFerramenta, match="raio_m"):
        f.executar("buscar_tiroteios", dict(unidade_id="cf-a", raio_m=99999, horas_atras=3))
