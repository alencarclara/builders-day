"""Rotas do protótipo (PLANO 2.5): relato, painel, decisões e execuções.

Datas saem no horário de Brasília (REGRAS, seção 4). Coordenadas não saem: o produto não
mostra mapa de risco (PLANO 1.6).
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta
from typing import Any, Iterator, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app import clock, servicos
from app.api import ligacao_agendada, remarcacao
from app.api.ligacao import _base
from app.limites import contar_execucao
from app.contratos import ESCOLHA_NAO_CONSIGO, Gatilho
from app.regra import placar

router = APIRouter()

Nivel = Literal["baixo", "medio", "alto", "critico"]
REPETIDO_EM = timedelta(minutes=10)  # mesmo relato dentro disso não gera nova execução
_acoes = threading.Lock()  # dois cliques em Aprovar não disparam duas fases B


def _local(valor: Any) -> Any:
    """Converte datas (datetime ou texto ISO com fuso) para o horário de Brasília, em qualquer profundidade."""
    if isinstance(valor, datetime):
        return clock.local(valor).isoformat(timespec="seconds")
    if isinstance(valor, str) and len(valor) >= 20 and valor[4] == "-" and valor[10] == "T" and valor.endswith("+00:00"):
        try:
            return clock.local(datetime.fromisoformat(valor)).isoformat(timespec="seconds")
        except ValueError:
            return valor
    if isinstance(valor, dict):
        return {k: _local(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_local(v) for v in valor]
    return valor


def _decisao_ou_404(decisao_id: str) -> dict[str, Any]:
    d = servicos.plataforma().obter_decisao(decisao_id)
    if d is None:
        raise HTTPException(404, f"decisão '{decisao_id}' não existe")
    return d


# ------------------------------------------------------------------ relato
class NovoRelato(BaseModel):
    unidade_id: str
    texto: str = Field(min_length=3, max_length=2000)
    autor: str = Field(default="", max_length=120)


@router.post("/relatos", status_code=202)
def criar_relato(r: NovoRelato, request: Request) -> dict[str, Any]:
    """O gerente (ou o jurado) escreve o que ouviu; o agente começa a investigar na hora."""
    p = servicos.plataforma()
    if p.obter_unidade(r.unidade_id) is None:
        raise HTTPException(404, f"unidade '{r.unidade_id}' não existe")
    repetido = p.execucao_de_relato_repetido(r.unidade_id, r.texto, p.agora() - REPETIDO_EM)
    if repetido:
        return {"execucao_id": repetido, "relato_id": None, "status": "repetido"}
    contar_execucao(request)
    rid = p.salvar_relato(r.unidade_id, r.texto.strip(), r.autor.strip())
    eid = servicos.iniciar_fase_a(Gatilho("relato", r.unidade_id, relato_id=rid))
    return {"execucao_id": eid, "relato_id": rid, "status": "rodando"}


# ------------------------------------------------------------------ painel
@router.get("/unidades")
def listar_unidades(todas: bool = False) -> list[dict[str, Any]]:
    """Clínicas da Família (com `todas=true`, todas as unidades do CNES carregadas). Sem coordenadas."""
    tipos = servicos.tipos()
    return [{"id": u.id, "nome": u.nome, "servicos": u.servicos, "hora_abertura": u.hora_abertura}
            for u in servicos.plataforma().listar_unidades()
            if todas or not tipos or placar._eh_clinica(u, tipos)]


@router.get("/painel")
def painel() -> dict[str, Any]:
    """Unidades que têm alguma decisão: nível que vale e o que espera o gerente."""
    p = servicos.plataforma()
    itens = []
    for unidade_id, s in p.situacao_das_unidades().items():
        u = p.obter_unidade(unidade_id)
        vigente, aguardando = s["vigente"], s["aguardando"]
        ref = aguardando or vigente
        d = p.obter_decisao(ref["decisao_id"]) if ref else None
        if aguardando and d:  # revisão manual não tem nível do agente: vale o da regra
            aguardando = {**aguardando, "nivel": d["nivel"]}
        itens.append({
            "unidade_id": unidade_id, "nome": u.nome if u else unidade_id,
            "nivel": vigente["nivel"] if vigente else None,
            "decisao_vigente_id": vigente["decisao_id"] if vigente else None,
            "aguardando_gerente": aguardando,
            "justificativa": d.get("justificativa") if d else None,
            "reavaliar_em": d.get("reavaliar_em") if d else None,
            "origem": d.get("origem_dados") if d else None,
        })
    ordem = {"critico": 0, "alto": 1, "medio": 2, "baixo": 3, None: 4}
    itens.sort(key=lambda i: (i["aguardando_gerente"] is None, ordem[i["nivel"]], i["nome"]))
    return _local({"relogio": clock.modo(), "agora": clock.agora(), "unidades": itens,
                   "pendencias": len(p.listar_pendencias())})


# ------------------------------------------------------------------ decisões
@router.get("/decisoes/{decisao_id}")
def ver_decisao(decisao_id: str) -> dict[str, Any]:
    """A decisão com o porquê: fontes, regra, passos do agente, avisos e o que o gerente fez."""
    p = servicos.plataforma()
    d = _decisao_ou_404(decisao_id)
    u = p.obter_unidade(d["unidade_id"])
    return _local({**d, "unidade_nome": u.nome if u else d["unidade_id"],
                   "passos": p.listar_passos(d["execucao_id"]),
                   "avisos": p.avisos_da_decisao(decisao_id),
                   "ofertas": remarcacao.resumo_das_ofertas(p, decisao_id),
                   "historico": p.eventos_da_decisao(decisao_id)})


class Aprovacao(BaseModel):
    gerente: str = Field(min_length=1, max_length=120)
    motivo: str = Field(default="", max_length=1000)


class Mudanca(BaseModel):
    gerente: str = Field(min_length=1, max_length=120)
    nivel: Nivel
    motivo: str = Field(min_length=3, max_length=1000)


class Descarte(BaseModel):
    gerente: str = Field(min_length=1, max_length=120)
    motivo: str = Field(min_length=3, max_length=1000)


def _exige_status(d: dict[str, Any], permitidos: tuple[str, ...]) -> None:
    if d["status"] not in permitidos:
        raise HTTPException(409, f"a decisão está '{d['status']}'; esta ação vale para: {', '.join(permitidos)}")


@router.post("/decisoes/{decisao_id}/aprovar")
def aprovar(decisao_id: str, a: Aprovacao, request: Request) -> dict[str, Any]:
    """O gerente aprova o nível proposto; o agente segue para cuidar de quem dependia da unidade."""
    with _acoes:
        d = _decisao_ou_404(decisao_id)
        _exige_status(d, ("pendente_aprovacao", "revisao_manual"))
        contar_execucao(request)
        nivel = d["nivel"] if d["status"] == "pendente_aprovacao" else (d.get("nivel_regra") or d["nivel"])
        servicos.plataforma().aprovar(decisao_id, nivel, gerente=a.gerente, motivo=a.motivo)
    return {"decisao_id": decisao_id, "status": "vigente", "nivel": nivel,
            "execucao_fase_b": servicos.iniciar_fase_b(decisao_id)}


@router.post("/decisoes/{decisao_id}/mudar")
def mudar(decisao_id: str, m: Mudanca, request: Request) -> dict[str, Any]:
    """O gerente decide outro nível; a fase B roda com o nível dele e o registro guarda os dois."""
    with _acoes:
        d = _decisao_ou_404(decisao_id)
        _exige_status(d, ("pendente_aprovacao", "revisao_manual", "vigente"))
        if d["status"] == "vigente" and m.nivel == d["nivel"]:
            raise HTTPException(409, f"a decisão já vale no nível '{m.nivel}'; escolha outro nível para mudar")
        contar_execucao(request)
        servicos.plataforma().aprovar(decisao_id, m.nivel, gerente=m.gerente, motivo=m.motivo)
    return {"decisao_id": decisao_id, "status": "vigente", "nivel": m.nivel,
            "execucao_fase_b": servicos.iniciar_fase_b(decisao_id)}


@router.post("/decisoes/{decisao_id}/descartar")
def descartar(decisao_id: str, x: Descarte) -> dict[str, Any]:
    with _acoes:
        d = _decisao_ou_404(decisao_id)
        _exige_status(d, ("pendente_aprovacao", "revisao_manual"))
        servicos.plataforma().descartar(decisao_id, gerente=x.gerente, motivo=x.motivo)
    return {"decisao_id": decisao_id, "status": "descartada"}


# ------------------------------------------------------------------ execuções
@router.get("/execucoes/{execucao_id}")
def ver_execucao(execucao_id: str) -> dict[str, Any]:
    """Estado da execução, passos do agente e decisões. O front consulta até sair de 'rodando'."""
    p = servicos.plataforma()
    e = p.obter_execucao(execucao_id)
    if e is None:
        raise HTTPException(404, f"execução '{execucao_id}' não existe")
    return _local({**e, "passos": p.listar_passos(execucao_id),
                   "decisoes": p.decisoes_da_execucao(execucao_id),
                   "avisos": p.listar_avisos(execucao_id)})


ESPERA_SSE_S = 0.5
TETO_SSE_S = 300


@router.get("/execucoes/{execucao_id}/stream")
def acompanhar(execucao_id: str) -> StreamingResponse:
    """SSE com os passos do agente ao vivo: evento `passo` a cada ferramenta e `fim` com o status."""
    p = servicos.plataforma()
    if p.obter_execucao(execucao_id) is None:
        raise HTTPException(404, f"execução '{execucao_id}' não existe")

    def eventos() -> Iterator[str]:
        ultimo, inicio = 0, time.monotonic()
        while time.monotonic() - inicio < TETO_SSE_S:
            for passo in p.listar_passos(execucao_id, depois_de=ultimo):
                ultimo = passo["id"]
                yield f"event: passo\ndata: {json.dumps(_local(passo), ensure_ascii=False)}\n\n"
            status = p.obter_execucao(execucao_id)["status"]
            if status != "rodando" and not p.listar_passos(execucao_id, depois_de=ultimo):
                yield f"event: fim\ndata: {json.dumps({'status': status})}\n\n"
                return
            yield ": ainda rodando\n\n"  # mantém a conexão viva atrás do proxy
            time.sleep(ESPERA_SSE_S)
        yield f"event: fim\ndata: {json.dumps({'status': 'tempo_esgotado'})}\n\n"

    return StreamingResponse(eventos(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ------------------------------------------------------------------ pendências (pedir_humano)
@router.get("/pendencias")
def pendencias() -> list[dict[str, Any]]:
    """Perguntas do agente que esperam o gerente."""
    p = servicos.plataforma()
    saida = []
    for x in p.listar_pendencias():
        u = p.obter_unidade(x["unidade_id"])
        saida.append({k: x[k] for k in ("id", "execucao_id", "unidade_id", "motivo", "pergunta", "criada_em")}
                     | {"unidade_nome": u.nome if u else x["unidade_id"]})
    return _local(saida)


class Resposta(BaseModel):
    gerente: str = Field(min_length=1, max_length=120)
    resposta: str = Field(min_length=1, max_length=2000)


@router.post("/pendencias/{pendencia_id}/responder", status_code=202)
def responder(pendencia_id: str, r: Resposta, request: Request) -> dict[str, Any]:
    """O gerente responde; a mesma execução do agente continua de onde parou."""
    with _acoes:
        pend = servicos.plataforma().obter_pendencia(pendencia_id)
        if pend is None:
            raise HTTPException(404, f"pendência '{pendencia_id}' não existe")
        if pend.get("resposta") is not None:
            raise HTTPException(409, "esta pergunta já foi respondida")
        contar_execucao(request)
        eid = servicos.retomar(pendencia_id, r.resposta.strip(), r.gerente.strip())
    return {"execucao_id": eid, "status": "rodando"}


# ------------------------------------------------------------------ caixa de saída
@router.get("/avisos")
def avisos() -> list[dict[str, Any]]:
    """Caixa de saída: avisos redigidos pelo agente. Pacientes são fictícios; origem "ao_vivo" só no aviso que saiu por e-mail."""
    p = servicos.plataforma()
    nomes = {u.id: u.nome for u in p.listar_unidades()}
    return _local([{**a, "unidade_nome": nomes.get(a.get("unidade_id"), a.get("unidade_id")),
                    "unidade_destino_nome": nomes.get(a.get("unidade_destino_id")) if a.get("unidade_destino_id")
                    else None, "origem": "ao_vivo" if str(a.get("envio") or "").startswith("enviado") else "simulado"}
                   for a in p.listar_todos_avisos()])


class PedidoDeEnvio(BaseModel):
    email: str = Field(min_length=5, max_length=254)


@router.post("/execucoes/{execucao_id}/enviar-avisos")
def enviar_avisos(execucao_id: str, pedido: PedidoDeEnvio, request: Request) -> dict[str, Any]:
    """Quem está testando informa o próprio e-mail e recebe os avisos reais daquela execução.

    Os pacientes são fictícios e ficam só na caixa de saída. Só saem avisos de execução concluída.
    Limite próprio de pedidos por hora, por endereço IP e no total, porque o deploy é aberto.
    """
    from app import envio
    from app.limites import limitador_de_envio

    if servicos.plataforma().obter_execucao(execucao_id) is None:
        raise HTTPException(404, "execução não encontrada")
    if not envio.email_valido(pedido.email.strip()):
        raise HTTPException(422, "endereço de e-mail inválido")
    limitador_de_envio.registrar(request.client.host if request.client else "desconhecido")
    return envio.enviar_avisos(servicos.plataforma(), execucao_id, pedido.email.strip())


# ------------------------------------------------------------------ Validação (24/01/2025)
ROTULO_REPLAY = "REPLAY · 24/01/2025 · relógio simulado · dado histórico"


@router.get("/replay/placar")
def placar_validacao() -> dict[str, Any]:
    """Placar contra o gabarito da CNN: a regra (calculada agora) e o último backtest do agente.

    Cada um roda com o próprio relógio simulado às 07:00 de 24/01/2025; o relógio do serviço
    continua ao vivo para quem estiver testando o relato.
    """
    p = servicos.plataforma()
    regra = {**placar.placar_do_dia(), "executado_em": clock.agora(), "origem": "historico"}
    agente = p.ultimo_backtest()
    if agente is None:  # o resultado gravado pelo time, até alguém rodar de novo no deploy
        arquivo = placar.dados_dir() / "placar_agente_2025-01-24.json"
        agente = json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else None
    return _local({"rotulo": ROTULO_REPLAY, "regra": regra, "agente": agente,
                   "backtest": servicos.estado_backtest()})


@router.post("/replay/backtest", status_code=202)
def rodar_backtest(request: Request) -> dict[str, Any]:
    """Roda o agente de verdade em 24/01/2025 (leva minutos). Acompanhe por GET /replay/placar."""
    if servicos.estado_backtest()["rodando"]:
        raise HTTPException(409, "o backtest já está rodando; acompanhe por GET /replay/placar")
    contar_execucao(request)
    servicos.iniciar_backtest()
    return {"status": "rodando", "rotulo": ROTULO_REPLAY}


# ------------------------------------------------------------------ exportação para auditoria
COLUNAS_CSV = ["decisao_id", "criada_em", "unidade_id", "unidade_nome", "status", "nivel", "nivel_agente",
               "nivel_regra", "regra_id", "regra_versao", "diverge_da_regra", "divergencia_da_regra",
               "justificativa", "acoes", "ids_tiroteios", "ids_relatos", "gerente", "motivo_gerente",
               "decidido_em", "origem_dados", "modelo", "provedor", "prompt_versao", "execucao_id"]


@router.get("/decisoes.csv")
def exportar_decisoes() -> StreamingResponse:
    """Todas as decisões, uma por linha, com o que o agente propôs e o que o gerente fez."""
    import csv
    import io
    p = servicos.plataforma()
    nomes = {u.id: u.nome for u in p.listar_unidades()}
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUNAS_CSV, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for d in _local(p.todas_decisoes()):
        w.writerow({**d, "decisao_id": d["id"], "unidade_nome": nomes.get(d["unidade_id"], ""),
                    **{k: ";".join(map(str, d.get(k) or [])) for k in ("acoes", "ids_tiroteios", "ids_relatos")}})
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=decisoes.csv"})


# ------------------------------------------------------------------ agenda da clínica (gerente)
@router.get("/unidades/{unidade_id}/agenda")
def agenda_da_unidade(unidade_id: str, request: Request) -> dict[str, Any]:
    """Agenda do dia da clínica para o gerente: situação de cada paciente e a remarcação, se houve.

    Junta a agenda fictícia com as ofertas de remarcação da fase B (docs/REMARCACAO.md): o link enviado,
    o que o paciente escolheu e o que o agente fez com a escolha.
    """
    p = servicos.plataforma()
    u = p.obter_unidade(unidade_id)
    if u is None:
        raise HTTPException(404, f"unidade '{unidade_id}' não existe")
    itens, base = [], _base(request)
    vigente = p.decisao_vigente(unidade_id)
    nivel = vigente.nivel if vigente else "baixo"
    for a in p.ler_agenda(unidade_id):
        ofertas = p.ofertas_do_atendimento(a.id)
        ultima = ofertas[-1] if ofertas else None
        resultado = (ultima or {}).get("resultado") or {}
        if not isinstance(resultado, dict):
            resultado = {"tipo": str(resultado)}
        # encaminhado hoje a outra unidade: o aviso ao paciente leva a unidade de destino
        destino_id = next((x.get("unidade_destino_id") for x in reversed(p.avisos_do_atendimento(a.id))
                           if x.get("unidade_destino_id")), None)
        destino = p.obter_unidade(destino_id) if destino_id else None
        itens.append({
            "id": a.id, "paciente": a.paciente, "tipo": a.tipo, "servico": a.servico, "hora": a.hora,
            "prioridade": a.prioridade, "microarea": a.microarea, "situacao": a.status,
            # quem perde o atendimento com o nível que vale (mesma regra da fase B):
            # médio para só as atividades externas; alto e crítico, a unidade inteira
            "afetado": nivel in ("alto", "critico") or (nivel == "medio" and a.tipo == "visita"),
            "encaminhado_para": destino.nome if destino else None,
            # o paciente não pôde nenhum horário: o agente passou o caso para a equipe da unidade
            "com_a_equipe": resultado.get("tipo") == "equipe" or (ultima or {}).get("escolha") == ESCOLHA_NAO_CONSIGO,
            "remarcacao": None if ultima is None else {
                "oferta_id": ultima["id"], "estado": ultima["status"], "escolha": ultima.get("escolha"),
                "resultado": resultado.get("tipo"), "novo_horario": resultado.get("inicio"),
                "link": p.url_da_oferta(ultima["token"]) if ultima.get("token") else None,
            },
            "ligacao_agendada": ligacao_agendada.resumo(p, a.id, base),  # docs/LIGACAO.md, ligação agendada
        })
    return _local({"unidade_id": unidade_id, "nome": u.nome, "nivel": nivel, "origem": "sintetico", "atendimentos": itens})


# ------------------------------------------------------------------ pedido do gerente (gatilho "manual")
class PedidoAvaliacao(BaseModel):
    unidade_id: str
    gerente: str = Field(default="", max_length=120)
    observacao: str = Field(default="", max_length=500)


@router.post("/avaliacao/rodar", status_code=202)
def pedir_avaliacao(x: PedidoAvaliacao, request: Request) -> dict[str, Any]:
    """O gerente pede uma avaliação da unidade agora. Entra no limite de custo."""
    p = servicos.plataforma()
    if p.obter_unidade(x.unidade_id) is None:
        raise HTTPException(404, f"unidade '{x.unidade_id}' não existe")
    contar_execucao(request)
    quem = f"Pedido do gerente {x.gerente}".strip() if x.gerente else "Pedido do gerente"
    obs = quem + (f": {x.observacao}" if x.observacao else ".")
    eid = servicos.iniciar_fase_a(Gatilho("manual", x.unidade_id, observacao=obs))
    return {"execucao_id": eid, "status": "rodando"}
