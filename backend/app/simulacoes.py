"""Simulação isolada de 24/01/2025: o agente de verdade sobre os dados reais daquele dia.

Cada simulação tem um banco em memória só dela (unidades do CNES, tiroteios do Fogo Cruzado de
24/01/2025 registrados até a hora do relógio e a agenda fictícia) e um relógio só dela, parado em
06:40 daquele dia. O modo ao vivo não é tocado, e duas pessoas simulando não se atrapalham.

Nada é pré-gravado: o agente roda na hora, com o modelo de cada fase, e não vê o que aconteceu
depois das 06:40. A tela diz que é simulação, com relógio simulado e pacientes fictícios.
"""
from __future__ import annotations

import contextvars
import csv
import logging
import secrets
import threading
import time as relogio_real
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from typing import Any, Callable

from app import contexto
from app.agente import loop
from app.agente.modelo import Chamador
from app.contratos import Atendimento, Gatilho, Tiroteio, Unidade
from app.db.plataforma import PlataformaSQLite
from app.regra import guarda, placar

log = logging.getLogger("simulacao")

HORA_DA_SIMULACAO = time(6, 40)      # antes da abertura das 07:00, no meio da operação policial
VIDA_S = 2 * 3600                    # uma simulação some depois de duas horas
MAX_SIMULACOES = 12                  # cada uma custa uma fase A no modelo: teto de simulações abertas
RAIO_DA_LINHA_DO_TEMPO_M = 2000
UNIDADE_PADRAO = "6664075"           # CF Felippe Cardoso: adiou a abertura em 24/01/2025 (CNN Brasil)

_executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="simulacao")
_trava = threading.Lock()
_abertas: dict[str, "Simulacao"] = {}
_fundo: Callable[[Callable[[], None]], None] | None = None
_chamar: Chamador | None = None


class _PlataformaDoDia(PlataformaSQLite):
    """O banco da simulação: os tiroteios vêm do arquivo do dia, rotulados como dado histórico."""

    def buscar_tiroteios(self, lat, lon, raio_m, desde, ate):
        achados, _ = super().buscar_tiroteios(lat, lon, raio_m, desde, ate)
        return achados, "historico"


@dataclass
class Simulacao:
    id: str
    unidade_id: str
    agora: datetime
    p: PlataformaSQLite
    criada: float = field(default_factory=relogio_real.monotonic)
    execucoes: list[str] = field(default_factory=list)


def configurar(chamar: Chamador | None = None, fundo: Callable[[Callable[[], None]], None] | None = None) -> None:
    """Para testes: modelo falso e execução síncrona. Também esvazia as simulações abertas."""
    global _chamar, _fundo
    with _trava:
        _chamar, _fundo = chamar, fundo
        _abertas.clear()


def hora_inicial() -> datetime:
    return datetime.combine(placar.DIA, HORA_DA_SIMULACAO, guarda.FUSO).astimezone(timezone.utc)


def clinicas() -> list[dict[str, str]]:
    """As unidades citadas na imprensa em 24/01/2025, com o que cada uma fez de fato."""
    return [{"id": g["unidade_id"], "nome": g["nome"], "acao_observada": g["acao_observada"], "fonte": g["fonte"]}
            for g in placar.carregar_gabarito()]


def _agenda() -> list[Atendimento]:
    try:
        with open(placar.dados_dir() / "agenda.csv", encoding="utf-8") as f:
            return [Atendimento(r["id"], r["unidade_id"], r["paciente"], r["tipo"], r["servico"], r["hora"],
                                r["prioridade"], r["microarea"], float(r["lat"]) if r["lat"] else None,
                                float(r["lon"]) if r["lon"] else None) for r in csv.DictReader(f)]
    except FileNotFoundError:
        return []


def _em_fundo(tarefa: Callable[[], None]) -> None:
    ctx = contextvars.copy_context()  # o contexto da simulação não vaza para a thread nem para quem chamou
    if _fundo is not None:
        _fundo(lambda: ctx.run(tarefa))
    else:
        _executor.submit(ctx.run, tarefa)


