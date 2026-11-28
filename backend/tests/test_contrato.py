"""Teste de contrato: a PlataformaSQLite se comporta como a PlataformaMemoria da Milena.

Os testes com o fixture `p` rodam nas duas implementações. Os do fim rodam o agente de
verdade (com modelo falso) sobre o SQLite, que é a junção das 13h.
"""
import json
from datetime import timedelta

import pytest

from app.agente import loop
from app.contratos import Gatilho
from app.db import PlataformaSQLite
from tests.fakes import ofertar, AGORA, PlataformaMemoria, cenario, decisao_vigente
from tests.test_fase_b import COORD, EQUIPE
from tests.test_loop import CHECAR, DEC, GATILHO, LER, ClienteFalso, fim, usa


def sqlite_do_cenario() -> PlataformaSQLite:
    m = cenario()
    s = PlataformaSQLite(":memory:", agora=lambda: AGORA)
    s.inserir_unidades(m.unidades.values())
    s.inserir_tiroteios(m.tiroteios, "sintetico")
    s.inserir_relatos(m.relatos)
    s.inserir_agenda(m.agenda)
    return s


@pytest.fixture(params=["memoria", "sqlite"])
def p(request):
    return cenario() if request.param == "memoria" else sqlite_do_cenario()


def decisao(unidade_id="cf-a", nivel="alto", status="pendente_aprovacao", **extra):
    return {"execucao_id": "exec-x", "unidade_id": unidade_id, "nivel_agente": nivel, "nivel_regra": nivel,
            "regra_id": "G2", "regra_versao": "v0", "diverge_da_regra": False, "divergencia_da_regra": "",
            "acoes": ["adiar a abertura"], "justificativa": "teste", "ids_tiroteios": ["t1"], "ids_relatos": [],
            "status": status, "reabertura": False, "nivel_anterior": None,
            "reavaliar_em": AGORA + timedelta(minutes=60), "origem_dados": "sintetico", "criada_em": AGORA,
            **extra}


# ------------------------------------------------------------------ leitura
def test_unidades(p):
    assert p.obter_unidade("cf-a").nome.startswith("Clínica da Família A")
    assert p.obter_unidade("nao-existe") is None
    assert sorted(u.id for u in p.buscar_unidades(-22.85, -43.25, 1000)) == ["cf-a", "cf-b"]


def test_tiroteios_por_raio_e_janela(p):
    perto, _ = p.buscar_tiroteios(-22.85, -43.25, 500, AGORA - timedelta(hours=2), AGORA)
    assert sorted(t.id for t in perto) == ["t1", "t2"]
    recentes, _ = p.buscar_tiroteios(-22.85, -43.25, 500, AGORA - timedelta(minutes=30), AGORA)
    assert [t.id for t in recentes] == ["t2"] and recentes[0].acao_policial
    longe, _ = p.buscar_tiroteios(-22.85, -43.25, 300, AGORA - timedelta(hours=2), AGORA)
    assert longe == []


def test_relatos(p):
    assert [r.id for r in p.ler_relatos("cf-a", AGORA - timedelta(hours=1))] == ["r1"]
    assert p.ler_relatos("cf-a", AGORA - timedelta(minutes=5)) == []


# ------------------------------------------------------------------ decisões
def test_decisao_pendente_nao_vale_ate_aprovar(p):
    did = p.salvar_decisao(decisao())
    assert p.decisao_vigente("cf-a") is None
    assert p.tem_pendencia_grave("cf-a")
    p.aprovar(did)
    v = p.decisao_vigente("cf-a")
    assert (v.id, v.nivel, v.status) == (did, "alto", "vigente")
    assert not p.tem_pendencia_grave("cf-a")


def test_gerente_muda_o_nivel(p):
    did = p.salvar_decisao(decisao(nivel="critico"))
    p.aprovar(did, "alto")
    assert p.decisao_vigente("cf-a").nivel == "alto"
    d = p.obter_decisao(did)
    assert d["nivel"] == "alto" and d["status"] == "vigente" and d["nivel_agente"] == "critico"
    assert d["reavaliar_em"] == AGORA + timedelta(minutes=60)


def test_decisao_media_vale_na_hora_e_a_nova_substitui(p):
    primeira = p.salvar_decisao(decisao(nivel="medio", status="vigente"))
    assert p.decisao_vigente("cf-a").id == primeira
    segunda = p.salvar_decisao(decisao(nivel="baixo", status="vigente"))
    assert p.decisao_vigente("cf-a").id == segunda
    assert p.decisao_vigente("cf-b") is None


