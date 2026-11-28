"""Rota de ônibus entre dois pontos a partir do GTFS planejado da SMTR (data/gtfs_schedule.zip).

Cumpre o contrato `Plataforma.rota` sem chave nenhuma: serve de reserva quando o Google Maps
não está configurado ou falha, e é o caminho da Validação. É o PLANEJADO (horário e intervalo
programados), não a posição real dos ônibus, por isso `origem` é sempre "historico".

Só linhas diretas (sem baldeação): um ponto de embarque perto da origem e um de desembarque
perto do destino na mesma viagem, na ordem certa. Busca por raio (500 m), filtra pelo tipo de
dia e corta viagens com mais de 40 paradas (linhas circulares que dão a volta inteira).

duracao_min = caminhada (75 m/min) + paradas x 1,3 min + metade do intervalo programado.
O GTFS é lido uma vez e fica em memória (leitura de ~20 s na primeira chamada).
Caminho: env DADOS_DIR (padrão /app/data, como no Dockerfile), com reserva na pasta data/ do repo.
"""
from __future__ import annotations

import csv
import io
import logging
import os
import sys
import threading
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app import clock
from app.regra.guarda import distancia_m

log = logging.getLogger(__name__)

FUSO = ZoneInfo("America/Sao_Paulo")
ARQUIVO = "gtfs_schedule.zip"
RAIO_M = 500
MAX_PARADAS = 40
CAMINHADA_M_POR_MIN = 75   # passo de quem vai a pé, ~4,5 km/h
MIN_POR_PARADA = 1.3       # regra de bolso do desafio
DIAS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def dados_dir() -> Path:
    """Pasta dos dados fixos: DADOS_DIR, ou /app/data, ou data/ na raiz do repo."""
    candidatos = [os.environ.get("DADOS_DIR"), "/app/data",
                  str(Path(__file__).resolve().parents[3] / "data")]
    for c in candidatos:
        if c and (Path(c) / ARQUIVO).exists():
            return Path(c)
    return Path(candidatos[-1])


@dataclass(frozen=True)
class Parada:
    id: str
    nome: str
    lat: float
    lon: float


@dataclass
class Opcao:
    linha: str
    nome: str
    embarque: Parada
    desembarque: Parada
    caminhada_origem_m: int
    caminhada_destino_m: int
    paradas: int
    intervalo_min: float | None
    trip_id: str = ""
    seq_embarque: int = 0
    seq_desembarque: int = 0

    @property
    def duracao_min(self) -> float:
        caminhada = (self.caminhada_origem_m + self.caminhada_destino_m) / CAMINHADA_M_POR_MIN
        espera = (self.intervalo_min or 0) / 2
        return round(caminhada + self.paradas * MIN_POR_PARADA + espera, 1)


def _linhas(z: zipfile.ZipFile, nome: str):
    with z.open(nome) as f:
        r = csv.reader(io.TextIOWrapper(f, encoding="utf-8-sig"))
        cab = next(r)
        yield {c: i for i, c in enumerate(cab)}
        yield from r


def _segundos(hms: str) -> int:
    h, m, s = (int(x) for x in hms.split(":"))
    return h * 3600 + m * 60 + s


