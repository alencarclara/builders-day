"""Backtest do agente em 24/01/2025: o que ele propõe contra o que as unidades fizeram de fato.

Complementa `app.regra.placar` (regra x gabarito, determinístico). Usa os mesmos arquivos de data/
e as mesmas unidades (as citadas pela imprensa e as vizinhas de controle). Tudo é `origem: historico`.
Limite a dizer em voz alta: é um dia e seis unidades, tirados da imprensa. Prova o mecanismo.

    rodar_agente()                  -> roda a fase A de verdade (gasta crédito; minutos)
    comentar_erros(placar_regra)    -> o agente lê os erros e sugere ajuste na regra, sem aplicar
"""
from __future__ import annotations

import json
from datetime import datetime, time, timezone
from typing import Any

from app.agente import loop, modelo
from app.agente.modelo import Chamador
from app.contratos import ORDEM_NIVEL, Gatilho, Plataforma, Tiroteio, Unidade
from app.regra import guarda, placar as placar_regra

MAX_CONTROLES = 8  # as vizinhas de controle mais próximas de algum tiroteio; o resto fica só com a regra


def hora_de_referencia() -> datetime:
    """07:00 de 24/01/2025, horário de Brasília: a abertura das unidades."""
    return datetime.combine(placar_regra.DIA, time(7, 0), guarda.FUSO).astimezone(timezone.utc)


def plataforma_historica(unidades: list[Unidade], tiroteios: list[Tiroteio]) -> Plataforma:
    """Banco em memória só com as unidades do backtest e os tiroteios do dia, relógio parado nas 07:00."""
    from app.db.plataforma import PlataformaSQLite  # import tardio: o agente não depende do banco

    ref = hora_de_referencia()
    p = PlataformaSQLite(":memory:", agora=lambda: ref)
    p.inserir_unidades(unidades)
    p.inserir_tiroteios(tiroteios, "historico")
    return p


class _Historica:
    """Embrulha a plataforma do backtest: rotula a origem e anota o que o agente registra."""

    def __init__(self, p: Plataforma):
        self._p = p
        self.decisoes: dict[str, dict[str, Any]] = {}
        self.perguntas: dict[str, str] = {}

    def __getattr__(self, nome: str) -> Any:
        return getattr(self._p, nome)

    def buscar_tiroteios(self, lat, lon, raio_m, desde, ate):
        achados, _ = self._p.buscar_tiroteios(lat, lon, raio_m, desde, ate)
        return achados, "historico"

    def salvar_decisao(self, decisao: dict[str, Any]) -> str:
        self.decisoes.setdefault(decisao["unidade_id"], decisao)  # vale a primeira de cada unidade
        return self._p.salvar_decisao(decisao)

    def criar_pendencia(self, execucao_id, unidade_id, motivo, pergunta, tool_use_id):
        self.perguntas.setdefault(unidade_id, pergunta)
        return self._p.criar_pendencia(execucao_id, unidade_id, motivo, pergunta, tool_use_id)


def _alvos(regra: dict[str, Any], max_controles: int | None) -> list[dict[str, Any]]:
    """As citadas, mais os controles com tiroteio mais perto (os casos difíceis para o agente)."""
    citadas = [x for x in regra["unidades"] if not x["controle"]]
    controles = sorted((x for x in regra["unidades"] if x["controle"]),
                       key=lambda x: x["tiroteio_mais_perto_m"] if x["tiroteio_mais_perto_m"] is not None else 1e9)
    return citadas + (controles if max_controles is None else controles[:max_controles])


