import json

import pytest

from app.agente import loop
from app.agente.modelo import Resposta
from app.ferramentas import ErroFerramenta
from app.ferramentas.fase_b import DEFINICOES_B, FerramentasB
from tests.fakes import SMS, cenario, decisao_vigente, horarios_de, ofertar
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
    # a3 (vacina, prioridade normal): sem rota, segue em linha reta; gestante não (regra de encaminhamento)
    r = chamar(f, "melhor_clinica_e_rota", atendimento_id="a3")
    assert not r["rota_disponivel"] and "linha reta" in r["opcoes"][0]["origem_rota"]


def oferecer(f, atendimento_id, texto=SMS, horarios=None):
    chamar(f, "horarios_livres", atendimento_id=atendimento_id, quantos=3)
    return chamar(f, "oferecer_remarcacao", atendimento_id=atendimento_id,
                  horario_ids=horarios or horarios_de(), texto_aviso=texto)


def test_oferta_em_medio_so_aceita_visita_e_grava_aviso_com_link():
    p, f = nova("medio")
    chamar(f, "horarios_livres", atendimento_id="a1", quantos=3)
    with pytest.raises(ErroFerramenta, match="não é afetado"):
        f.executar("oferecer_remarcacao", dict(atendimento_id="a1", horario_ids=horarios_de(), texto_aviso=SMS))
    r = oferecer(f, "a4")
    oferta = p.ofertas[r["oferta_id"]]
    assert oferta["status"] == "aberta" and oferta["horario_ids"] == horarios_de() and oferta["decisao_id"]
    aviso_ = p.avisos[-1]
    assert aviso_["publico"] == "paciente" and aviso_["atendimento_id"] == "a4" and aviso_["oferta_id"] == r["oferta_id"]
    assert "{link}" not in aviso_["texto"] and aviso_["link"] in aviso_["texto"] and len(aviso_["texto"]) <= 160
    assert {a.id: a.status for a in p.agenda}["a4"] == "agendado"  # só muda quando o paciente escolhe


def test_freios_da_oferta():
    p, f = nova("alto")
    chamar(f, "horarios_livres", atendimento_id="a3", quantos=3)
    def tenta(**mudancas):
        return f.executar("oferecer_remarcacao", {**dict(atendimento_id="a3", horario_ids=horarios_de(),
                                                        texto_aviso=SMS), **mudancas})
    with pytest.raises(ErroFerramenta, match="não vieram de horarios_livres"):
        tenta(horario_ids=["cf-a-20990101-0800"])  # horário inventado
    with pytest.raises(ErroFerramenta, match="marcador"):
        tenta(texto_aviso="CF A: seu atendimento de hoje foi suspenso por segurança. Aguarde contato.")
    with pytest.raises(ErroFerramenta, match="limite"):
        tenta(texto_aviso="Clínica da Família A (fictícia): o seu atendimento de hoje foi suspenso por avaliação "
                          "de risco. Para escolher um novo horário, abra: {link}")
    with pytest.raises(ErroFerramenta, match="seguro"):
        tenta(texto_aviso="CF A: atendimento suspenso. O caminho é seguro amanhã. Remarque: {link}")
    with pytest.raises(ErroFerramenta, match="1 a 4"):
        tenta(horario_ids=[])
    assert not p.ofertas  # nenhuma tentativa recusada deixou oferta para trás
    tenta()
    with pytest.raises(ErroFerramenta, match="já tem uma oferta"):
        tenta()  # uma oferta aberta por atendimento


