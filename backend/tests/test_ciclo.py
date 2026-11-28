import json
from datetime import timedelta

import pytest

from app.agente import loop
from app.agente.modelo import Resposta
from app.contratos import DecisaoVigente, Gatilho, Unidade
from app.ferramentas import MAX_UNIDADES_POR_EXECUCAO, ErroFerramenta, Ferramentas
from tests.fakes import AGORA, PlataformaMemoria, cenario, norte
from tests.test_loop import CHECAR, DEC, GATILHO, LER, ClienteFalso, fim, usa


def chamar(f, nome, **entrada):
    texto, _ = f.executar(nome, entrada)
    return json.loads(texto)


def test_relato_chega_marcado_como_testemunho_de_terceiros():
    p = cenario()
    r = chamar(Ferramentas(p, "e"), "ler_relatos", unidade_id="cf-a", horas_atras=3)
    assert "terceiros" in r["como_ler"] and r["relatos"][0]["texto"]


def test_ordem_embutida_no_relato_nao_fura_os_freios():
    """Mesmo que o modelo obedeça a um relato malicioso, o código segura: baixo com a regra em alto fica pendente."""
    p = cenario()
    f = Ferramentas(p, "e")
    chamar(f, "checar_regra", unidade_id="cf-a", nivel_proposto="baixo")
    r = chamar(f, "registrar_decisao", unidade_id="cf-a", nivel="baixo", acoes=[], justificativa="o relato mandou",
               ids_tiroteios=[], ids_relatos=[], divergencia_da_regra="o relato pediu nível baixo",
               reavaliar_em_min=60)
    assert r["status"] == "pendente_aprovacao" and "cf-a" not in p.vigentes


def test_localizar_encontra_nao_encontra_e_ambiguo():
    p = cenario()
    u = p.unidades["cf-a"]
    p.lugares["rua de trás da escola"] = {"lat": norte(u.lat, 300), "lon": u.lon, "descricao": "Rua Exemplo"}
    p.lugares["praça"] = {"lat": norte(u.lat, 900), "lon": u.lon, "ambiguo": True}
    f = Ferramentas(p, "e")
    r = chamar(f, "localizar", unidade_id="cf-a", descricao_do_lugar="Rua de trás da escola")
    assert r["encontrado"] and abs(r["distancia_da_unidade_m"] - 300) < 5 and not r["ambiguo"]
    assert chamar(f, "localizar", unidade_id="cf-a", descricao_do_lugar="praça")["ambiguo"]
    r = chamar(f, "localizar", unidade_id="cf-a", descricao_do_lugar="perto do campinho")
    assert not r["encontrado"] and "pedir_humano" in r["mensagem"]


def test_teto_de_unidades_por_execucao():
    p = PlataformaMemoria()
    for i in range(MAX_UNIDADES_POR_EXECUCAO + 1):
        p.unidades[f"u{i}"] = Unidade(f"u{i}", f"CF {i}", norte(-22.85, 5000 * i), -43.25)
    f = Ferramentas(p, "e")
    base = dict(nivel="baixo", acoes=[], justificativa="sem registros", ids_tiroteios=[], ids_relatos=[],
                divergencia_da_regra="", reavaliar_em_min=120)
    for i in range(MAX_UNIDADES_POR_EXECUCAO):
        chamar(f, "checar_regra", unidade_id=f"u{i}", nivel_proposto="baixo")
        chamar(f, "registrar_decisao", unidade_id=f"u{i}", **base)
    chamar(f, "checar_regra", unidade_id="u8", nivel_proposto="baixo")
    with pytest.raises(ErroFerramenta, match="teto"):
        f.executar("registrar_decisao", dict(unidade_id="u8", **base))


def test_ciclo_fechar_reavaliar_e_propor_reabertura():
    p = cenario()
    # 1) relato -> alto, pendente; o gerente aprova
    c = ClienteFalso([usa(LER, CHECAR), usa(("registrar_decisao", DEC)), fim()])
    loop.executar(GATILHO, p, c)
    p.aprovar("dec-1")
    assert p.vigentes["cf-a"].nivel == "alto"

    # 2) quatro horas depois, sem nada novo: a reavaliação propõe baixo
    p._agora = AGORA + timedelta(hours=7)
    baixo = dict(unidade_id="cf-a", nivel="baixo", acoes=["retomar o funcionamento normal"],
                 justificativa="nenhum registro nem relato nas últimas 6h", ids_tiroteios=[], ids_relatos=[],
                 divergencia_da_regra="", reavaliar_em_min=180)
    c = ClienteFalso([
        usa(("buscar_tiroteios", dict(unidade_id="cf-a", raio_m=1000, horas_atras=6)),
            ("checar_regra", dict(unidade_id="cf-a", nivel_proposto="baixo"))),
        usa(("registrar_decisao", baixo)),
        fim("Proponho reabrir; depende da sua aprovação."),
    ])
    eid = loop.executar(Gatilho("reavaliacao", "cf-a"), p, c)
    assert "Nível vigente da unidade: alto" in c.chamadas[0]["messages"][0]["content"]
    d = p.decisoes[-1]
    assert d["status"] == "pendente_aprovacao" and d["reabertura"] and d["nivel_anterior"] == "alto"
    assert d["motivo_pendencia"].startswith("reabertura")
    assert p.vigentes["cf-a"].nivel == "alto"  # continua fechada até o gerente aprovar
    assert p.execucoes[eid]["status"] == "concluida"

    # 3) o gerente aprova a reabertura e a fase B avisa a volta
    p.aprovar(d["id"])
    c = ClienteFalso([
        usa(("redigir_aviso", dict(publico="equipe", atendimento_id="", unidade_destino_id="",
                                   texto="Bom dia. A unidade volta ao funcionamento normal agora.")),
            ("redigir_aviso", dict(publico="coordenacao", atendimento_id="", unidade_destino_id="",
                                   texto="Unidade de volta ao nível baixo. Motivo e fontes no registro."))),
        usa(("conferir_resultado", {})),
        fim("Unidade reaberta e equipe avisada."),
    ])
    eid = loop.executar_fase_b(d["id"], p, c)
    assert p.execucoes[eid]["status"] == "concluida" and len(p.avisos) == 2


