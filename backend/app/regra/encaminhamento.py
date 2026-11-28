"""Regra de encaminhamento: que rota de ônibus pode levar um paciente a outra unidade.

Proposta do time, para a SMS calibrar (números em regra.yaml, seção `encaminhamento`). Função pura,
usada em três lugares: fase B (melhor_clinica_e_rota e o freio de redigir_aviso), a ligação e
GET /encaminhar.

1. Tiroteio no caminho: a opção cai quando algum ponto dela (embarque, paradas intermediárias da
   viagem, desembarque, o ponto de saída do paciente e a unidade de destino) fica a até `raio_m` de
   um tiroteio das últimas `janela_h` horas. Cai essa opção e tenta-se a próxima.
2. Condição do paciente, só pela agenda: pré-natal é gestante; prioridade alta vem depois; os demais
   só têm o limite de tempo. Gestante e prioridade alta não vão a outra unidade sem rota de ônibus.

Os motivos são para o gerente (passos do agente e API); o aviso ao paciente não fala do caminho.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable

from app.contratos import Tiroteio
from app.regra.guarda import FUSO, carregar_config, distancia_m

PADRAO: dict[str, Any] = {
    "raio_tiroteio_m": 500,
    "janela_tiroteio_h": 3,
    "gestante": {"max_min": 30, "max_caminhada_m": 500},
    "prioridade_alta": {"max_min": 40, "max_caminhada_m": 500},
    "demais": {"max_min": 60, "max_caminhada_m": None},
}
CENTRO_DO_RIO, RAIO_DA_CIDADE_M = (-22.90, -43.35), 70_000


def config(c: dict[str, Any] | None = None) -> dict[str, Any]:
    base = (c if c is not None else carregar_config()).get("encaminhamento") or {}
    return {**PADRAO, **base}


@dataclass(frozen=True)
class Limite:
    perfil: str                      # como o motivo chama o paciente
    max_min: float
    max_caminhada_m: float | None
    exige_rota: bool                 # sem rota de ônibus, não vai a outra unidade


def limite_para(servico: str | None, prioridade: str | None, c: dict[str, Any] | None = None) -> Limite:
    cfg = config(c)
    if servico == "pre-natal":
        g = cfg["gestante"]
        return Limite("gestante", g["max_min"], g.get("max_caminhada_m"), True)
    if prioridade == "alta":
        g = cfg["prioridade_alta"]
        return Limite("paciente de prioridade alta", g["max_min"], g.get("max_caminhada_m"), True)
    g = cfg["demais"]
    return Limite("os demais pacientes", g["max_min"], g.get("max_caminhada_m"), False)


def tiroteios_recentes(buscar: Callable[..., tuple[list[Tiroteio], Any]], agora: datetime,
                       c: dict[str, Any] | None = None) -> list[Tiroteio]:
    """Uma busca na cidade inteira por chamada de ferramenta (como em servicos.rodar_tiroteios_novos)."""
    desde = agora - timedelta(hours=config(c)["janela_tiroteio_h"])
    achados, _ = buscar(*CENTRO_DO_RIO, RAIO_DA_CIDADE_M, desde, agora)
    return [t for t in achados if t.lat is not None and t.lon is not None]


@dataclass
class Escolha:
    permitida: bool                  # pode mandar o paciente para esta unidade
    opcao: dict[str, Any] | None     # a rota que vale; None com permitida=True é linha reta
    descartadas: list[str] = field(default_factory=list)
    motivo: str | None = None        # por que não é permitida


def _pontos(op: dict[str, Any]) -> list[tuple[float, float]]:
    if op.get("pontos"):
        return [(float(p[0]), float(p[1])) for p in op["pontos"]]
    return [(p["lat"], p["lon"]) for p in (op.get("embarque"), op.get("desembarque"))
            if isinstance(p, dict) and p.get("lat") is not None]


def _tiroteio_perto(pontos: list[tuple[float, float]], tiroteios: list[Tiroteio], agora: datetime,
                    raio_m: float, janela_h: float) -> tuple[float, Tiroteio] | None:
    desde = agora - timedelta(hours=janela_h)
    perto: tuple[float, Tiroteio] | None = None
    for t in tiroteios:
        if t.lat is None or t.lon is None or not desde <= t.quando <= agora:
            continue
        for lat, lon in pontos:
            d = distancia_m(lat, lon, t.lat, t.lon)
            if d <= raio_m and (perto is None or d < perto[0]):
                perto = (d, t)
    return perto


def _nome(op: dict[str, Any]) -> str:
    return f"Linha {op['linha']}" if op.get("linha") else "Rota"


def motivo_da_opcao(op: dict[str, Any], tiroteios: list[Tiroteio], agora: datetime, limite: Limite,
                    origem_paciente: tuple[float, float] | None, destino: tuple[float, float],
                    c: dict[str, Any] | None = None) -> str | None:
    """None se a opção serve; senão, o motivo para o gerente."""
    cfg = config(c)
    pontos = _pontos(op) + ([origem_paciente] if origem_paciente else []) + [destino]
    achado = _tiroteio_perto(pontos, tiroteios, agora, cfg["raio_tiroteio_m"], cfg["janela_tiroteio_h"])
    if achado:
        d, t = achado
        hora = t.quando.astimezone(FUSO).strftime("%H:%M")
        return f"{_nome(op)} descartada: passa a {round(d)} m de tiroteio registrado às {hora}"
    dur = op.get("duracao_min")
    if dur is not None and dur > limite.max_min:
        return (f"{_nome(op)} descartada: viagem de {round(dur)} min acima do limite de "
                f"{limite.max_min:g} min para {limite.perfil}")
    cam = op.get("caminhada_m")
    if limite.max_caminhada_m is not None and cam is not None and cam > limite.max_caminhada_m:
        return (f"{_nome(op)} descartada: {round(cam)} m a pé, acima do limite de "
                f"{limite.max_caminhada_m:g} m para {limite.perfil}")
    return None


def escolher(rota: dict[str, Any] | None, tiroteios: list[Tiroteio], agora: datetime, limite: Limite,
             origem_paciente: tuple[float, float] | None, destino: tuple[float, float],
             c: dict[str, Any] | None = None) -> Escolha:
    """A primeira opção de rota (da mais rápida para a mais lenta) que passa na regra.

    `rota` é o que Plataforma.rota devolve; quando traz `opcoes` (GTFS), cada uma é testada.
    `origem_paciente` é de onde o paciente sai; None quando não se sabe (não é checado).
    """
    if not rota:
        if limite.exige_rota:
            return Escolha(False, None, [], f"sem linha de ônibus direta; {limite.perfil} só é encaminhada "
                                            "a outra unidade com rota")
        return Escolha(True, None)
    descartadas: list[str] = []
    for op in rota.get("opcoes") or [rota]:
        m = motivo_da_opcao(op, tiroteios, agora, limite, origem_paciente, destino, c)
        if m is None:
            return Escolha(True, op, descartadas)
        descartadas.append(m)
    return Escolha(False, None, descartadas, "; ".join(descartadas))