# ------------------------------------------------------------------ pausa e retomada
def test_pendencia_e_conversa(p):
    eid = p.criar_execucao(Gatilho("relato", "cf-a", relato_id="r1"))
    pid = p.criar_pendencia(eid, "cf-a", "relato ambíguo", "Qual rua?", "tu-1")
    pend = p.obter_pendencia(pid)
    assert (pend["execucao_id"], pend["pergunta"], pend["tool_use_id"]) == (eid, "Qual rua?", "tu-1")
    conversa = {"mensagens": [{"role": "user", "content": "oi"}], "estado": {"x": [1, 2]}, "ordem": 3}
    p.salvar_conversa(eid, conversa)
    assert p.carregar_conversa(eid) == conversa
    assert p.carregar_conversa("outra") is None


# ------------------------------------------------------------------ fase B
def test_agenda_remarcar_avisos_reavaliacao(p):
    assert [a.id for a in p.ler_agenda("cf-a")] == ["a1", "a2", "a3", "a4", "a5"]
    p.remarcar("a4", "exec-b", "por segurança")
    assert {a.id: a.status for a in p.ler_agenda("cf-a")}["a4"] == "remarcado"
    aid = p.salvar_aviso({"execucao_id": "exec-b", "decisao_id": "d", "unidade_id": "cf-a", "publico": "equipe",
                          "atendimento_id": "", "unidade_destino_id": "", "texto": "Bom dia."})
    avisos = p.listar_avisos("exec-b")
    assert [a["id"] for a in avisos] == [aid] and avisos[0]["texto"] == "Bom dia."
    p.agendar_reavaliacao("cf-a", AGORA + timedelta(hours=1), "exec-b")


# ------------------------------------------------------------------ só SQLite
def test_sqlite_decisoes_so_recebem_acrescimos():
    s = sqlite_do_cenario()
    did = s.salvar_decisao(decisao())
    s.aprovar(did, "medio", gerente="Gerente A", motivo="tiros já pararam")
    s.descartar(did, gerente="Gerente A", motivo="engano")
    linhas = s._q("SELECT status FROM decisoes_eventos WHERE decisao_id = ? ORDER BY id", (did,))
    assert [r["status"] for r in linhas] == ["vigente", "descartada"]
    assert s._q("SELECT status FROM decisoes WHERE id = ?", (did,))[0]["status"] == "pendente_aprovacao"
    assert s.decisao_vigente("cf-a") is None


def test_sqlite_descarta_tiroteio_sem_coordenada():
    from app.contratos import Tiroteio
    s = PlataformaSQLite(":memory:", agora=lambda: AGORA)
    assert s.inserir_tiroteios([Tiroteio("x", AGORA, None, None)], "ao_vivo") == 0


def test_sqlite_reavaliacoes_vencidas():
    s = sqlite_do_cenario()
    s.agendar_reavaliacao("cf-a", AGORA - timedelta(minutes=1), "e1")
    s.agendar_reavaliacao("cf-a", AGORA + timedelta(minutes=30), "e1")
    assert len(s.reavaliacoes_vencidas()) == 1


def test_sqlite_em_arquivo_sobrevive_a_reabrir(tmp_path):
    caminho = tmp_path / "sub" / "copiloto.db"
    s = PlataformaSQLite(caminho, agora=lambda: AGORA)
    s.inserir_unidades(cenario().unidades.values())
    assert PlataformaSQLite(caminho, agora=lambda: AGORA).obter_unidade("cf-a") is not None


# ------------------------------------------------------------------ o agente sobre o SQLite
def test_agente_fase_a_sobre_sqlite():
    s = sqlite_do_cenario()
    c = ClienteFalso([
        usa(LER, ("buscar_tiroteios", dict(unidade_id="cf-a", raio_m=1000, horas_atras=6))),
        usa(CHECAR), usa(("registrar_decisao", DEC)), fim()])
    eid = loop.executar(GATILHO, s, c)
    assert s.obter_execucao(eid)["status"] == "concluida"
    assert [x["ferramenta"] for x in s.listar_passos(eid)] == [
        "ler_relatos", "buscar_tiroteios", "checar_regra", "registrar_decisao"]
    linha = s._q("SELECT id, status FROM decisoes WHERE execucao_id = ?", (eid,))[0]
    assert linha["status"] == "pendente_aprovacao"
    d = s.obter_decisao(linha["id"])
    assert d["modelo"] and d["prompt_versao"] and d["ids_tiroteios"] == ["t1", "t2"]