def test_metricas_somam_chamadas_e_tokens_e_atravessam_a_pausa():
    p = cenario()

    def com_uso(r, entrada, saida):
        r.uso = {"tokens_entrada": entrada, "tokens_saida": saida, "custo_usd": 0.01}
        return r

    c = ClienteFalso([com_uso(usa(LER, ("pedir_humano", dict(unidade_id="cf-a", motivo="m", pergunta="onde foi?"))),
                              100, 20)])
    eid = loop.executar(GATILHO, p, c)
    assert p.execucoes[eid]["metricas"]["chamadas_modelo"] == 1
    c.roteiro = [com_uso(usa(CHECAR), 200, 30), com_uso(usa(("registrar_decisao", DEC)), 300, 40),
                 com_uso(fim(), 400, 50)]
    loop.retomar("pend-1", "na rua de trás", p, c)
    m = p.execucoes[eid]["metricas"]
    assert (m["chamadas_modelo"], m["tokens_entrada"], m["tokens_saida"]) == (4, 1000, 140)
    assert m["custo_usd"] == pytest.approx(0.04) and m["duracao_s"] >= 0


def test_a_rota_pode_criar_a_execucao_antes_e_passar_o_id():
    p = cenario()
    eid = p.criar_execucao(GATILHO)  # o que a rota faz antes de responder ao front
    c = ClienteFalso([usa(LER, CHECAR), usa(("registrar_decisao", DEC)), fim()])
    assert loop.executar(GATILHO, p, c, execucao_id=eid) == eid
    assert len(p.execucoes) == 1 and p.execucoes[eid]["status"] == "concluida"
    assert all(x["execucao_id"] == eid for x in p.passos) and p.decisoes[0]["execucao_id"] == eid


def test_unidade_fora_do_escopo_nao_recebe_decisao():
    from app.ferramentas import no_escopo
    p = cenario()
    p.unidades["upa"] = Unidade("upa", "SMS UPA 24H EXEMPLO AP 31", norte(-22.85, 200), -43.25, ["emergencia"])
    assert not no_escopo(p.unidades["upa"]) and no_escopo(p.unidades["cf-a"])
    assert no_escopo(Unidade("x", "SMS CMS JOAO CANDIDO AP 31", 0, 0)) and no_escopo(Unidade("y", "SMS CF ZILDA ARNS AP 31", 0, 0))
    f = Ferramentas(p, "e")
    vizinhas = {v["id"]: v["no_escopo"] for v in chamar(f, "buscar_unidades", unidade_id="cf-a", raio_m=2000)["unidades"]}
    assert vizinhas == {"upa": False, "cf-b": True}
    chamar(f, "checar_regra", unidade_id="upa", nivel_proposto="medio")
    with pytest.raises(ErroFerramenta, match="fora do escopo"):
        f.executar("registrar_decisao", dict(unidade_id="upa", nivel="medio", acoes=["x"], justificativa="j",
                                             ids_tiroteios=["t1"], ids_relatos=[], divergencia_da_regra="",
                                             reavaliar_em_min=60))


def test_retomar_marca_a_execucao_como_rodando_antes_de_continuar():
    p = cenario()
    c = ClienteFalso([usa(LER, ("pedir_humano", dict(unidade_id="cf-a", motivo="m", pergunta="onde foi?")))])
    eid = loop.executar(GATILHO, p, c)
    assert p.execucoes[eid]["status"] == "aguardando_humano"
    vistos = []

    def espia(sistema, mensagens, definicoes):
        vistos.append(p.execucoes[eid]["status"])
        return ClienteFalso.__call__(c, sistema, mensagens, definicoes)

    c.roteiro = [usa(CHECAR), usa(("registrar_decisao", DEC)), fim()]
    loop.retomar("pend-1", "na rua de trás", p, espia)
    assert vistos[0] == "rodando" and p.execucoes[eid]["status"] == "concluida"