def _protegido(s: Simulacao, nome: str, execucao_id: str, tarefa: Callable[[], None]) -> Callable[[], None]:
    def rodar() -> None:
        # o relógio e o banco da simulação valem também para o que o agente chama por dentro
        contexto.plataforma.set(s.p)
        contexto.agora.set(s.agora)
        try:
            tarefa()
        except Exception as e:
            log.exception("simulação %s: %s falhou", s.id, nome)
            s.p.finalizar_execucao(execucao_id, "revisao_manual", f"falha interna: {type(e).__name__}")
    return rodar


def _limpar() -> None:
    limite = relogio_real.monotonic() - VIDA_S
    for sid in [sid for sid, s in _abertas.items() if s.criada < limite]:
        _abertas.pop(sid, None)


def criar(unidade_id: str = "", rotas: Callable[..., dict[str, Any] | None] | None = None) -> Simulacao:
    """Abre a simulação e acorda o agente com o tiroteio mais próximo da clínica até as 06:40."""
    unidade_id = unidade_id or UNIDADE_PADRAO
    if unidade_id not in {c["id"] for c in clinicas()}:
        raise ValueError("a simulação vale para as clínicas citadas na imprensa em 24/01/2025")
    agora = hora_inicial()
    with _trava:
        _limpar()
        if len(_abertas) >= MAX_SIMULACOES:
            raise RuntimeError("há simulações demais abertas agora; tente de novo em alguns minutos")
    p = _PlataformaDoDia(":memory:", agora=lambda: agora, rotas=rotas)
    unidades, _ = placar.carregar_unidades()
    p.inserir_unidades(unidades)
    # o agente não vê o futuro: só entram os registros até a hora do relógio da simulação
    tiroteios = [t for t in placar.carregar_tiroteios() if t.quando <= agora]
    p.inserir_tiroteios(tiroteios, "historico")
    p.inserir_agenda(_agenda())
    s = Simulacao(secrets.token_urlsafe(9), unidade_id, agora, p)
    u = p.obter_unidade(unidade_id)
    perto = min(((guarda.distancia_m(u.lat, u.lon, t.lat, t.lon), t) for t in tiroteios), default=None,
                key=lambda x: x[0])
    gatilho = Gatilho("tiroteio", unidade_id, tiroteio_id=perto[1].id if perto else None,
                      observacao=(f"Tiroteio registrado no Fogo Cruzado a {round(perto[0])} m da unidade."
                                  if perto else "Sem registro de tiroteio até agora."))
    eid = p.criar_execucao(gatilho)
    s.execucoes.append(eid)
    with _trava:
        _abertas[s.id] = s

    def rodar() -> None:
        loop.executar(gatilho, p, _chamar, execucao_id=eid)
        for d in p.decisoes_da_execucao(eid):  # no médio o agente age sozinho, como ao vivo
            if d["status"] == "vigente" and d["nivel"] == "medio":
                _fase_b(s, d["id"])

    _em_fundo(_protegido(s, "fase A", eid, rodar))
    return s


def obter(sim_id: str) -> Simulacao | None:
    with _trava:
        return _abertas.get(sim_id)


def do_token(token: str) -> Simulacao | None:
    """A simulação dona de um link de remarcação (/r/{token})."""
    with _trava:
        abertas = list(_abertas.values())
    return next((s for s in abertas if s.p.oferta_por_token(token)), None)


def _fase_b(s: Simulacao, decisao_id: str) -> str:
    d = s.p.obter_decisao(decisao_id)
    eid = s.p.criar_execucao(Gatilho("fase_b", d["unidade_id"], decisao_id=decisao_id))
    s.execucoes.append(eid)
    _em_fundo(_protegido(s, "fase B", eid, lambda: loop.executar_fase_b(decisao_id, s.p, _chamar, execucao_id=eid)))
    return eid


def decidir(s: Simulacao, decisao_id: str, acao: str, gerente: str, nivel: str | None = None, motivo: str = "") -> dict[str, Any]:
    """O gerente aprova, muda o nível ou descarta. Aprovar e mudar seguem para a fase B."""
    d = s.p.obter_decisao(decisao_id)
    if d is None:
        raise KeyError(decisao_id)
    if d["status"] not in ("pendente_aprovacao", "revisao_manual"):
        raise ValueError(f"a decisão está '{d['status']}' e não espera mais o gerente")
    if acao == "descartar":
        s.p.descartar(decisao_id, gerente=gerente, motivo=motivo)
        return {"decisao_id": decisao_id, "status": "descartada"}
    if acao == "mudar":
        if not nivel:
            raise ValueError("diga o nível para mudar")
    else:
        nivel = d["nivel"] if d["status"] == "pendente_aprovacao" else (d.get("nivel_regra") or d["nivel"])
    s.p.aprovar(decisao_id, nivel, gerente=gerente, motivo=motivo)
    return {"decisao_id": decisao_id, "status": "vigente", "nivel": nivel, "execucao_fase_b": _fase_b(s, decisao_id)}