def test_agente_pausa_e_retoma_sobre_sqlite():
    s = sqlite_do_cenario()
    c = ClienteFalso([usa(LER, ("pedir_humano", dict(unidade_id="cf-a", motivo="relato sem local claro",
                                                     pergunta="Foi do lado da unidade?")))])
    eid = loop.executar(GATILHO, s, c)
    assert s.obter_execucao(eid)["status"] == "aguardando_humano"
    [pend] = s.listar_pendencias()
    c.roteiro = [usa(CHECAR), usa(("registrar_decisao", DEC)), fim()]
    assert loop.retomar(pend["id"], "Sim, na rua de trás.", s, c) == eid
    assert s.obter_execucao(eid)["status"] == "concluida"
    assert [x["ordem"] for x in s.listar_passos(eid)] == [1, 2, 3, 4]


def test_agente_fase_b_sobre_sqlite():
    s = sqlite_do_cenario()
    did = decisao_vigente(s, "cf-a", "medio")
    c = ClienteFalso([
        usa(("agenda_do_dia", {}), ("agendar_reavaliacao", dict(em_minutos=60))),
        usa(*ofertar("a4", "a5"),
            ("redigir_aviso", dict(publico="equipe", atendimento_id="", unidade_destino_id="", texto=EQUIPE)),
            ("redigir_aviso", dict(publico="coordenacao", atendimento_id="", unidade_destino_id="", texto=COORD))),
        usa(("conferir_resultado", {})),
        fim("Ofertas de remarcação enviadas, avisos na caixa de saída."),
    ])
    eid = loop.executar_fase_b(did, s, c)
    assert s.obter_execucao(eid)["status"] == "concluida", s.listar_passos(eid)
    conferencia = [json.loads(x["saida"]) for x in s.listar_passos(eid) if x["ferramenta"] == "conferir_resultado"]
    assert conferencia[-1]["ok"]
    avisos = s.listar_avisos(eid)
    assert len(avisos) == 4 and sum(1 for a in avisos if a.get("oferta_id")) == 2
    ofertas = s.ofertas_do_atendimento("a5")
    assert len(ofertas) == 1 and ofertas[0]["status"] == "aberta" and len(ofertas[0]["horarios"]) == 2
    assert {a.id: a.status for a in s.ler_agenda("cf-a")}["a5"] == "agendado"  # só muda quando o paciente escolhe


def test_oferta_token_de_uso_unico_e_validade(p):
    """As duas plataformas: oferta, resposta e reserva. O token e a validade são da SQLite."""
    h = p.horarios_livres("cf-a", "curativo", AGORA, 3)
    assert len(h) == 3 and h[0].inicio < h[1].inicio < h[2].inicio and h[0].inicio > AGORA
    o = p.criar_oferta("a4", "exec-b", [h[0].id, h[1].id], AGORA + timedelta(hours=48), decisao_id="dec-x")
    assert o["url"].endswith("/r/" + o["token"])
    oferta = p.obter_oferta(o["oferta_id"])
    assert oferta["status"] == "aberta" and [x.id for x in oferta["horarios"]] == [h[0].id, h[1].id]
    assert "token" not in oferta and oferta["unidade_id"] == "cf-a"
    assert p.reservar_horario(h[0].id, "a4", "exec-r") is True
    assert p.reservar_horario(h[0].id, "a5", "exec-r") is False  # já ocupado
    assert h[0].id not in [x.id for x in p.horarios_livres("cf-a", "curativo", AGORA, 6)]
    assert {a.id: a.status for a in p.ler_agenda("cf-a")}["a4"] == "remarcado"
    p.concluir_oferta(o["oferta_id"], {"tipo": "remarcado", "horario_id": h[0].id})
    assert p.obter_oferta(o["oferta_id"])["status"] == "concluida"
    assert [x["id"] for x in p.ofertas_do_atendimento("a4")] == [o["oferta_id"]]


def test_sqlite_responder_oferta_so_uma_vez_e_dentro_da_validade():
    agora = [AGORA]
    s = PlataformaSQLite(":memory:", agora=lambda: agora[0])
    s.inserir_unidades(cenario().unidades.values())
    s.inserir_agenda(cenario().agenda)
    h = s.horarios_livres("cf-a", "curativo", AGORA, 2)
    o = s.criar_oferta("a4", "exec-b", [x.id for x in h], AGORA + timedelta(hours=48))
    assert len(o["token"]) >= 16 and s.oferta_por_token("nao-existe") is None
    assert s.responder_oferta(o["token"], "horario:" + h[0].id) == o["oferta_id"]
    assert s.responder_oferta(o["token"], "nao_consigo") is None  # uso único
    assert s.obter_oferta(o["oferta_id"])["escolha"] == "horario:" + h[0].id

    o2 = s.criar_oferta("a5", "exec-b", [x.id for x in h], AGORA + timedelta(hours=48))
    agora[0] = AGORA + timedelta(hours=49)
    assert s.oferta_por_token(o2["token"])["status"] == "expirada"
    assert s.responder_oferta(o2["token"], "nao_consigo") is None
