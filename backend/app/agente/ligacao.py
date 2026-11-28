"""Conversa por voz com o paciente: a unidade fechou e o agente liga para quem perde o atendimento.

O canal (telefone pelo Twilio, voz no navegador, texto) fica fora daqui: entra a fala do paciente já em
texto e sai a fala do agente em texto.

    iniciar(atendimento_id, decisao_id, plataforma)  -> {"ligacao_id", "fala", "encerrada"}
    responder(ligacao_id, fala_do_paciente, plataforma) -> {"fala", "encerrada", "resultado"}
    estado(ligacao_id, plataforma) -> transcrição e resultado
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

from app.agente import modelo
from app.agente.modelo import Chamador, ErroModelo
from app.contratos import Gatilho, Plataforma
from app.ferramentas import ErroFerramenta
from app.ferramentas.fase_b import nome_para_paciente
from app.ferramentas.ligacao import DEFINICOES_L, FerramentasL
from app.regra import guarda

log = logging.getLogger("ligacao")

PROMPT = (Path(__file__).parent / "prompts" / "ligacao.md").read_text(encoding="utf-8")
PROMPT_VERSAO = "ligacao-v1"
TAREFA = "ligacao"
MAX_RODADAS_POR_TURNO = 6   # chamadas ao modelo para produzir uma fala
MAX_TURNOS = 16             # falas do paciente numa ligação
FALA_DE_CONTINGENCIA = ("Desculpe, estou com um problema para continuar esta ligação. A equipe da unidade vai "
                        "procurar você para resolver o seu atendimento. Obrigada.")


def _carregar(ligacao_id: str, p: Plataforma) -> dict[str, Any]:
    conversa = p.carregar_conversa(ligacao_id)
    if not conversa or conversa.get("fase") != "L":
        raise ValueError(f"ligação '{ligacao_id}' não existe")
    return conversa


def _ferramentas(conversa: dict[str, Any], ligacao_id: str, p: Plataforma) -> FerramentasL:
    decisao = p.obter_decisao(conversa["decisao_id"])
    return FerramentasL(p, ligacao_id, decisao, conversa["atendimento_id"], conversa.get("estado"))


def _encerrar_com_a_equipe(ferr: FerramentasL, motivo: str) -> None:
    """Qualquer falha termina com a equipe avisada: nenhum paciente fica sem saída."""
    try:
        if not ferr.resultado:
            ferr._l_passar_para_equipe(motivo)
    except Exception:
        log.exception("não foi possível registrar o recado para a equipe")
        ferr.resultado = ferr.resultado or "equipe"
    ferr.encerrada, ferr.resumo = True, ferr.resumo or motivo


def _turno(ligacao_id: str, conversa: dict[str, Any], p: Plataforma, chamar: Chamador) -> str:
    """Roda o modelo até ele produzir a próxima fala. Devolve o texto a ser dito."""
    mensagens, ferr = conversa["mensagens"], _ferramentas(conversa, ligacao_id, p)
    m = conversa["metricas"]
    inicio, fala = time.monotonic(), ""
    for _ in range(MAX_RODADAS_POR_TURNO):
        try:
            resp = chamar(PROMPT, mensagens, DEFINICOES_L)
        except ErroModelo as e:
            log.warning("ligação %s: falha do modelo (%s)", ligacao_id, e)
            _encerrar_com_a_equipe(ferr, "A ligação automática falhou antes de resolver o caso.")
            fala = FALA_DE_CONTINGENCIA
            break
        m["chamadas_modelo"] += 1
        uso = getattr(resp, "uso", None) or {}
        m["tokens_entrada"] += uso.get("tokens_entrada", 0)
        m["tokens_saida"] += uso.get("tokens_saida", 0)
        m["custo_usd"] = round(m["custo_usd"] + (uso.get("custo_usd") or 0.0), 6)
        if getattr(resp, "modelo", ""):
            m["modelo"] = resp.modelo
        mensagens.append({"role": "assistant", "content": resp.content})
        usos = [b for b in resp.content if b.get("type") == "tool_use"]
        if not usos:
            fala = " ".join(b["text"] for b in resp.content if b.get("type") == "text").strip()
            break
        resultados = []
        for uso_f in usos:
            conversa["ordem"] += 1
            t0 = time.monotonic()
            try:
                texto, origem = ferr.executar(uso_f["name"], uso_f.get("input") or {})
                erro = False
            except ErroFerramenta as e:
                texto, origem, erro = str(e), None, True
            except TypeError as e:
                texto, origem, erro = f"Argumentos inválidos para {uso_f['name']}: {e}", None, True
            except Exception as e:
                log.exception("ligação %s: falha na ferramenta %s", ligacao_id, uso_f["name"])
                texto, origem, erro = (f"A ferramenta falhou agora ({type(e).__name__}). Se não der para seguir, "
                                       "use passar_para_equipe."), None, True
            p.salvar_passo(ligacao_id, conversa["ordem"], uso_f["name"], uso_f.get("input") or {}, texto[:2000],
                           int((time.monotonic() - t0) * 1000), origem, erro)
            r: dict[str, Any] = {"type": "tool_result", "tool_use_id": uso_f["id"], "content": texto}
            if erro:
                r["is_error"] = True
            resultados.append(r)
        mensagens.append({"role": "user", "content": resultados})
    else:
        _encerrar_com_a_equipe(ferr, "A ligação automática não conseguiu concluir o atendimento do paciente.")
        fala = FALA_DE_CONTINGENCIA
    if not fala:
        fala = "Desculpe, não entendi. Você pode repetir?" if not ferr.encerrada else "Obrigada. Até logo."
    m["duracao_s"] = round(m["duracao_s"] + time.monotonic() - inicio, 1)
    conversa["estado"] = ferr.exportar_estado()
    conversa["transcricao"].append({"quem": "agente", "texto": fala})
    conversa["encerrada"] = ferr.encerrada
    p.salvar_conversa(ligacao_id, conversa)
    if ferr.encerrada:
        p.finalizar_execucao(ligacao_id, "concluida", f"Ligação ao paciente: {ferr.resultado}. {ferr.resumo}".strip(), m)
    return fala


def iniciar(atendimento_id: str, decisao_id: str, plataforma: Plataforma, chamar: Chamador | None = None,
            execucao_id: str | None = None) -> dict[str, Any]:
    """Abre a ligação e devolve a primeira fala do agente. A decisão precisa estar valendo."""
    p = plataforma
    decisao = p.obter_decisao(decisao_id)
    if decisao is None:
        raise ValueError(f"decisão '{decisao_id}' não existe")
    if decisao.get("status") != "vigente" or decisao.get("nivel") not in ("alto", "critico"):
        # Freio: só se liga para avisar de fechamento que o gerente já aprovou.
        raise ValueError("só há ligação quando a unidade está em nível alto ou crítico, com a decisão valendo")
    unidade = p.obter_unidade(decisao["unidade_id"])
    atendimento = next((a for a in p.ler_agenda(decisao["unidade_id"]) if a.id == atendimento_id), None)
    if unidade is None or atendimento is None:
        raise ValueError(f"atendimento '{atendimento_id}' não está na agenda da unidade")
    ligacao_id = execucao_id or p.criar_execucao(
        Gatilho("ligacao", unidade.id, decisao_id=decisao_id, observacao=f"atendimento {atendimento_id}"))
    agora = p.agora().astimezone(guarda.FUSO)
    contexto = "\n".join([
        f"Agora: {agora.strftime('%d/%m/%Y, %H:%M')} (horário de Brasília).",
        f"Unidade: {nome_para_paciente(unidade)}.",
        f"Situação da unidade: nível {decisao['nivel']}, por avaliação de segurança. "
        + ("A abertura foi adiada ou a unidade fechou temporariamente." if decisao["nivel"] == "alto"
           else "A unidade está fechada hoje."),
        f"Paciente: {atendimento.paciente} (dado fictício de demonstração).",
        f"Atendimento afetado: {atendimento.servico}, hoje às {atendimento.hora}"
        + (" (visita domiciliar)." if atendimento.tipo == "visita" else ", na unidade.")
        + (" Prioridade alta." if atendimento.prioridade == "alta" else ""),
        "A ligação foi atendida. Comece.",
    ])
    conversa = {
        "fase": "L", "atendimento_id": atendimento_id, "decisao_id": decisao_id, "unidade_id": unidade.id,
        "mensagens": [{"role": "user", "content": contexto}], "estado": None, "ordem": 0, "turnos": 0,
        "transcricao": [], "encerrada": False, "prompt_versao": PROMPT_VERSAO,
        "metricas": {"chamadas_modelo": 0, "tokens_entrada": 0, "tokens_saida": 0, "custo_usd": 0.0, "duracao_s": 0.0},
    }
    fala = _turno(ligacao_id, conversa, p, chamar or modelo.chamador_padrao(TAREFA))
    return {"ligacao_id": ligacao_id, "fala": fala, "encerrada": conversa["encerrada"]}


def responder(ligacao_id: str, fala_do_paciente: str, plataforma: Plataforma,
              chamar: Chamador | None = None) -> dict[str, Any]:
    """O paciente falou: devolve a próxima fala do agente."""
    p = plataforma
    conversa = _carregar(ligacao_id, p)
    if conversa["encerrada"]:
        return {"fala": "", "encerrada": True, "resultado": (conversa.get("estado") or {}).get("resultado", "")}
    texto = " ".join((fala_do_paciente or "").split())[:600]
    conversa["turnos"] += 1
    conversa["transcricao"].append({"quem": "paciente", "texto": texto})
    if conversa["turnos"] > MAX_TURNOS:
        ferr = _ferramentas(conversa, ligacao_id, p)
        _encerrar_com_a_equipe(ferr, "A ligação passou do limite de falas sem resolver o caso.")
        conversa["estado"], conversa["encerrada"] = ferr.exportar_estado(), True
        conversa["transcricao"].append({"quem": "agente", "texto": FALA_DE_CONTINGENCIA})
        p.salvar_conversa(ligacao_id, conversa)
        p.finalizar_execucao(ligacao_id, "concluida", "Ligação ao paciente: equipe. Limite de falas.", conversa["metricas"])
        return {"fala": FALA_DE_CONTINGENCIA, "encerrada": True, "resultado": ferr.resultado}
    conversa["mensagens"].append({"role": "user", "content": (
        "Fala do paciente, transcrita por reconhecimento de voz (pode ter erros): "
        + (f"«{texto}»" if texto else "(silêncio: nada foi ouvido)"))})
    fala = _turno(ligacao_id, conversa, p, chamar or modelo.chamador_padrao(TAREFA))
    return {"fala": fala, "encerrada": conversa["encerrada"],
            "resultado": (conversa.get("estado") or {}).get("resultado", "")}


def estado(ligacao_id: str, plataforma: Plataforma) -> dict[str, Any]:
    conversa = _carregar(ligacao_id, plataforma)
    e = conversa.get("estado") or {}
    return {"ligacao_id": ligacao_id, "atendimento_id": conversa["atendimento_id"], "encerrada": conversa["encerrada"],
            "resultado": e.get("resultado", ""), "detalhe": e.get("detalhe", {}), "resumo": e.get("resumo", ""),
            "transcricao": conversa["transcricao"], "metricas": conversa["metricas"], "origem": "sintetico"}
