"""Backtest de 24/01/2025: a regra e o agente contra o que as unidades fizeram de fato.

Dados em data/validacao/ (gerados por scripts/preparar_validacao.py). Tudo aqui é `origem: historico`.
Limite a dizer em voz alta: é um dia e seis unidades, tirados da imprensa. Prova o mecanismo.

    placar_da_regra(dados)                 -> determinístico, instantâneo
    rodar_agente(dados, plataforma)        -> chama o modelo de verdade (gasta crédito)
    comentar_erros(placar)                 -> o agente lê os erros e sugere ajuste na regra, sem aplicar
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.agente import loop, modelo
from app.agente.modelo import Chamador
from app.contratos import ORDEM_NIVEL, Gatilho, Plataforma, Tiroteio, Unidade
from app.regra import guarda

PASTA = Path(__file__).resolve().parents[3] / "data" / "validacao"
DIA = (2025, 1, 24)
SERVICOS_PADRAO = ["pre-natal", "vacina", "curativo"]


@dataclass
class Dados:
    unidades: list[Unidade]
    grupo: dict[str, str]            # unidade_id -> "gabarito" | "controle"
    tiroteios: list[Tiroteio]
    gabarito: dict[str, dict[str, str]]  # unidade_id -> {nivel, fato, fonte}
    hora_ref: datetime               # horário de abertura do dia, em UTC
    z_e_brasilia: bool
    fontes: dict[str, str] = field(default_factory=dict)


def carregar(pasta: Path = PASTA, z_e_brasilia: bool = True, hora_local: str = "07:00") -> Dados:
    """z_e_brasilia: o campo `date` do Fogo Cruzado vem com sufixo Z, mas a documentação diz horário
    de Brasília. True trata o horário como local (acrescenta 3h ao valor lido como UTC)."""
    unidades, grupo = [], {}
    with open(pasta / "unidades.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            unidades.append(Unidade(r["id"], r["nome"], float(r["lat"]), float(r["lon"]), list(SERVICOS_PADRAO)))
            grupo[r["id"]] = r["grupo"]
    gabarito = {}
    with open(pasta / "gabarito.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            gabarito[r["unidade_id"]] = {"nivel": r["nivel_equivalente"], "fato": r["o_que_aconteceu"],
                                         "fonte": r["fonte"]}
    bruto = json.loads(next(pasta.glob("tiroteios_*.json")).read_text(encoding="utf-8"))
    desloc = timedelta(hours=3) if z_e_brasilia else timedelta(0)
    tiroteios = [Tiroteio(t["id"], datetime.fromisoformat(t["quando_como_veio"]) + desloc, t["lat"], t["lon"],
                          bool(t["acao_policial"]), int(t["vitimas"])) for t in bruto["tiroteios"]]
    h, m = (int(x) for x in hora_local.split(":"))
    hora_ref = datetime(*DIA, h, m, tzinfo=guarda.FUSO).astimezone(timezone.utc)
    return Dados(unidades, grupo, tiroteios, gabarito, hora_ref, z_e_brasilia,
                 {"tiroteios": bruto.get("fonte", ""), "unidades": "OpenStreetMap/Nominatim",
                  "gabarito": next(iter(gabarito.values()))["fonte"] if gabarito else ""})


def _esperado(dados: Dados, unidade_id: str) -> str:
    """Unidade de controle (vizinha não citada na reportagem) deveria ficar em baixo."""
    g = dados.gabarito.get(unidade_id)
    return g["nivel"] if g else "baixo"


def _linha(dados: Dados, u: Unidade, previsto: str | None, detalhe: str) -> dict[str, Any]:
    esperado = _esperado(dados, u.id)
    return {
        "unidade_id": u.id, "unidade": u.nome, "grupo": dados.grupo.get(u.id, "controle"),
        "esperado": esperado, "previsto": previsto, "detalhe": detalhe,
        "acertou": previsto == esperado,
        "erro_para_baixo": previsto is not None and ORDEM_NIVEL[previsto] < ORDEM_NIVEL[esperado],
    }


def _resumo(dados: Dados, linhas: list[dict[str, Any]], quem: str) -> dict[str, Any]:
    gab = [x for x in linhas if x["grupo"] == "gabarito"]
    ctl = [x for x in linhas if x["grupo"] == "controle"]
    return {
        "quem": quem, "origem": "historico", "dia": "2025-01-24",
        "hora_de_referencia": dados.hora_ref.astimezone(guarda.FUSO).isoformat(timespec="minutes"),
        "leitura_do_horario": "horário de Brasília" if dados.z_e_brasilia else "UTC",
        "executado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "gabarito_acertos": sum(x["acertou"] for x in gab), "gabarito_total": len(gab),
        "controle_acertos": sum(x["acertou"] for x in ctl), "controle_total": len(ctl),
        "erros_para_baixo": sum(x["erro_para_baixo"] for x in linhas),
        "sem_resposta": sum(x["previsto"] is None for x in linhas),
        "fontes": dados.fontes,
        "limite": "Um dia e seis unidades, tirados da imprensa. Prova o mecanismo, não a taxa de acerto.",
        "linhas": linhas,
    }


def placar_da_regra(dados: Dados, config: dict[str, Any] | None = None) -> dict[str, Any]:
    linhas = []
    for u in dados.unidades:
        r = guarda.avaliar(u, dados.tiroteios, [], dados.hora_ref, config)
        linhas.append(_linha(dados, u, r.nivel, f"{r.regra_id}: {r.descricao}" if r.evidencias else r.regra_id))
    p = _resumo(dados, linhas, "regra-guarda")
    p["regra_versao"] = str((config or guarda.carregar_config())["versao"])
    return p


class _Historica:
    """Embrulha a plataforma do backtest: rotula a origem e anota as decisões que o agente registra."""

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


def rodar_agente(dados: Dados, plataforma: Plataforma, chamar: Chamador | None = None,
                 so_unidades: list[str] | None = None) -> dict[str, Any]:
    """Roda a fase A, de verdade, no horário de abertura de 24/01/2025.

    `plataforma` já vem carregada com as unidades e os tiroteios de `dados` e com o relógio em
    `dados.hora_ref` (quem monta é a plataforma, ou tests/ no caso dos testes). Uma execução por
    unidade ainda sem decisão; unidades vizinhas decididas na mesma execução não rodam de novo.
    """
    p = _Historica(plataforma)
    alvo = [u for u in dados.unidades if so_unidades is None or u.id in so_unidades]
    # as do gabarito primeiro: se o crédito ou o tempo acabar, o essencial já rodou
    alvo.sort(key=lambda u: dados.grupo.get(u.id) != "gabarito")
    execucoes = 0
    for u in alvo:
        if u.id in p.decisoes or u.id in p.perguntas:
            continue
        loop.executar(Gatilho("manual", u.id, observacao="Avaliação diária de risco, antes da abertura."),
                      p, chamar)
        execucoes += 1
    linhas = []
    for u in alvo:
        d = p.decisoes.get(u.id)
        if d and d.get("nivel_agente"):
            detalhe = d["justificativa"]
            if d.get("diverge_da_regra"):
                detalhe = f"[divergiu da regra ({d['nivel_regra']}): {d['divergencia_da_regra']}] {detalhe}"
            linhas.append(_linha(dados, u, d["nivel_agente"], detalhe))
        elif u.id in p.perguntas:
            linhas.append(_linha(dados, u, None, f"perguntou ao gerente: {p.perguntas[u.id]}"))
        else:
            nivel = d["nivel_regra"] if d else None
            linhas.append(_linha(dados, u, None, f"revisão manual (regra: {nivel})" if d else "sem decisão"))
    placar = _resumo(dados, linhas, "agente")
    placar.update(execucoes=execucoes, modelo=modelo.modelo_configurado(), provedor=modelo.provedor(),
                  prompt_versao=loop.FASE_A.prompt_versao)
    return placar


_PROMPT_COMENTARIO = """Você analisa o resultado de um backtest do copiloto do Programa Acesso. A regra-guarda é uma proposta do time, com limites fixos de distância e tempo, que a Secretaria Municipal de Saúde vai calibrar. Você recebe os limites atuais e o placar de um dia (o que a regra previu para cada unidade e o que a unidade fez de fato).

