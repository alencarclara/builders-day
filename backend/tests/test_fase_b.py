import json

import pytest

from app.agente import loop
from app.agente.modelo import Resposta
from app.ferramentas import ErroFerramenta
from app.ferramentas.fase_b import DEFINICOES_B, FerramentasB
from tests.fakes import cenario, decisao_vigente
from tests.test_loop import ClienteFalso, fim, usa

EQUIPE = "Bom dia. Por avaliação de risco, a abertura de hoje está adiada. Nova avaliação às 07:40."
COORD = "Unidade em nível alto desde 06:40. Próxima avaliação às 07:40. Motivo e fontes no registro."


def nova(nivel="alto"):
    p = cenario()
    did = decisao_vigente(p, "cf-a", nivel)
    return p, FerramentasB(p, "exec-b", p.obter_decisao(did))


def chamar(f, nome, **entrada):
    texto, _ = f.executar(nome, entrada)
    return json.loads(texto)


def aviso(f, publico, texto, atendimento_id="", destino=""):
    return chamar(f, "redigir_aviso", publico=publico, atendimento_id=atendimento_id,
                  unidade_destino_id=destino, texto=texto)


def test_esquemas_estritos():
    for d in DEFINICOES_B:
        s = d["input_schema"]
        assert d["strict"] and s["additionalProperties"] is False
        assert set(s["required"]) == set(s["properties"])


def test_agenda_marca_afetados_conforme_o_nivel():
    _, f = nova("alto")
    assert all(a["afetado_pelo_nivel_atual"] for a in chamar(f, "agenda_do_dia")["atendimentos"])
    _, f = nova("medio")
    afetados = [a["id"] for a in chamar(f, "agenda_do_dia")["atendimentos"] if a["afetado_pelo_nivel_atual"]]
    assert sorted(afetados) == ["a4", "a5"]  # só as visitas domiciliares


def test_unidades_abertas_exclui_fechada_e_com_tiroteio_perto():
    _, f = nova("alto")
    # cf-b tem os mesmos tiroteios a menos de 500 m; só cf-c pode receber
    assert [u["id"] for u in chamar(f, "unidades_abertas", servico="pre-natal")["unidades"]] == ["cf-c"]


def test_melhor_clinica_com_rota_e_reserva_em_linha_reta():
    p, f = nova("alto")
    r = chamar(f, "melhor_clinica_e_rota", atendimento_id="a1")
    assert r["rota_disponivel"] and r["opcoes"][0]["unidade_id"] == "cf-c" and r["opcoes"][0]["duracao_min"]
    p.rotas_disponiveis = False
    r = chamar(f, "melhor_clinica_e_rota", atendimento_id="a1")
    assert not r["rota_disponivel"] and "linha reta" in r["opcoes"][0]["origem_rota"]


def test_remarcar_em_medio_so_aceita_visita():
    p, f = nova("medio")
    with pytest.raises(ErroFerramenta, match="não é afetado"):
        f.executar("remarcar_visitas", dict(atendimento_ids=["a1"], motivo="por segurança"))
    assert chamar(f, "remarcar_visitas", atendimento_ids=["a4", "a5"], motivo="por segurança")["remarcados"] == ["a4", "a5"]
    assert {a.id: a.status for a in p.agenda}["a4"] == "remarcado"


def test_aviso_a_equipe_exige_reavaliacao_agendada_e_o_horario_no_texto():
    _, f = nova("alto")
    with pytest.raises(ErroFerramenta, match="Agende a reavaliação"):
        aviso(f, "equipe", EQUIPE)
    chamar(f, "agendar_reavaliacao", em_minutos=60)  # 07:40
    with pytest.raises(ErroFerramenta, match="07:40"):
        aviso(f, "equipe", "Bom dia. A abertura de hoje está adiada por avaliação de risco.")
    assert aviso(f, "equipe", EQUIPE)["aviso_id"]


