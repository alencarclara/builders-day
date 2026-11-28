"""Regra-guarda: função pura. Proposta do time para a SMS calibrar (limites em regra.yaml)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from app.contratos import Nivel, Relato, Tiroteio, Unidade

FUSO = ZoneInfo("America/Sao_Paulo")
_CAMINHO = Path(__file__).with_name("regra.yaml")


@dataclass
class ResultadoRegra:
    nivel: Nivel
    regra_id: str
    versao: str
    descricao: str
    evidencias: list[dict[str, Any]] = field(default_factory=list)


@lru_cache(maxsize=1)
def carregar_config(caminho: str | None = None) -> dict[str, Any]:
    with open(caminho or _CAMINHO, encoding="utf-8") as f:
        return yaml.safe_load(f)


def distancia_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def abertura_do_dia(unidade: Unidade, agora: datetime) -> datetime:
    h, m = (int(x) for x in unidade.hora_abertura.split(":"))
    return agora.astimezone(FUSO).replace(hour=h, minute=m, second=0, microsecond=0)


def janela_maxima_h(config: dict[str, Any] | None = None) -> float:
    c = config or carregar_config()
    return max(
        c["critico"]["janela_policial_h"], c["critico"]["janela_vitima_h"],
        c["alto"]["janela_h"], c["medio"]["janela_h"], c["medio"]["relato_janela_h"],
    )


def raio_maximo_m(config: dict[str, Any] | None = None) -> float:
    c = config or carregar_config()
    return max(c["critico"]["raio_policial_m"], c["critico"]["raio_vitima_m"],
               c["alto"]["raio_m"], c["medio"]["raio_m"])


def avaliar(
    unidade: Unidade,
    tiroteios: list[Tiroteio],
    relatos: list[Relato],
    agora: datetime,
    config: dict[str, Any] | None = None,
) -> ResultadoRegra:
    """Devolve o nível mais grave que a regra dispara para a unidade em `agora`."""
    c = config or carregar_config()
    versao = str(c["versao"])

    # Só o passado conta; dado duplicado ou sem coordenada é descartado (dado ruidoso).
    vistos: set[str] = set()
    eventos: list[tuple[Tiroteio, float, float]] = []  # (tiroteio, distância, horas atrás)
    for t in tiroteios:
        if t.id in vistos or t.lat is None or t.lon is None or t.quando > agora:
            continue
        vistos.add(t.id)
        d = distancia_m(unidade.lat, unidade.lon, t.lat, t.lon)
        eventos.append((t, d, (agora - t.quando).total_seconds() / 3600))

    def ev(t: Tiroteio, d: float) -> dict[str, Any]:
        return {"tipo": "tiroteio", "id": t.id, "distancia_m": round(d),
                "quando": t.quando.astimezone(FUSO).isoformat(timespec="minutes"),
                "acao_policial": t.acao_policial, "vitimas": t.vitimas}

    cc = c["critico"]
    hits = [ev(t, d) for t, d, h in eventos
            if t.acao_policial and d < cc["raio_policial_m"] and h <= cc["janela_policial_h"]]
    if hits:
        return ResultadoRegra("critico", "R1a", versao,
                              f"tiroteio com ação policial a < {cc['raio_policial_m']} m nas últimas {cc['janela_policial_h']}h", hits)
    hits = [ev(t, d) for t, d, h in eventos
            if t.vitimas > 0 and d < cc["raio_vitima_m"] and h <= cc["janela_vitima_h"]]
    if hits:
        return ResultadoRegra("critico", "R1b", versao,
                              f"tiroteio com vítima a < {cc['raio_vitima_m']} m nas últimas {cc['janela_vitima_h']}h", hits)

    ca = c["alto"]
    abertura = abertura_do_dia(unidade, agora)
    inicio_alto = (abertura if agora <= abertura else agora) - timedelta(hours=ca["janela_h"])
    hits = [ev(t, d) for t, d, _ in eventos if d < ca["raio_m"] and t.quando >= inicio_alto]
    if hits:
        return ResultadoRegra("alto", "R2", versao,
                              f"tiroteio a < {ca['raio_m']} m nas {ca['janela_h']}h antes da abertura (ou últimas {ca['janela_h']}h)", hits)

    cm = c["medio"]
    hits = [ev(t, d) for t, d, h in eventos if d < cm["raio_m"] and h <= cm["janela_h"]]
    if hits:
        return ResultadoRegra("medio", "R3a", versao,
                              f"tiroteio a < {cm['raio_m']} m nas últimas {cm['janela_h']}h", hits)
    hits = [{"tipo": "relato", "id": r.id,
             "quando": r.quando.astimezone(FUSO).isoformat(timespec="minutes")}
            for r in relatos
            if r.unidade_id == unidade.id and r.quando <= agora
            and (agora - r.quando) <= timedelta(hours=cm["relato_janela_h"])]
    if hits:
        return ResultadoRegra("medio", "R3b", versao,
                              f"relato da equipe sem confirmação nas últimas {cm['relato_janela_h']}h", hits)

    return ResultadoRegra("baixo", "R0", versao, "nenhuma regra disparou", [])