class Gtfs:
    def __init__(self, caminho: Path) -> None:
        with zipfile.ZipFile(caminho) as z:
            it = _linhas(z, "routes.txt"); c = next(it)
            self.linhas = {r[c["route_id"]]: (r[c["route_short_name"]], r[c["route_long_name"]])
                           for r in it}
            it = _linhas(z, "trips.txt"); c = next(it)
            self.viagens = {r[c["trip_id"]]: (r[c["route_id"]], r[c["service_id"]]) for r in it}
            it = _linhas(z, "stops.txt"); c = next(it)
            self.paradas = {r[c["stop_id"]]: Parada(r[c["stop_id"]], r[c["stop_name"]],
                                                    float(r[c["stop_lat"]]), float(r[c["stop_lon"]]))
                            for r in it if r[c["stop_lat"]] and r[c["stop_lon"]]}
            self.calendario: dict[str, dict[str, str]] = {}
            if "calendar.txt" in z.namelist():
                it = _linhas(z, "calendar.txt"); c = next(it)
                self.calendario = {r[c["service_id"]]: {d: r[c[d]] for d in DIAS} for r in it}
            self.freq: dict[str, list[tuple[int, int, int]]] = defaultdict(list)
            if "frequencies.txt" in z.namelist():
                it = _linhas(z, "frequencies.txt"); c = next(it)
                for r in it:
                    self.freq[r[c["trip_id"]]].append(
                        (_segundos(r[c["start_time"]]), _segundos(r[c["end_time"]]),
                         int(r[c["headway_secs"]])))
            # parada -> [(trip_id, sequência)] e viagem -> (sequências, paradas), em ordem
            self.por_parada: dict[str, list[tuple[str, int]]] = defaultdict(list)
            por_viagem: dict[str, list[tuple[int, str]]] = defaultdict(list)
            it = _linhas(z, "stop_times.txt"); c = next(it)
            it_trip, it_stop, it_seq = c["trip_id"], c["stop_id"], c["stop_sequence"]
            for r in it:
                trip, stop, seq = sys.intern(r[it_trip]), sys.intern(r[it_stop]), int(r[it_seq])
                self.por_parada[stop].append((trip, seq))
                por_viagem[trip].append((seq, stop))
            self.por_viagem: dict[str, tuple[tuple[int, ...], tuple[str, ...]]] = {}
            for trip, itens in por_viagem.items():
                itens.sort()
                self.por_viagem[trip] = (tuple(s for s, _ in itens), tuple(p for _, p in itens))
            del por_viagem

    def paradas_da_viagem(self, trip_id: str, seq_ini: int, seq_fim: int) -> list[Parada]:
        """Paradas da viagem do embarque ao desembarque, inclusive, na ordem."""
        seqs, stops = self.por_viagem.get(trip_id, ((), ()))
        return [self.paradas[p] for s, p in zip(seqs, stops)
                if seq_ini <= s <= seq_fim and p in self.paradas]

    def perto(self, lat: float, lon: float, raio_m: float) -> list[tuple[Parada, float]]:
        # pré-filtro barato por caixa (~1 grau = 111 km) antes da distância exata
        g = raio_m / 100_000
        out = [(p, distancia_m(lat, lon, p.lat, p.lon)) for p in self.paradas.values()
               if abs(p.lat - lat) <= g and abs(p.lon - lon) <= g * 1.2]
        return sorted(((p, d) for p, d in out if d <= raio_m), key=lambda x: x[1])

    def _roda(self, service_id: str, local: datetime) -> bool:
        cal = self.calendario.get(service_id)
        return cal is None or cal.get(DIAS[local.weekday()]) == "1"

    def intervalo_min(self, trip_id: str, local: datetime) -> float | None:
        """Intervalo programado no horário; None se a viagem não tem tabela de frequência."""
        t = local.hour * 3600 + local.minute * 60
        for ini, fim, h in self.freq.get(trip_id, []):
            if ini <= t < fim or ini <= t + 86400 < fim:  # janelas que passam da meia-noite
                return round(h / 60, 1)
        return None

    def circula(self, trip_id: str, local: datetime) -> bool:
        """Sem tabela de frequência, vale o calendário; com ela, só dentro de uma janela."""
        return trip_id not in self.freq or self.intervalo_min(trip_id, local) is not None

    def opcoes(self, origem: tuple[float, float], destino: tuple[float, float], local: datetime,
               raio_m: float = RAIO_M, limite: int = 5) -> list[Opcao]:
        embarques = self.perto(*origem, raio_m)
        desc: dict[str, list[tuple[int, Parada, float]]] = defaultdict(list)
        for p, d in self.perto(*destino, raio_m):
            for trip_id, seq in self.por_parada.get(p.id, []):
                desc[trip_id].append((seq, p, d))
        melhor: dict[str, Opcao] = {}
        for pe, de in embarques:
            for trip_id, seq_e in self.por_parada.get(pe.id, []):
                v = self.viagens.get(trip_id)
                if (not v or trip_id not in desc or not self._roda(v[1], local)
                        or not self.circula(trip_id, local)):
                    continue
                for seq_d, pd, dd in desc[trip_id]:
                    n = seq_d - seq_e
                    if n <= 0 or n > MAX_PARADAS:
                        continue
                    curta, longa = self.linhas.get(v[0], (v[0], ""))
                    op = Opcao(curta, longa, pe, pd, round(de), round(dd), n,
                               self.intervalo_min(trip_id, local), trip_id, seq_e, seq_d)
                    velho = melhor.get(curta)
                    if velho is None or op.duracao_min < velho.duracao_min:
                        melhor[curta] = op
        return sorted(melhor.values(), key=lambda o: o.duracao_min)[:limite]


_cache: dict[str, Gtfs] = {}
_trava = threading.Lock()


def carregar(caminho: Path | None = None) -> Gtfs | None:
    """GTFS em memória (lido uma vez por caminho). None se o arquivo não existe."""
    caminho = Path(caminho) if caminho else dados_dir() / ARQUIVO
    chave = str(caminho)
    with _trava:
        if chave not in _cache:
            if not caminho.exists():
                log.warning("GTFS ausente em %s; rota indisponível", caminho)
                return None
            _cache[chave] = Gtfs(caminho)
        return _cache[chave]


def rota(origem: tuple[float, float], destino: tuple[float, float],
         quando: datetime | None = None, gtfs: Gtfs | None = None) -> dict[str, Any] | None:
    """Melhor linha direta de ônibus de `origem` a `destino` (lat, lon). None se não houver."""
    g = gtfs or carregar()
    if g is None:
        return None
    local = (quando or clock.agora()).astimezone(FUSO)
    ops = g.opcoes(origem, destino, local)
    if not ops:
        return None
    opcoes = [_como_dict(o, g) for o in ops]
    return {**opcoes[0],
            "alternativas": [{"linha": a.linha, "duracao_min": a.duracao_min} for a in ops[1:]],
            # todas as linhas, da mais rápida para a mais lenta, com as paradas da viagem
            # (a regra de encaminhamento testa uma por uma)
            "opcoes": opcoes}


def _como_dict(o: Opcao, g: Gtfs) -> dict[str, Any]:
    espera = f", ônibus a cada {o.intervalo_min:g} min" if o.intervalo_min else ""
    paradas = g.paradas_da_viagem(o.trip_id, o.seq_embarque, o.seq_desembarque) if o.trip_id else []
    return {
        "duracao_min": o.duracao_min,
        "resumo": (f"Linha {o.linha} ({o.nome}): embarque em {o.embarque.nome} "
                   f"({o.caminhada_origem_m} m a pé), {o.paradas} paradas até "
                   f"{o.desembarque.nome} ({o.caminhada_destino_m} m a pé){espera}"),
        "origem": "historico",
        "fonte": "GTFS planejado da SMTR",
        "linha": o.linha,
        "nome_linha": o.nome,
        "embarque": vars(o.embarque),
        "desembarque": vars(o.desembarque),
        "caminhada_m": o.caminhada_origem_m + o.caminhada_destino_m,
        "paradas": o.paradas,
        "intervalo_min": o.intervalo_min,
        "pontos": [[p.lat, p.lon] for p in paradas] or [[o.embarque.lat, o.embarque.lon],
                                                         [o.desembarque.lat, o.desembarque.lon]],
    }