def test_aviso_nao_pode_dizer_que_o_caminho_e_seguro_nem_levar_telefone():
    _, f = nova("alto")
    with pytest.raises(ErroFerramenta, match="seguro"):
        aviso(f, "paciente", "Olá. Seu pré-natal será na Clínica C. O caminho é seguro, pode ir.", "a1", "cf-c")
    with pytest.raises(ErroFerramenta, match="dado pessoal"):
        aviso(f, "paciente", "Olá. Seu pré-natal será na Clínica C. Ligue para 21999998888.", "a1", "cf-c")


def test_aviso_nao_encaminha_para_unidade_que_nao_pode_receber():
    _, f = nova("alto")
    with pytest.raises(ErroFerramenta, match="tiroteio recente"):
        aviso(f, "paciente", "Olá. Seu pré-natal de hoje será na Clínica da Família B.", "a1", "cf-b")


def test_conferencia_lista_o_que_falta_e_so_passa_com_tudo_feito():
    _, f = nova("alto")
    r = chamar(f, "conferir_resultado")
    assert not r["ok"] and len(r["falhas"]) == 8  # 2 avisos, reavaliação, 5 atendimentos
    assert f.bloqueio_para_encerrar()

    chamar(f, "agendar_reavaliacao", em_minutos=60)
    aviso(f, "equipe", EQUIPE)
    aviso(f, "coordenacao", COORD)
    aviso(f, "paciente", "Olá. Seu pré-natal de hoje será na Clínica da Família C. Se preferir remarcar, responda REMARCAR.", "a1", "cf-c")
    aviso(f, "paciente", "Olá. Seu curativo de hoje será na Clínica da Família C. Se preferir remarcar, responda REMARCAR.", "a2", "cf-c")
    chamar(f, "remarcar_visitas", atendimento_ids=["a3", "a4"], motivo="por segurança")
    r = chamar(f, "conferir_resultado")
    assert not r["ok"] and len(r["falhas"]) == 1 and "a5" in r["falhas"][0]

    chamar(f, "remarcar_visitas", atendimento_ids=["a5"], motivo="por segurança")
    assert chamar(f, "conferir_resultado")["ok"] and f.bloqueio_para_encerrar() is None


def test_mudanca_depois_da_conferencia_pede_nova_conferencia():
    _, f = nova("baixo")
    aviso(f, "equipe", "Bom dia. A unidade volta ao funcionamento normal hoje.")
    aviso(f, "coordenacao", "Unidade de volta ao nível baixo. Motivo e fontes no registro.")
    assert chamar(f, "conferir_resultado")["ok"]
    aviso(f, "equipe", "Correção: a unidade volta ao funcionamento normal a partir das 8h.")
    assert f.bloqueio_para_encerrar()


def test_fase_b_nao_roda_com_decisao_pendente():
    p = cenario()
    did = decisao_vigente(p, "cf-a", "alto")
    p.decisoes[0]["status"] = "pendente_aprovacao"
    with pytest.raises(ValueError, match="não vigente"):
        loop.executar_fase_b(did, p, ClienteFalso([]))


def test_loop_recusa_encerrar_sem_conferencia_e_o_agente_corrige():
    p = cenario()
    did = decisao_vigente(p, "cf-a", "medio")
    c = ClienteFalso([
        usa(("agenda_do_dia", {}), ("agendar_reavaliacao", dict(em_minutos=60))),
        usa(("remarcar_visitas", dict(atendimento_ids=["a4"], motivo="por segurança")),
            ("redigir_aviso", dict(publico="equipe", atendimento_id="", unidade_destino_id="", texto=EQUIPE))),
        fim("Tudo feito."),                      # tenta encerrar sem conferir
        usa(("conferir_resultado", {})),         # falta a5 e o aviso à coordenação
        usa(("remarcar_visitas", dict(atendimento_ids=["a5"], motivo="por segurança")),
            ("redigir_aviso", dict(publico="coordenacao", atendimento_id="", unidade_destino_id="", texto=COORD))),
        usa(("conferir_resultado", {})),
        fim("Duas visitas remarcadas, avisos na caixa de saída, reavaliação às 07:40."),
    ])
    eid = loop.executar_fase_b(did, p, c)
    assert p.execucoes[eid]["status"] == "concluida"
    # a cobrança do loop voltou como mensagem depois da primeira tentativa de encerrar
    assert "conferir_resultado" in c.chamadas[3]["messages"][-1]["content"]
    conferencias = [json.loads(s["saida"]) for s in p.passos if s["ferramenta"] == "conferir_resultado"]
    assert [x["ok"] for x in conferencias] == [False, True] and len(conferencias[0]["falhas"]) == 2
    assert len(p.avisos) == 2 and len(p.reavaliacoes) == 1