def responder(s: Simulacao, pendencia_id: str, resposta: str, gerente: str) -> str:
    """O gerente respondeu a uma pergunta do agente: a mesma execução continua."""
    pend = s.p.obter_pendencia(pendencia_id)
    if pend is None:
        raise KeyError(pendencia_id)
    eid = pend["execucao_id"]
    s.p.responder_pendencia(pendencia_id, resposta, gerente)
    _em_fundo(_protegido(s, "retomada", eid, lambda: loop.retomar(pendencia_id, resposta, s.p, _chamar)))
    return eid


def resposta_do_paciente(s: Simulacao, oferta_id: str) -> str:
    """O paciente escolheu pelo link: o agente resolve o caso dele dentro da simulação."""
    oferta = s.p.obter_oferta(oferta_id)
    eid = s.p.criar_execucao(Gatilho("resposta_paciente", oferta["unidade_id"], oferta_id=oferta_id))
    s.execucoes.append(eid)
    _em_fundo(_protegido(s, "resposta do paciente", eid,
                         lambda: loop.executar_resposta(oferta_id, s.p, _chamar, execucao_id=eid)))
    return eid


def _linha_do_tempo(s: Simulacao, u: Unidade) -> list[dict[str, Any]]:
    desde = s.agora - timedelta(hours=12)
    achados, _ = s.p.buscar_tiroteios(u.lat, u.lon, RAIO_DA_LINHA_DO_TEMPO_M, desde, s.agora)
    return [{"id": t.id, "quando": t.quando, "distancia_m": round(guarda.distancia_m(u.lat, u.lon, t.lat, t.lon)),
             "acao_policial": t.acao_policial, "vitimas": t.vitimas, "origem": "historico"}
            for t in sorted(achados, key=lambda t: t.quando)]


def estado(s: Simulacao, resumo_das_ofertas: Callable[[Any, str], list[dict[str, Any]]]) -> dict[str, Any]:
    """Tudo o que a tela da simulação mostra, numa consulta só."""
    p = s.p
    u = p.obter_unidade(s.unidade_id)
    execucoes = []
    for eid in list(s.execucoes):
        e = p.obter_execucao(eid) or {}
        gatilho = e.get("gatilho") or {}
        execucoes.append({"id": eid, "fase": gatilho.get("tipo"), "unidade_id": gatilho.get("unidade_id"),
                          "status": e.get("status"),
                          "resumo": e.get("resumo"), "passos": p.listar_passos(eid)})
    decisoes = [d for d in p.todas_decisoes()]
    for d in decisoes:
        nome = p.obter_unidade(d["unidade_id"])
        d["unidade_nome"] = nome.nome if nome else d["unidade_id"]
        d["ofertas"] = resumo_das_ofertas(p, d["id"])
    de_fato = next((c for c in clinicas() if c["id"] == s.unidade_id), None)
    return {
        "id": s.id,
        "relogio": {"modo": "simulado", "agora": s.agora, "parado": True},
        "unidade": {"id": u.id, "nome": u.nome, "hora_abertura": u.hora_abertura},
        "tiroteios": _linha_do_tempo(s, u),
        "execucoes": execucoes,
        "rodando": any(e["status"] == "rodando" for e in execucoes),
        "decisoes": decisoes,
        "pendencias": p.listar_pendencias(),
        "avisos": p.listar_todos_avisos(),
        "agenda": [{"id": a.id, "paciente": a.paciente, "servico": a.servico, "hora": a.hora,
                    "prioridade": a.prioridade, "status": a.status, "origem": "sintetico"}
                   for a in p.ler_agenda(s.unidade_id)],
        "o_que_aconteceu_de_fato": de_fato,
        "origem": {"tiroteios": "historico", "agenda": "sintetico"},
    }