Escreva para quem mantém a regra, em português simples:
1. Em duas ou três frases, o que o placar mostra.
2. Para cada erro, a causa mais provável a partir dos dados (distância, horário, tipo de registro).
3. No máximo duas sugestões concretas de ajuste nos limites, cada uma com o efeito esperado nos acertos e o risco que traz (por exemplo, mais unidades de controle subindo de nível).
Trate erro para baixo (prever menos risco do que houve) como mais grave que erro para cima.
Seja honesto sobre o tamanho da amostra: é um dia e seis unidades. Você sugere; quem decide é a Secretaria."""


def _eventos_proximos(dados: Dados, unidade_id: str, raio_m: float = 3000, horas: float = 12) -> list[dict[str, Any]]:
    """Os tiroteios mais próximos antes da hora de referência: o que permite achar a causa de um erro."""
    u = next(x for x in dados.unidades if x.id == unidade_id)
    itens = []
    for t in dados.tiroteios:
        atras = (dados.hora_ref - t.quando).total_seconds() / 3600
        d = guarda.distancia_m(u.lat, u.lon, t.lat, t.lon)
        if 0 <= atras <= horas and d <= raio_m:
            itens.append({"distancia_m": round(d), "hora": t.quando.astimezone(guarda.FUSO).strftime("%H:%M"),
                          "horas_antes_da_referencia": round(atras, 1),
                          "acao_policial": t.acao_policial, "vitimas": t.vitimas})
    return sorted(itens, key=lambda i: i["distancia_m"])[:6]


def comentar_erros(placar: dict[str, Any], dados: Dados | None = None,
                   chamar: Chamador | None = None) -> dict[str, Any]:
    """O agente lê os erros do placar e sugere ajuste na regra. Não aplica nada.

    Com `dados`, cada linha leva os tiroteios mais próximos (distância e hora), e a análise deixa de
    ser palpite."""
    erros = [dict(x) for x in placar["linhas"] if not x["acertou"]]
    controles_proximos = []
    if dados is not None:
        for x in erros:
            x["tiroteios_mais_proximos"] = _eventos_proximos(dados, x["unidade_id"])
        for x in placar["linhas"]:
            if x["grupo"] == "controle" and x["acertou"]:
                perto = _eventos_proximos(dados, x["unidade_id"])
                if perto:
                    controles_proximos.append({"unidade": x["unidade"], "esperado": "baixo",
                                               "tiroteio_mais_proximo": perto[0]})
    conteudo = json.dumps({
        "limites_atuais": {k: v for k, v in guarda.carregar_config().items()},
        "placar": {k: placar[k] for k in ("quem", "hora_de_referencia", "leitura_do_horario", "gabarito_acertos",
                                          "gabarito_total", "controle_acertos", "controle_total",
                                          "erros_para_baixo")},
        "erros": erros,
        "controles_que_ficaram_em_baixo_com_tiroteio_a_ate_3km": controles_proximos,
        "acertos": [{"unidade": x["unidade"], "esperado": x["esperado"], "detalhe": x["detalhe"]}
                    for x in placar["linhas"] if x["acertou"] and x["grupo"] == "gabarito"],
    }, ensure_ascii=False)
    resp = (chamar or modelo.chamador_padrao())(_PROMPT_COMENTARIO, [{"role": "user", "content": conteudo}], [])
    texto = "\n".join(b["text"] for b in resp.content if b.get("type") == "text").strip()
    return {"comentario": texto, "sobre": placar["quem"], "erros_analisados": len(erros),
            "modelo": resp.modelo or modelo.modelo_configurado(), "aplicado": False,
            "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds")}