def rodar_agente(plataforma: Plataforma | None = None, chamar: Chamador | None = None,
                 regra: dict[str, Any] | None = None, max_controles: int | None = MAX_CONTROLES,
                 unidades: list[Unidade] | None = None, tiroteios: list[Tiroteio] | None = None) -> dict[str, Any]:
    """Roda a fase A, de verdade, às 07:00 de 24/01/2025, e compara com o gabarito.

    Uma execução por unidade ainda sem decisão; vizinhas decididas na mesma execução não rodam de novo.
    Sem argumentos, usa os arquivos de data/ e um banco em memória. Leva minutos: rode em segundo plano
    e grave o resultado com `executado_em`.
    """
    if regra is None:
        regra = placar_regra.placar_do_dia()
    alvos = _alvos(regra, max_controles)
    if plataforma is None:
        if unidades is None:
            unidades, _ = placar_regra.carregar_unidades()
        ids = {x["unidade_id"] for x in alvos}
        plataforma = plataforma_historica([u for u in unidades if u.id in ids],
                                          tiroteios if tiroteios is not None else placar_regra.carregar_tiroteios())
    p = _Historica(plataforma)

    execucoes = 0
    for x in alvos:
        uid = x["unidade_id"]
        if uid in p.decisoes or uid in p.perguntas:
            continue
        loop.executar(Gatilho("manual", uid, observacao="Avaliação diária de risco, antes da abertura."), p, chamar)
        execucoes += 1

    linhas = []
    for x in alvos:
        uid, esperado = x["unidade_id"], x["nivel_esperado"]
        d = p.decisoes.get(uid)
        nivel = d.get("nivel_agente") if d else None
        if nivel:
            detalhe, divergiu = d["justificativa"], bool(d.get("diverge_da_regra"))
            motivo_divergencia = d.get("divergencia_da_regra", "")
        elif uid in p.perguntas:
            detalhe, divergiu, motivo_divergencia = f"Perguntou ao gerente: {p.perguntas[uid]}", False, ""
        else:
            detalhe, divergiu, motivo_divergencia = "Revisão manual: o agente não concluiu.", False, ""
        erro = ORDEM_NIVEL[nivel] - ORDEM_NIVEL[esperado] if nivel else None
        linhas.append({
            "unidade_id": uid, "nome": x["nome"], "controle": x["controle"],
            "acao_observada": x["acao_observada"], "nivel_esperado": esperado,
            "nivel_regra": x["nivel_regra"], "regra_id": x["regra_id"],
            "nivel_agente": nivel, "acertou": erro == 0, "erro_niveis": erro,
            "divergiu_da_regra": divergiu, "motivo_da_divergencia": motivo_divergencia,
            "justificativa": detalhe, "tiroteio_mais_perto_m": x["tiroteio_mais_perto_m"],
        })

    cit = [x for x in linhas if not x["controle"]]
    ctl = [x for x in linhas if x["controle"]]
    return {
        "quem": "agente", "dia": regra["dia"], "origem": "historico",
        "hora_de_referencia": hora_de_referencia().astimezone(guarda.FUSO).isoformat(timespec="minutes"),
        "executado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "modelo": modelo.modelo_configurado(), "provedor": modelo.provedor(),
        "prompt_versao": loop.FASE_A.prompt_versao, "versao_regra": regra["versao_regra"],
        "execucoes": execucoes,
        "citadas_acerto_exato": sum(x["acertou"] for x in cit),
        "citadas_ate_um_nivel": sum(x["erro_niveis"] is not None and abs(x["erro_niveis"]) <= 1 for x in cit),
        "citadas_total": len(cit),
        "controle_em_baixo": sum(x["acertou"] for x in ctl), "controle_total": len(ctl),
        "erros_para_baixo": sum(x["erro_niveis"] is not None and x["erro_niveis"] < 0 for x in linhas),
        "sem_resposta": sum(x["nivel_agente"] is None for x in linhas),
        "regra_nas_mesmas_unidades": {
            "citadas_acerto_exato": sum(x["nivel_regra"] == x["nivel_esperado"] for x in cit),
            "controle_em_baixo": sum(x["nivel_regra"] == x["nivel_esperado"] for x in ctl),
            "erros_para_baixo": sum(ORDEM_NIVEL[x["nivel_regra"]] < ORDEM_NIVEL[x["nivel_esperado"]] for x in linhas),
        },
        "fonte_gabarito": regra.get("fonte_gabarito", ""),
        "limite": "Um dia e seis unidades, tirados da imprensa. Prova o mecanismo, não a taxa de acerto.",
        "unidades": linhas,
    }