def test_encerrar_sempre_sem_conferir_vai_para_revisao_manual_sem_criar_decisao():
    p = cenario()
    did = decisao_vigente(p, "cf-a", "medio")
    c = ClienteFalso([fim("pronto")] * (loop.MAX_COBRANCAS + 1))
    eid = loop.executar_fase_b(did, p, c)
    assert p.execucoes[eid]["status"] == "revisao_manual" and len(p.decisoes) == 1


def test_com_cadastro_grande_so_as_mais_proximas_sao_checadas_e_roteadas():
    """Com centenas de unidades reais em volta, a ferramenta não pode pedir rota para todas."""
    from app.contratos import Unidade
    from app.ferramentas.fase_b import MAX_CANDIDATAS
    from tests.fakes import norte

    p, f = nova("alto")
    base = p.unidades["cf-a"]
    for i in range(200):  # 200 unidades abertas, de 2 km a 12 km, todas com pré-natal
        p.unidades[f"x{i}"] = Unidade(f"x{i}", f"Clínica X{i}", norte(base.lat, 2000 + 50 * i), base.lon + 0.03,
                                      ["pre-natal"])
    pedidos_de_rota, consultas_de_tiroteio = [], []
    rota_original, busca_original = p.rota, p.buscar_tiroteios
    p.rota = lambda o, d: (pedidos_de_rota.append(d), rota_original(o, d))[1]
    p.buscar_tiroteios = lambda *a: (consultas_de_tiroteio.append(a), busca_original(*a))[1]

    r = chamar(f, "melhor_clinica_e_rota", atendimento_id="a1")
    assert len(r["opcoes"]) == 3 and len(pedidos_de_rota) <= MAX_CANDIDATAS + 1
    assert len(consultas_de_tiroteio) <= MAX_CANDIDATAS + 3  # as fechadas mais próximas também são checadas
    distancias = [o["distancia_m"] for o in r["opcoes"]]
    assert max(distancias) < 4000  # ficaram as mais próximas, não as primeiras do cadastro

    assert len(chamar(f, "unidades_abertas", servico="pre-natal")["unidades"]) == MAX_CANDIDATAS


def test_nota_da_rota_segue_a_origem_do_dado():
    p, f = nova("alto")
    r = chamar(f, "melhor_clinica_e_rota", atendimento_id="a1")
    assert "horário programado" in r["nota"] and isinstance(r["opcoes"][0]["duracao_min"], int)

    rota_original = p.rota
    p.rota = lambda o, d: {**rota_original(o, d), "origem": "ao_vivo"}
    assert "A rota é a de agora" in chamar(f, "melhor_clinica_e_rota", atendimento_id="a1")["nota"]

    p.rotas_disponiveis = False
    p.rota = rota_original
    r = chamar(f, "melhor_clinica_e_rota", atendimento_id="a1")
    assert "linha reta" in r["nota"] and "segurança" in r["nota"]


def test_unidade_fora_da_atencao_primaria_nao_recebe_encaminhamento():
    from app.contratos import Unidade
    from tests.fakes import norte
    p, f = nova("alto")
    p.unidades["upa"] = Unidade("upa", "SMS UPA 24H EXEMPLO AP 31", norte(-22.85, 2000), -43.25, ["pre-natal", "curativo"])
    assert "upa" not in [u["id"] for u in chamar(f, "unidades_abertas", servico="pre-natal")["unidades"]]
    assert "upa" not in [o["unidade_id"] for o in chamar(f, "melhor_clinica_e_rota", atendimento_id="a1")["opcoes"]]
    with pytest.raises(ErroFerramenta, match="atenção primária"):
        aviso(f, "paciente", "Olá. Seu pré-natal de hoje será na UPA Exemplo. Para remarcar, responda.", "a1", "upa")