def test_oferta_nao_vale_com_decisao_pendente_nem_em_nivel_baixo():
    p, f = nova("baixo")
    chamar(f, "horarios_livres", atendimento_id="a4", quantos=2)
    with pytest.raises(ErroFerramenta, match="nível baixo"):
        f.executar("oferecer_remarcacao", dict(atendimento_id="a4", horario_ids=horarios_de(), texto_aviso=SMS))
    p, f = nova("alto")
    f.decisao["status"] = "pendente_aprovacao"
    chamar(f, "horarios_livres", atendimento_id="a4", quantos=2)
    with pytest.raises(ErroFerramenta, match="não está valendo"):
        f.executar("oferecer_remarcacao", dict(atendimento_id="a4", horario_ids=horarios_de(), texto_aviso=SMS))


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
    aviso(f, "paciente", "Olá. Seu pré-natal de hoje será na Clínica da Família C: {mapa} Se preferir remarcar, responda REMARCAR.", "a1", "cf-c")
    aviso(f, "paciente", "Olá. Seu curativo de hoje será na Clínica da Família C: {mapa} Se preferir remarcar, responda REMARCAR.", "a2", "cf-c")
    oferecer(f, "a3")
    oferecer(f, "a4")
    r = chamar(f, "conferir_resultado")
    assert not r["ok"] and len(r["falhas"]) == 1 and "a5" in r["falhas"][0] and "oferta" in r["falhas"][0]

    oferecer(f, "a5")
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
        usa(*ofertar("a4"),
            ("redigir_aviso", dict(publico="equipe", atendimento_id="", unidade_destino_id="", texto=EQUIPE))),
        fim("Tudo feito."),                      # tenta encerrar sem conferir
        usa(("conferir_resultado", {})),         # falta a5 e o aviso à coordenação
        usa(*ofertar("a5"),
            ("redigir_aviso", dict(publico="coordenacao", atendimento_id="", unidade_destino_id="", texto=COORD))),
        usa(("conferir_resultado", {})),
        fim("Duas ofertas de remarcação, avisos na caixa de saída, reavaliação às 07:40."),
    ])
    eid = loop.executar_fase_b(did, p, c)
    assert p.execucoes[eid]["status"] == "concluida"
    # a cobrança do loop voltou como mensagem depois da primeira tentativa de encerrar
    assert "conferir_resultado" in c.chamadas[3]["messages"][-1]["content"]
    conferencias = [json.loads(s["saida"]) for s in p.passos if s["ferramenta"] == "conferir_resultado"]
    assert [x["ok"] for x in conferencias] == [False, True] and len(conferencias[0]["falhas"]) == 2
    assert len(p.avisos) == 4 and len(p.ofertas) == 2 and len(p.reavaliacoes) == 1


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
        p.unidades[f"x{i}"] = Unidade(f"x{i}", f"CF X{i}", norte(base.lat, 2000 + 50 * i), base.lon + 0.03,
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


def test_aviso_de_encaminhamento_leva_o_link_do_google_maps_da_unidade_de_destino():
    from app.contratos import Unidade
    from app.ferramentas.fase_b import link_do_mapa, nome_para_paciente
    p, f = nova("alto")
    destino = p.unidades["cf-c"]
    # sem o marcador, o aviso é recusado com a instrução
    with pytest.raises(ErroFerramenta, match="{mapa}"):
        aviso(f, "paciente", "Olá. Seu pré-natal de hoje será na Clínica da Família C.", "a1", "cf-c")
    aviso(f, "paciente", "Paciente 1: seu pré-natal de hoje será na Clínica da Família C. Onde fica: {mapa}", "a1", "cf-c")
    texto = p.avisos[-1]["texto"]
    assert link_do_mapa(destino) in texto and "{mapa}" not in texto
    assert texto.count("https://www.google.com/maps/search/?api=1&query=") == 1
    assert f"{destino.lat:.6f},{destino.lon:.6f}" in texto
    # o marcador só vale no encaminhamento
    with pytest.raises(ErroFerramenta, match="só vale"):
        aviso(f, "paciente", "Paciente 2: seu curativo de hoje foi suspenso por segurança. {mapa}", "a2")
    chamar(f, "agendar_reavaliacao", em_minutos=60)
    with pytest.raises(ErroFerramenta, match="só vale"):
        aviso(f, "equipe", EQUIPE + " {mapa}")
    # a ferramenta de rota entrega o nome pronto para o paciente
    opcao = chamar(f, "melhor_clinica_e_rota", atendimento_id="a1")["opcoes"][0]
    assert opcao["nome_para_o_paciente"] == nome_para_paciente(destino)
    assert nome_para_paciente(Unidade("x", "SMS CF RODRIGO Y AGUILAR ROIG AP 31", 0, 0)) == \
        "Clínica da Família Rodrigo y Aguilar Roig"
    assert nome_para_paciente(Unidade("y", "SMS CMS RODOLPHO ROCCO AP 32", 0, 0)) == "Centro Municipal de Saúde Rodolpho Rocco"


# ---------------------------------------------------------- regra de encaminhamento (rota e condição)
def _rota_de_uma_hora(p):
    p.rota = lambda origem, destino: {"duracao_min": 60, "caminhada_m": 300, "linha": "999",
                                      "resumo": "linha 999 (fictícia)", "origem": "sintetico"}


def test_gestante_com_viagem_de_uma_hora_nao_e_encaminhada():
    p, f = nova("alto")
    _rota_de_uma_hora(p)
    r = chamar(f, "melhor_clinica_e_rota", atendimento_id="a1")  # a1: pré-natal
    assert r["opcoes"] == []
    assert any("60 min acima do limite de 30 min para gestante" in d["motivo"] for d in r["descartadas"])
    assert "horarios_livres" in r["proximo_passo"] and "oferecer_remarcacao" in r["proximo_passo"]
    assert "pedir_humano" in r["proximo_passo"]
    with pytest.raises(ErroFerramenta, match="limite de 30 min"):
        aviso(f, "paciente", "Seu atendimento de hoje será na CF C. Veja o caminho: {mapa}", "a1", "cf-c")


def test_paciente_comum_com_a_mesma_viagem_segue_encaminhado():
    p, f = nova("alto")
    _rota_de_uma_hora(p)
    r = chamar(f, "melhor_clinica_e_rota", atendimento_id="a3")  # a3: vacina, prioridade normal
    assert r["opcoes"][0]["unidade_id"] == "cf-c" and r["descartadas"] == []
    assert aviso(f, "paciente", "Seu atendimento de hoje será na CF C. Veja o caminho: {mapa}", "a3", "cf-c")


def test_gestante_sem_rota_nao_vai_a_outra_unidade():
    p, f = nova("alto")
    p.rotas_disponiveis = False
    r = chamar(f, "melhor_clinica_e_rota", atendimento_id="a1")
    assert r["opcoes"] == [] and "sem linha de ônibus direta" in r["descartadas"][0]["motivo"]
    r = chamar(f, "melhor_clinica_e_rota", atendimento_id="a3")
    assert r["opcoes"][0]["unidade_id"] == "cf-c"


def test_linha_que_passa_perto_do_tiroteio_e_descartada():
    from tests.fakes import norte
    p, f = nova("alto")
    # a única linha passa pela altura dos tiroteios de cf-a (400 e 450 m ao norte)
    p.rota = lambda origem, destino: {"duracao_min": 20, "linha": "628", "resumo": "linha 628", "origem": "sintetico",
                                      "pontos": [[norte(-22.85, 300), -43.25], [destino[0], destino[1]]]}
    r = chamar(f, "melhor_clinica_e_rota", atendimento_id="a3")
    assert r["opcoes"] == []
    assert "Linha 628 descartada: passa a" in r["descartadas"][0]["motivo"]
    with pytest.raises(ErroFerramenta, match="tiroteio"):
        aviso(f, "paciente", "Seu atendimento de hoje será na CF C. Veja o caminho: {mapa}", "a3", "cf-c")