def _eventos_proximos(u: Unidade, tiroteios: list[Tiroteio], ref: datetime,
                      raio_m: float = 3000, horas: float = 12) -> list[dict[str, Any]]:
    """Os tiroteios mais próximos antes da hora de referência: o que permite achar a causa de um erro."""
    itens = []
    for t in tiroteios:
        atras = (ref - t.quando).total_seconds() / 3600
        d = guarda.distancia_m(u.lat, u.lon, t.lat, t.lon)
        if 0 <= atras <= horas and d <= raio_m:
            itens.append({"distancia_m": round(d), "hora": t.quando.astimezone(guarda.FUSO).strftime("%H:%M"),
                          "horas_antes_da_referencia": round(atras, 1),
                          "acao_policial": t.acao_policial, "vitimas": t.vitimas})
    return sorted(itens, key=lambda i: i["distancia_m"])[:6]


_PROMPT_COMENTARIO = """Você analisa o resultado de um backtest do copiloto do Programa Acesso. A regra-guarda é uma proposta do time, com limites fixos de distância e tempo, que a Secretaria Municipal de Saúde vai calibrar. Você recebe os limites atuais e o placar de um dia: o que a regra previu para cada unidade, o que a unidade fez de fato e os tiroteios mais próximos de cada uma.

Escreva para quem mantém a regra, em português simples:
1. Em duas ou três frases, o que o placar mostra.
2. Para cada erro, a causa mais provável a partir dos dados (distância, horário, tipo de registro).
3. No máximo duas sugestões concretas de ajuste nos limites, cada uma com o efeito esperado nos acertos e o risco que traz (por exemplo, unidades de controle subindo de nível).
Trate erro para baixo (prever menos risco do que houve) como mais grave que erro para cima.
Seja honesto sobre o tamanho da amostra: é um dia e seis unidades, e as unidades de controle são uma suposição (a imprensa pode só não tê-las citado). Você sugere; quem decide é a Secretaria."""


def comentar_erros(regra: dict[str, Any] | None = None, chamar: Chamador | None = None,
                   unidades: list[Unidade] | None = None,
                   tiroteios: list[Tiroteio] | None = None) -> dict[str, Any]:
    """O agente lê os erros do placar da regra e sugere ajuste nos limites. Não aplica nada."""
    if regra is None:
        regra = placar_regra.placar_do_dia()
    if unidades is None:
        unidades, _ = placar_regra.carregar_unidades()
    if tiroteios is None:
        tiroteios = placar_regra.carregar_tiroteios()
    por_id = {u.id: u for u in unidades}
    ref = hora_de_referencia()

    def linha(x: dict[str, Any]) -> dict[str, Any]:
        return {"unidade": x["nome"], "controle": x["controle"], "o_que_fez": x["acao_observada"],
                "esperado": x["nivel_esperado"], "regra": x["nivel_regra"], "regra_id": x["regra_id"],
                "tiroteios_mais_proximos": _eventos_proximos(por_id[x["unidade_id"]], tiroteios, ref)
                if x["unidade_id"] in por_id else []}

    erros = [linha(x) for x in regra["unidades"] if not x["acertou"]]
    acertos_citadas = [linha(x) for x in regra["unidades"] if x["acertou"] and not x["controle"]]
    controles_perto = sorted((linha(x) for x in regra["unidades"] if x["acertou"] and x["controle"]),
                             key=lambda l: l["tiroteios_mais_proximos"][0]["distancia_m"]
                             if l["tiroteios_mais_proximos"] else 1e9)[:6]
    conteudo = json.dumps({
        "limites_atuais": guarda.carregar_config(),
        "hora_de_referencia": ref.astimezone(guarda.FUSO).isoformat(timespec="minutes"),
        "resumo": {k: regra[k] for k in ("citadas_acerto_exato", "citadas_ate_um_nivel", "citadas_total",
                                         "controle_em_baixo", "controle_total")},
        "erros": erros, "acertos_entre_as_citadas": acertos_citadas,
        "controles_certos_com_tiroteio_mais_perto": controles_perto,
    }, ensure_ascii=False)
    resp = (chamar or modelo.chamador_padrao("comentario"))(_PROMPT_COMENTARIO, [{"role": "user", "content": conteudo}], [])
    texto = "\n".join(b["text"] for b in resp.content if b.get("type") == "text").strip()
    return {"comentario": texto, "sobre": "regra-guarda", "versao_regra": regra["versao_regra"],
            "erros_analisados": len(erros), "origem": "historico", "aplicado": False,
            "modelo": resp.modelo or modelo.modelo_configurado("comentario"),
            "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds")}
