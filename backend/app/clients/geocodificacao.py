"""Localiza o lugar citado num relato, perto de uma unidade. Sem chave: Nominatim, do OpenStreetMap.

Dados © colaboradores do OpenStreetMap (ODbL). Política de uso do serviço público: no máximo uma
consulta por segundo e um User-Agent que identifique a aplicação. Por isso há trava, espera e cache.

Só a descrição do lugar sai daqui para o serviço externo; nada do relato além disso.
Qualquer falha devolve None: o agente trata como "lugar não encontrado" e pergunta ao gerente.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

import httpx

from app.regra.guarda import distancia_m

log = logging.getLogger("geocodificacao")

URL = "https://nominatim.openstreetmap.org/search"
CABECALHOS = {"User-Agent": "copiloto-programa-acesso/0.1 (prototipo de hackathon)"}
RAIO_M = 2000            # só interessa o que está perto da unidade
AMBIGUO_ACIMA_DE_M = 300  # dois resultados mais distantes que isso entre si: o lugar é ambíguo
TEMPO_LIMITE_S = 8.0
INTERVALO_S = 1.1
MAX_TEXTO = 120

_trava = threading.Lock()
_ultima = 0.0
_cache: dict[tuple[str, float, float], dict[str, Any] | None] = {}


def _nome_curto(r: dict[str, Any]) -> str:
    """Nome do lugar sem bairro nem cidade (regra do produto: o texto não fala de bairro)."""
    return (r.get("name") or (r.get("display_name") or "").split(",")[0]).strip()


def localizar(texto: str, perto: tuple[float, float], *, cliente: Any = httpx) -> dict[str, Any] | None:
    global _ultima
    texto = " ".join((texto or "").split())[:MAX_TEXTO]
    if len(texto) < 3:
        return None
    lat, lon = perto
    chave = (texto.lower(), round(lat, 3), round(lon, 3))
    with _trava:
        if chave in _cache:
            return dict(_cache[chave]) if _cache[chave] else None
        espera = INTERVALO_S - (time.monotonic() - _ultima)
        if espera > 0:
            time.sleep(espera)
        dlat = RAIO_M / 111_320.0
        dlon = RAIO_M / (111_320.0 * 0.92)  # cosseno da latitude do Rio
        try:
            r = cliente.get(URL, headers=CABECALHOS, timeout=TEMPO_LIMITE_S, params={
                "q": texto, "format": "json", "limit": 5, "countrycodes": "br", "bounded": 1,
                "viewbox": f"{lon - dlon},{lat + dlat},{lon + dlon},{lat - dlat}"})
            _ultima = time.monotonic()
            r.raise_for_status()
            achados = r.json()
        except Exception as e:  # serviço fora, tempo limite, resposta inesperada
            _ultima = time.monotonic()
            log.warning("geocodificação indisponível (%s); o agente pergunta ao gerente", type(e).__name__)
            return None  # sem cache: pode ser passageiro

        pontos = []
        for a in achados if isinstance(achados, list) else []:
            try:
                p = (float(a["lat"]), float(a["lon"]))
            except (KeyError, TypeError, ValueError):
                continue  # registro sujo
            if distancia_m(lat, lon, *p) <= RAIO_M:
                pontos.append((p, a))
        if not pontos:
            _cache[chave] = None
            return None
        (plat, plon), melhor = pontos[0]
        ambiguo = any(distancia_m(plat, plon, *p) > AMBIGUO_ACIMA_DE_M for p, _ in pontos[1:])
        resultado = {"lat": plat, "lon": plon, "descricao": _nome_curto(melhor) or texto,
                     "ambiguo": ambiguo, "origem": "ao_vivo", "fonte": "OpenStreetMap/Nominatim"}
        _cache[chave] = resultado
        return dict(resultado)
