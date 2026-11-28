"""Loop do agente. O modelo escolhe os passos; o código segura os freios.

Entradas oferecidas à plataforma (contratos.py):
    executar(gatilho, plataforma) -> execucao_id            fase A: avaliar
    executar_fase_b(decisao_id, plataforma) -> execucao_id  fase B: cuidar de quem dependia da unidade
    executar_resposta(oferta_id, plataforma) -> execucao_id  o paciente respondeu a uma oferta de remarcação
    retomar(pendencia_id, resposta, plataforma) -> execucao_id
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.agente import modelo
from app.agente.modelo import Chamador, ErroModelo
from app.contratos import ESCOLHA_NAO_CONSIGO, ESCOLHA_OUTRA_CLINICA, PREFIXO_HORARIO, Gatilho, Plataforma
from app.ferramentas import DEFINICOES, ErroFerramenta, Ferramentas
from app.ferramentas.fase_b import DEFINICOES_B, FerramentasB
from app.ferramentas.resposta import DEFINICOES_R, FerramentasR, escolha_valida
from app.regra import guarda

log = logging.getLogger("agente")

MAX_COBRANCAS = 3  # vezes que o loop devolve "você ainda não pode encerrar"
_PROMPTS = Path(__file__).parent / "prompts"


@dataclass(frozen=True)
class Fase:
    nome: str
    prompt: str
    prompt_versao: str
    definicoes: list[dict[str, Any]]
    max_iteracoes: int
    tarefa: str = "fase_a"  # escolhe modelo, reservas e esforço em modelo.TAREFAS


FASE_A = Fase("A", (_PROMPTS / "fase_a.md").read_text(encoding="utf-8"), "fase_a-v6", DEFINICOES, 15)
FASE_B = Fase("B", (_PROMPTS / "fase_b.md").read_text(encoding="utf-8"), "fase_b-v3", DEFINICOES_B, 30, "fase_b")
FASE_R = Fase("R", (_PROMPTS / "resposta.md").read_text(encoding="utf-8"), "resposta-v1", DEFINICOES_R, 10,
              "resposta")
_FASES = {"A": FASE_A, "B": FASE_B, "R": FASE_R}
PROMPT_VERSAO = FASE_A.prompt_versao


class _PlataformaCarimbada:
    """Acrescenta provedor, modelo e versão do prompt a toda decisão salva (rastro, REGRAS seção 3)."""

    def __init__(self, p: Plataforma, fase: Fase):
        self._p = p
        self._fase = fase
        self.modelo_que_respondeu = ""  # o loop atualiza a cada chamada (pode ser uma reserva)

    def __getattr__(self, nome: str) -> Any:
        return getattr(self._p, nome)

    def salvar_decisao(self, decisao: dict[str, Any]) -> str:
        return self._p.salvar_decisao({**decisao,
                                       "modelo": self.modelo_que_respondeu
                                       or modelo.modelo_configurado(self._fase.tarefa),
                                       "modelo_configurado": modelo.modelo_configurado(self._fase.tarefa),
                                       "provedor": modelo.provedor(self._fase.tarefa),
                                       "prompt_versao": self._fase.prompt_versao})


def _local(p: Plataforma) -> str:
    return p.agora().astimezone(guarda.FUSO).isoformat(timespec="minutes")


def _mensagem_fase_a(gatilho: Gatilho, p: Plataforma) -> str:
    u = p.obter_unidade(gatilho.unidade_id)
    linhas = [
        f"Agora: {_local(p)} (horário de Brasília).",
        f"Gatilho: {gatilho.tipo}.",
        f"Unidade: {u.nome} (id {u.id}), abre às {u.hora_abertura}." if u else
        f"Unidade do gatilho: id {gatilho.unidade_id}.",
    ]
    if gatilho.relato_id:
        linhas.append(f"Relato que disparou: id {gatilho.relato_id} (leia com ler_relatos).")
    if gatilho.tiroteio_id:
        linhas.append(f"Tiroteio que disparou: id {gatilho.tiroteio_id}.")
    if gatilho.observacao:
        linhas.append(f"Observação: {gatilho.observacao}")
    vig = p.decisao_vigente(gatilho.unidade_id)
    linhas.append(f"Nível vigente da unidade: {vig.nivel} ({vig.status})." if vig
                  else "A unidade ainda não tem decisão hoje.")
    linhas.append("Avalie a situação e registre a decisão de cada unidade afetada.")
    return "\n".join(linhas)


def _mensagem_fase_b(decisao: dict[str, Any], p: Plataforma) -> str:
    u = p.obter_unidade(decisao["unidade_id"])
    linhas = [
        f"Agora: {_local(p)} (horário de Brasília).",
        f"Unidade: {u.nome} (id {u.id}), abre às {u.hora_abertura}.",
        f"Nível que está valendo: {decisao['nivel']} (decisão {decisao['id']}).",
    ]
    if decisao.get("nivel_agente") and decisao["nivel_agente"] != decisao["nivel"]:
        linhas.append(f"O gerente mudou o nível proposto ({decisao['nivel_agente']}) para {decisao['nivel']}. "
                      "Trabalhe com o nível dele.")
    if decisao.get("acoes"):
        linhas.append("Ações previstas na decisão: " + "; ".join(decisao["acoes"]) + ".")
    if decisao.get("justificativa"):
        linhas.append(f"Motivo registrado: {decisao['justificativa']}")
    linhas.append("Cuide de quem dependia da unidade hoje e deixe os avisos prontos.")
    return "\n".join(linhas)


def _revisao_manual(execucao_id: str, unidade_id: str, fase: Fase, p: Plataforma, motivo: str,
                    metricas: dict[str, Any] | None = None,
                    ja_decididas: list[str] | None = None) -> None:
    """O agente falhou. Na fase A a unidade fica com o nível da regra; em ambas, alguém precisa olhar.

    Se a unidade já recebeu decisão nesta execução (o modelo falhou depois de registrar), a decisão
    registrada continua sendo a única: uma segunda, em revisão manual, deixaria o painel com dois
    estados para a mesma unidade.
    """
    log.warning("execucao %s (fase %s) em revisao manual: %s", execucao_id, fase.nome, motivo)
    u = p.obter_unidade(unidade_id)
    if u is not None and u.id in (ja_decididas or []):
        motivo = f"{motivo}. A decisão já registrada para a unidade nesta execução foi mantida"
    elif fase.nome == "A" and u is not None:
        res, origem = Ferramentas(p, execucao_id)._regra(u)
        p.salvar_decisao({
            "execucao_id": execucao_id, "unidade_id": u.id, "nivel_agente": None,
            "nivel_regra": res.nivel, "regra_id": res.regra_id, "regra_versao": res.versao,
            "diverge_da_regra": False, "divergencia_da_regra": "", "acoes": [],
            "justificativa": f"Revisão manual: {motivo}. Nível indicado pela regra-guarda.",
            "ids_tiroteios": [e["id"] for e in res.evidencias if e["tipo"] == "tiroteio"],
            "ids_relatos": [e["id"] for e in res.evidencias if e["tipo"] == "relato"],
            "status": "revisao_manual", "reabertura": False, "abaixo_da_regra": False,
            "motivo_pendencia": "", "nivel_anterior": None,
            "reavaliar_em": None, "origem_dados": origem, "criada_em": p.agora(),
        })
    p.finalizar_execucao(execucao_id, "revisao_manual", motivo, metricas)


def _rodar(execucao_id: str, unidade_id: str, fase: Fase, mensagens: list[dict[str, Any]],
           ferr: Any, p: Plataforma, chamar: Chamador, ordem: int, cobrancas: int,
           extra: dict[str, Any] | None = None) -> str:
    m = dict((extra or {}).get("metricas") or
             {"chamadas_modelo": 0, "tokens_entrada": 0, "tokens_saida": 0, "custo_usd": 0.0, "duracao_s": 0.0})
    inicio_trecho, base_duracao = time.monotonic(), m["duracao_s"]

    def metricas() -> dict[str, Any]:
        m["duracao_s"] = round(base_duracao + time.monotonic() - inicio_trecho, 1)
        return dict(m)

    def salvar(mais: dict[str, Any] | None = None) -> None:
        p.salvar_conversa(execucao_id, {
            "fase": fase.nome, "mensagens": mensagens, "estado": ferr.exportar_estado(),
            "ordem": ordem, "cobrancas": cobrancas, "unidade_id": unidade_id, "metricas": metricas(),
            **{k: v for k, v in (extra or {}).items() if k != "metricas"}, **(mais or {})})

    for _ in range(fase.max_iteracoes):
        try:
            resp = chamar(fase.prompt, mensagens, fase.definicoes)
        except ErroModelo as e:
            _revisao_manual(execucao_id, unidade_id, fase, p, str(e), metricas(), getattr(ferr, "unidades_decididas", None))
            return execucao_id
        m["chamadas_modelo"] += 1
        if getattr(resp, "modelo", "") and hasattr(p, "modelo_que_respondeu"):
            p.modelo_que_respondeu = resp.modelo
            m["modelo"] = resp.modelo
        uso = getattr(resp, "uso", None) or {}
        m["tokens_entrada"] += uso.get("tokens_entrada", 0)
        m["tokens_saida"] += uso.get("tokens_saida", 0)
        m["tokens_cache"] = m.get("tokens_cache", 0) + (uso.get("tokens_cache") or 0)
        m["custo_usd"] = round(m["custo_usd"] + (uso.get("custo_usd") or 0.0), 6)

        conteudo = resp.content
        mensagens.append({"role": "assistant", "content": conteudo})

        if resp.stop_reason in ("refusal", "max_tokens"):
            _revisao_manual(execucao_id, unidade_id, fase, p, f"o modelo parou com '{resp.stop_reason}'",
                            metricas(), getattr(ferr, "unidades_decididas", None))
            return execucao_id

        usos = [b for b in conteudo if b.get("type") == "tool_use"]
        if not usos:
            # Conferência: ninguém encerra com trabalho faltando.
            bloqueio = ferr.bloqueio_para_encerrar()
            if bloqueio and cobrancas < MAX_COBRANCAS:
                cobrancas += 1
                mensagens.append({"role": "user", "content": bloqueio})
                continue
            if bloqueio:
                _revisao_manual(execucao_id, unidade_id, fase, p, "o agente encerrou com trabalho faltando",
                                metricas(), getattr(ferr, "unidades_decididas", None))
                return execucao_id
            resumo = "\n".join(b["text"] for b in conteudo if b.get("type") == "text").strip()
            salvar()
            p.finalizar_execucao(execucao_id, "concluida", resumo, metricas())
            return execucao_id

        resultados: list[dict[str, Any]] = []
        pausa: dict[str, Any] | None = None
        for uso in usos:
            nome, entrada = uso["name"], uso.get("input") or {}
            ordem += 1
            inicio = time.monotonic()
            origem: str | None = None
            if nome == "pedir_humano" and pausa is None and {"unidade_id", "motivo", "pergunta"} <= set(entrada):
                pid = p.criar_pendencia(execucao_id, entrada["unidade_id"], entrada["motivo"],
                                        entrada["pergunta"], uso["id"])
                ferr.pendencias_abertas += 1
                gancho = getattr(ferr, "ao_pedir_humano", None)
                if gancho:
                    gancho()
                pausa = {"pendencia_id": pid, "tool_use_id": uso["id"]}
                p.salvar_passo(execucao_id, ordem, nome, entrada,
                               f"pendência {pid} aberta; aguardando o gerente", 0, None, False)
                continue
            try:
                texto, origem = ferr.executar(nome, entrada)
                erro = False
            except ErroFerramenta as e:
                texto, erro = str(e), True
            except TypeError as e:  # argumentos fora do esquema
                texto, erro = f"Argumentos inválidos para {nome}: {e}", True
            except Exception as e:  # falha de serviço externo não derruba a execução
                log.exception("falha na ferramenta %s", nome)
                texto, erro = (f"A ferramenta {nome} falhou agora ({type(e).__name__}). "
                               "Siga com o que já tem ou use pedir_humano."), True
            p.salvar_passo(execucao_id, ordem, nome, entrada, texto[:2000],
                           int((time.monotonic() - inicio) * 1000), origem, erro)
            r: dict[str, Any] = {"type": "tool_result", "tool_use_id": uso["id"], "content": texto}
            if erro:
                r["is_error"] = True
            resultados.append(r)

        if pausa is not None:
            salvar({"resultados_parciais": resultados, **pausa})
            p.finalizar_execucao(execucao_id, "aguardando_humano", "aguardando resposta do gerente", metricas())
            return execucao_id

        mensagens.append({"role": "user", "content": resultados})
        salvar()

    _revisao_manual(execucao_id, unidade_id, fase, p, f"o agente passou de {fase.max_iteracoes} rodadas",
                    metricas(), getattr(ferr, "unidades_decididas", None))
    return execucao_id


def executar(gatilho: Gatilho, plataforma: Plataforma, chamar: Chamador | None = None,
             execucao_id: str | None = None) -> str:
    """Fase A: avalia um gatilho. Devolve o id da execução (concluída, pausada ou em revisão).

    `execucao_id`: a rota pode criar a execução antes (plataforma.criar_execucao), devolver o id
    ao front na hora e rodar esta função numa thread de fundo passando o mesmo id.
    """
    p = _PlataformaCarimbada(plataforma, FASE_A)
    execucao_id = execucao_id or p.criar_execucao(gatilho)
    mensagens = [{"role": "user", "content": _mensagem_fase_a(gatilho, p)}]
    return _rodar(execucao_id, gatilho.unidade_id, FASE_A, mensagens,
                  Ferramentas(p, execucao_id, unidade_gatilho=gatilho.unidade_id),
                  p, chamar or modelo.chamador_padrao(FASE_A.tarefa), ordem=0, cobrancas=0)


def executar_fase_b(decisao_id: str, plataforma: Plataforma, chamar: Chamador | None = None,
                    execucao_id: str | None = None) -> str:
    """Fase B: a decisão passou a valer (médio na hora; alto ou crítico depois da aprovação)."""
    p = _PlataformaCarimbada(plataforma, FASE_B)
    decisao = p.obter_decisao(decisao_id)
    if decisao is None:
        raise ValueError(f"decisão '{decisao_id}' não existe")
    if decisao.get("status") != "vigente":
        # Freio: nada acontece para equipe e pacientes antes de a decisão valer.
        raise ValueError(f"a decisão '{decisao_id}' está '{decisao.get('status')}', não vigente")
    execucao_id = execucao_id or p.criar_execucao(
        Gatilho("fase_b", decisao["unidade_id"], decisao_id=decisao_id))
    mensagens = [{"role": "user", "content": _mensagem_fase_b(decisao, p)}]
    return _rodar(execucao_id, decisao["unidade_id"], FASE_B, mensagens,
                  FerramentasB(p, execucao_id, decisao), p, chamar or modelo.chamador_padrao(FASE_B.tarefa),
                  ordem=0, cobrancas=0, extra={"decisao_id": decisao_id})


def _mensagem_resposta(oferta: dict[str, Any], p: Plataforma) -> str:
    u = p.obter_unidade(oferta["unidade_id"])
    a = next((x for x in p.ler_agenda(oferta["unidade_id"]) if x.id == oferta["atendimento_id"]), None)
    escolha = oferta["escolha"]
    if escolha == ESCOLHA_OUTRA_CLINICA:
        resposta = "pediu para ser atendido em outra clínica próxima."
    elif escolha == ESCOLHA_NAO_CONSIGO:
        resposta = "disse que não consegue em nenhum dos horários oferecidos."
    else:
        h = next(x for x in oferta["horarios"] if x.id == escolha[len(PREFIXO_HORARIO):])
        resposta = (f"escolheu o horário de {h.inicio.astimezone(guarda.FUSO).strftime('%d/%m às %H:%M')} "
                    f"(id {h.id}).")
    linhas = [
        f"Agora: {_local(p)} (horário de Brasília).",
        f"Unidade: {u.nome} (id {u.id})." if u else f"Unidade: id {oferta['unidade_id']}.",
        (f"Atendimento: id {a.id}, {a.paciente}, {a.servico} ({a.tipo}), estava marcado para as {a.hora}, "
         f"prioridade {a.prioridade}.") if a else f"Atendimento: id {oferta['atendimento_id']}.",
        f"Oferta de remarcação {oferta['id']}: o paciente {resposta}",
        "Resolva o caso dele e deixe o aviso pronto.",
    ]
    return "\n".join(linhas)


def executar_resposta(oferta_id: str, plataforma: Plataforma, chamar: Chamador | None = None,
                      execucao_id: str | None = None) -> str:
    """O paciente respondeu a uma oferta de remarcação pelo link (docs/REMARCACAO.md).

    Freio: só roda com a oferta `respondida` e com a escolha dentro da lista fechada. Texto livre
    do paciente nunca chega ao modelo.
    """
    p = _PlataformaCarimbada(plataforma, FASE_R)
    oferta = p.obter_oferta(oferta_id)
    if oferta is None:
        raise ValueError(f"oferta '{oferta_id}' não existe")
    if oferta.get("status") != "respondida":
        raise ValueError(f"a oferta '{oferta_id}' está '{oferta.get('status')}', não respondida")
    if not escolha_valida(oferta):
        raise ValueError(f"a escolha da oferta '{oferta_id}' não é uma das opções oferecidas")
    execucao_id = execucao_id or p.criar_execucao(
        Gatilho("resposta_paciente", oferta["unidade_id"], oferta_id=oferta_id))
    mensagens = [{"role": "user", "content": _mensagem_resposta(oferta, p)}]
    return _rodar(execucao_id, oferta["unidade_id"], FASE_R, mensagens,
                  FerramentasR(p, execucao_id, oferta), p, chamar or modelo.chamador_padrao(FASE_R.tarefa),
                  ordem=0, cobrancas=0, extra={"oferta_id": oferta_id})


def expirar_pendencia(pendencia_id: str, plataforma: Plataforma) -> str:
    """O gerente não respondeu no prazo: a execução deixa de esperar e vai para revisão manual.

    Na fase A, a unidade fica com o nível da regra-guarda, marcada para alguém olhar. A plataforma
    decide o prazo e chama esta função; depois dela, a pendência não pode mais ser retomada.
    """
    pend = plataforma.obter_pendencia(pendencia_id)
    if pend is None:
        raise ValueError(f"pendência '{pendencia_id}' não existe")
    execucao_id = pend["execucao_id"]
    conversa = plataforma.carregar_conversa(execucao_id)
    if not conversa or conversa.get("pendencia_id") != pendencia_id:
        raise ValueError(f"a execução '{execucao_id}' não está aguardando esta pendência")
    fase = _FASES[conversa.get("fase", "A")]
    plataforma.salvar_conversa(execucao_id, {**conversa, "pendencia_id": None, "expirada": pendencia_id})
    _revisao_manual(execucao_id, pend.get("unidade_id") or conversa["unidade_id"], fase,
                    _PlataformaCarimbada(plataforma, fase),
                    "o gerente não respondeu à pergunta do agente no prazo", conversa.get("metricas"),
                    (conversa.get("estado") or {}).get("unidades_decididas"))
    return execucao_id


def retomar(pendencia_id: str, resposta: str, plataforma: Plataforma,
            chamar: Chamador | None = None) -> str:
    """O gerente respondeu a um pedir_humano: a mesma execução continua de onde parou."""
    pend = plataforma.obter_pendencia(pendencia_id)
    if pend is None:
        raise ValueError(f"pendência '{pendencia_id}' não existe")
    execucao_id = pend["execucao_id"]
    conversa = plataforma.carregar_conversa(execucao_id)
    if not conversa or conversa.get("pendencia_id") != pendencia_id:
        raise ValueError(f"a execução '{execucao_id}' não está aguardando esta pendência")
    fase = _FASES[conversa.get("fase", "A")]
    p = _PlataformaCarimbada(plataforma, fase)
    resultados = list(conversa["resultados_parciais"]) + [{
        "type": "tool_result", "tool_use_id": conversa["tool_use_id"],
        "content": json.dumps({"resposta_do_gerente": resposta}, ensure_ascii=False)}]
    mensagens = conversa["mensagens"] + [{"role": "user", "content": resultados}]
    extra: dict[str, Any] = {"metricas": conversa.get("metricas")}
    if fase.nome == "B":
        decisao = p.obter_decisao(conversa["decisao_id"])
        ferr: Any = FerramentasB(p, execucao_id, decisao, conversa["estado"])
        extra["decisao_id"] = conversa["decisao_id"]
    elif fase.nome == "R":
        ferr = FerramentasR(p, execucao_id, p.obter_oferta(conversa["oferta_id"]), conversa["estado"])
        extra["oferta_id"] = conversa["oferta_id"]
    else:
        ferr = Ferramentas(p, execucao_id, conversa["estado"])
    ferr.pendencias_abertas = max(0, ferr.pendencias_abertas - 1)
    # A execução volta a rodar: a tela que acompanha os passos precisa ver isso na hora.
    p.finalizar_execucao(execucao_id, "rodando", "retomada depois da resposta do gerente",
                         conversa.get("metricas"))
    return _rodar(execucao_id, conversa["unidade_id"], fase, mensagens, ferr, p,
                  chamar or modelo.chamador_padrao(fase.tarefa), ordem=conversa["ordem"],
                  cobrancas=conversa["cobrancas"], extra=extra)
