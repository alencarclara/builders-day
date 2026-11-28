"""Rotas só de leitura que alimentam o mapa da tela (mission control).

- GET /api/unidades                       unidades do CNES (data/unidades.csv)
- GET /api/tiroteios?dia=2025-01-24       tiroteios do dia (histórico no repo; hoje pelo Fogo Cruzado)
- GET /api/agenda?dia=2025-01-24          agenda FICTÍCIA e determinística ("Paciente N")
- GET /api/rota?origem=CNES&destino=CNES  linha de ônibus direta do GTFS planejado da SMTR
- GET /api/risco?dia=&hora=HH:MM          nível da regra-guarda por unidade naquele horário
- GET /api/encaminhar?origem=CNES&dia=&hora=&servico=
                                          para onde mandar o paciente: a unidade aberta da atenção
                                          primária mais rápida de alcançar, com a rota (mesmo critério
                                          da ferramenta melhor_clinica_e_rota da fase B)

Toda resposta traz `origem`. Nenhuma resposta traz bairro (regra do produto: o produto fala de
unidade e equipe). Caminho dos dados: DADOS_DIR, /app/data ou a pasta data/ do repo.
"""
from __future__ import annotations

import csv
import json
import logging
import os
import random
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query

from app.contratos import Tiroteio, Unidade
from app.ferramentas import no_escopo
from app.regra import encaminhamento, guarda

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

FUSO = ZoneInfo("America/Sao_Paulo")
DIA_VALIDACAO = "2025-01-24"
RAIO_VIZINHAS_M = 3000
SERVICOS_AGENDA = ("consulta", "pre-natal", "vacina", "curativo", "hipertensao", "diabetes")
RAIO_ENCAMINHAR_M = 15_000  # o mesmo raio de busca da fase B
MAX_CANDIDATAS = 5          # abertas checadas com rota, como na fase B
# Caixa do município do Rio. Algumas coordenadas do CNES caem fora dela (cadastro errado):
# essas unidades não viram destino e, como origem, a resposta diz que o cadastro está errado.
CAIXA_RIO = (-23.09, -22.74, -43.80, -43.09)  # lat mín, lat máx, lon mín, lon máx


def _no_municipio(u: dict[str, Any]) -> bool:
    la0, la1, lo0, lo1 = CAIXA_RIO
    return la0 <= u["lat"] <= la1 and lo0 <= u["lon"] <= lo1


def dados_dir() -> Path:
    candidatos = [os.environ.get("DADOS_DIR"), "/app/data", str(Path(__file__).resolve().parents[3] / "data")]
    for c in candidatos:
        if c and (Path(c) / "unidades.csv").exists():
            return Path(c)
    return Path(candidatos[-1])


@lru_cache(maxsize=4)
def _unidades(pasta: str) -> list[dict[str, Any]]:
    with open(Path(pasta) / "unidades.csv", encoding="utf-8") as f:
        return [{
            "id": r["id"], "nome": r["nome"], "tipo": r["tipo"],
            "lat": float(r["lat"]), "lon": float(r["lon"]),
            "hora_abertura": r.get("hora_abertura") or "07:00",
            "servicos": [s for s in (r.get("servicos") or "").split(";") if s],
        } for r in csv.DictReader(f)]


def unidades() -> list[dict[str, Any]]:
    return _unidades(str(dados_dir()))


@lru_cache(maxsize=4)
def _gabarito(pasta: str) -> dict[str, dict[str, str]]:
    caminho = Path(pasta) / f"gabarito_{DIA_VALIDACAO}.csv"
    if not caminho.exists():
        return {}
    with open(caminho, encoding="utf-8") as f:
        return {r["unidade_id"]: r for r in csv.DictReader(f)}


def _dia(texto: str | None) -> date:
    if not texto or texto == "hoje":
        return datetime.now(FUSO).date()
    try:
        return date.fromisoformat(texto)
    except ValueError as e:
        raise HTTPException(422, f"dia inválido: {texto} (use AAAA-MM-DD)") from e


def _tiroteios_do_dia(dia: date) -> tuple[list[dict[str, Any]], str]:
    """Tiroteios do dia local, em UTC, sem bairro. Devolve (lista, origem)."""
    caminho = dados_dir() / f"tiroteios_{dia.isoformat()}.json"
    if caminho.exists():
        with open(caminho, encoding="utf-8") as f:
            brutos = json.load(f)
        lista = [{k: v for k, v in t.items() if k != "bairro"} for t in brutos]
        return lista, (lista[0].get("origem", "historico") if lista else "historico")
    if dia == datetime.now(FUSO).date():
        try:
            from app.clients.fogo_cruzado import FogoCruzado
            fc = FogoCruzado.do_ambiente()
            if fc is not None:
                inicio = datetime.combine(dia, time(0), FUSO)
                achados = fc.buscar(inicio, inicio + timedelta(days=1))
                return [{"id": t.id, "quando": t.quando.isoformat(), "lat": t.lat, "lon": t.lon,
                         "acao_policial": t.acao_policial, "vitimas": t.vitimas, "origem": "ao_vivo"}
                        for t in achados], "ao_vivo"
        except Exception as e:  # serviço externo fora: a tela segue sem tiroteios e diz isso
            log.warning("Fogo Cruzado indisponível: %s", e)
        return [], "indisponivel"
    return [], "historico"


def _como_tiroteio(t: dict[str, Any]) -> Tiroteio:
    return Tiroteio(id=t["id"], quando=datetime.fromisoformat(t["quando"]), lat=t["lat"], lon=t["lon"],
                    acao_policial=bool(t.get("acao_policial")), vitimas=int(t.get("vitimas") or 0))


def _focais() -> list[dict[str, Any]]:
    """Unidades do gabarito e vizinhas (centros de saúde a até 3 km): onde a agenda fictícia existe."""
    gab = _gabarito(str(dados_dir()))
    todas = unidades()
    citadas = [u for u in todas if u["id"] in gab]
    vizinhas = [u for u in todas if u["id"] not in gab and u["tipo"].lower().startswith("centro de sa")
                and any(guarda.distancia_m(u["lat"], u["lon"], c["lat"], c["lon"]) <= RAIO_VIZINHAS_M for c in citadas)]
    return citadas + vizinhas


@router.get("/unidades")
def listar_unidades() -> dict[str, Any]:
    gab = _gabarito(str(dados_dir()))
    return {"origem": "historico", "fonte": "CNES",
            "unidades": [{**u, "gabarito": gab[u["id"]]["nivel_esperado"] if u["id"] in gab else None}
                         for u in unidades()]}


@router.get("/tiroteios")
def listar_tiroteios(dia: str = DIA_VALIDACAO) -> dict[str, Any]:
    d = _dia(dia)
    lista, origem = _tiroteios_do_dia(d)
    return {"dia": d.isoformat(), "origem": origem, "fonte": "Fogo Cruzado", "tiroteios": lista}


@router.get("/agenda")
def agenda(dia: str = DIA_VALIDACAO) -> dict[str, Any]:
    """Agenda FICTÍCIA: semente fixa por dia, poucos atendimentos por unidade focal."""
    d = _dia(dia)
    rnd = random.Random(f"agenda-{d.isoformat()}")
    itens: list[dict[str, Any]] = []
    n = 0
    for u in _focais():
        for _ in range(rnd.randint(3, 5)):
            n += 1
            visita = rnd.random() < 0.45
            minuto = rnd.randrange(7 * 60, 12 * 60, 15)
            lat, lon = u["lat"], u["lon"]
            if visita:  # a casa do paciente fica a algumas centenas de metros da unidade
                lat += rnd.uniform(-0.004, 0.004)
                lon += rnd.uniform(-0.004, 0.004)
            itens.append({
                "id": f"at-{d.isoformat()}-{n}", "unidade_id": u["id"], "paciente": f"Paciente {n}",
                "tipo": "visita" if visita else "consulta", "servico": rnd.choice(SERVICOS_AGENDA),
                "hora": f"{minuto // 60:02d}:{minuto % 60:02d}",
                "prioridade": "alta" if rnd.random() < 0.2 else "normal",
                "lat": round(lat, 6), "lon": round(lon, 6), "origem": "sintetico",
            })
    itens.sort(key=lambda a: a["hora"])
    return {"dia": d.isoformat(), "origem": "sintetico", "aviso": "Pacientes e agenda fictícios.", "agenda": itens}


def _quando(dia: str, hora: str) -> datetime:
    try:
        return datetime.combine(_dia(dia), time.fromisoformat(hora), FUSO)
    except ValueError as e:
        raise HTTPException(422, f"hora inválida: {hora} (use HH:MM)") from e


def _rota_gtfs(a: dict[str, Any], b: dict[str, Any], quando: datetime) -> dict[str, Any] | None:
    try:
        from app.clients import transito
        return transito.rota((a["lat"], a["lon"]), (b["lat"], b["lon"]), quando=quando)
    except Exception as e:
        log.warning("rota indisponível: %s", e)
        return None


def _rota_entre(a: dict[str, Any], b: dict[str, Any], quando: datetime,
                r: dict[str, Any] | None | bool = False) -> dict[str, Any]:
    """Rota de ônibus entre duas unidades no horário; sem linha direta, linha reta (e diz isso).
    `r` é a opção já escolhida pela regra de encaminhamento (None: linha reta); sem ela, busca a melhor."""
    base = {"origem_unidade": {k: a[k] for k in ("id", "nome", "lat", "lon")},
            "destino_unidade": {k: b[k] for k in ("id", "nome", "lat", "lon")}}
    if r is False:
        r = _rota_gtfs(a, b, quando)
    if r:
        r = {k: v for k, v in r.items() if k != "opcoes"}
    if not r:
        # reserva: linha reta, e a tela diz que não há linha direta
        return {**base, "origem": "simulado", "linha": None, "resumo": "Sem linha direta no GTFS: linha reta.",
                "duracao_min": None,
                "geometria": [[a["lon"], a["lat"]], [b["lon"], b["lat"]]]}
    emb, des = r["embarque"], r["desembarque"]
    return {**base, **r,
            "geometria": [[a["lon"], a["lat"]], [emb["lon"], emb["lat"]], [des["lon"], des["lat"]], [b["lon"], b["lat"]]]}


@router.get("/rota")
def rota(origem: str, destino: str, dia: str = DIA_VALIDACAO, hora: str = "08:00") -> dict[str, Any]:
    por_id = {u["id"]: u for u in unidades()}
    a, b = por_id.get(origem), por_id.get(destino)
    if a is None or b is None:
        raise HTTPException(404, "unidade de origem ou destino não existe")
    return _rota_entre(a, b, _quando(dia, hora))


def _como_unidade(u: dict[str, Any]) -> Unidade:
    return Unidade(id=u["id"], nome=u["nome"], lat=u["lat"], lon=u["lon"],
                   servicos=u["servicos"], hora_abertura=u["hora_abertura"])


@router.get("/encaminhar")
def encaminhar(origem: str, dia: str = DIA_VALIDACAO, hora: str = "07:00", servico: str = "") -> dict[str, Any]:
    """Para onde mandar quem ia ser atendido na unidade `origem`, no dia e hora pedidos.

    Mesmo critério da fase B (ferramentas/fase_b.py): só atenção primária (CF e CMS), que ofereça o
    serviço, que a regra-guarda não ponha em alto ou crítico naquele horário; das abertas mais
    próximas, a mais rápida de alcançar de ônibus. Devolve também quem ficou de fora e por quê.
    """
    por_id = {u["id"]: u for u in unidades()}
    a = por_id.get(origem)
    if a is None:
        raise HTTPException(404, f"unidade '{origem}' não existe")
    quando = _quando(dia, hora)
    base_origem = {k: a[k] for k in ("id", "nome", "lat", "lon")}
    if not _no_municipio(a):
        return {"origem_unidade": base_origem, "destino_unidade": None, "candidatas": [], "descartadas": [],
                "origem": "historico",
                "motivo": "a coordenada desta unidade no CNES cai fora do município; o cadastro precisa ser corrigido"}
    brutos, origem_tiros = _tiroteios_do_dia(quando.date())
    if origem_tiros == "indisponivel":  # sem saber dos tiroteios, nenhum destino é seguro de indicar
        return {"origem_unidade": base_origem, "destino_unidade": None, "candidatas": [], "descartadas": [],
                "origem": "simulado",
                "motivo": "os tiroteios de agora não puderam ser lidos (Fogo Cruzado fora do ar); "
                          "sem eles não dá para indicar uma unidade aberta"}
    tiros = [_como_tiroteio(t) for t in brutos]

    perto = sorted(
        (u for u in unidades()
         if u["id"] != origem and _no_municipio(u) and no_escopo(_como_unidade(u))
         and (not servico or servico in u["servicos"])
         and guarda.distancia_m(a["lat"], a["lon"], u["lat"], u["lon"]) <= RAIO_ENCAMINHAR_M),
        key=lambda u: guarda.distancia_m(a["lat"], a["lon"], u["lat"], u["lon"]))
    # regra de encaminhamento (regra/encaminhamento.py): tiroteio no caminho sempre; limites de
    # gestante com servico=pre-natal. Não há paciente: a saída dele não entra na checagem.
    limite = encaminhamento.limite_para(servico or None, None)
    opcoes: list[dict[str, Any]] = []
    descartadas: list[dict[str, Any]] = []
    abertas = 0
    for u in perto:
        nivel = guarda.avaliar(_como_unidade(u), tiros, [], quando).nivel
        if nivel in ("alto", "critico"):
            descartadas.append({"id": u["id"], "nome": u["nome"], "motivo": f"regra-guarda em {nivel} às {hora}"})
            continue
        abertas += 1
        escolha = encaminhamento.escolher(_rota_gtfs(a, u, quando), tiros, quando, limite, None, (u["lat"], u["lon"]))
        descartadas += [{"id": u["id"], "nome": u["nome"], "motivo": m} for m in escolha.descartadas]
        if escolha.permitida:
            opcoes.append({"rota": _rota_entre(a, u, quando, escolha.opcao), "nivel": nivel,
                           "distancia_m": round(guarda.distancia_m(a["lat"], a["lon"], u["lat"], u["lon"]))})
        elif not escolha.descartadas:
            descartadas.append({"id": u["id"], "nome": u["nome"], "motivo": escolha.motivo})
        if len(opcoes) >= MAX_CANDIDATAS or abertas >= MAX_CANDIDATAS * 3:
            break
    if not opcoes:
        return {"origem_unidade": base_origem, "destino_unidade": None,
                "candidatas": [], "descartadas": descartadas, "origem": origem_tiros,
                "motivo": ("nenhuma unidade da atenção primária aberta a até 15 km" if not abertas else
                           "nenhuma rota até as unidades abertas cabe na regra de encaminhamento; "
                           "remarcar na própria unidade")}

    opcoes.sort(key=lambda o: (o["rota"]["duracao_min"] is None, o["rota"]["duracao_min"] or 0, o["distancia_m"]))
    melhor = opcoes[0]
    return {**melhor["rota"], "nivel_destino": melhor["nivel"], "distancia_m": melhor["distancia_m"],
            "servico": servico or None, "hora": hora, "origem_tiroteios": origem_tiros,
            "candidatas": [{"id": o["rota"]["destino_unidade"]["id"], "nome": o["rota"]["destino_unidade"]["nome"],
                            "nivel": o["nivel"], "distancia_m": o["distancia_m"], "duracao_min": o["rota"]["duracao_min"],
                            "linha": o["rota"].get("linha")} for o in opcoes],
            "descartadas": descartadas,
            "criterio": ("atenção primária, oferece o serviço, fora de alto e crítico; a mais rápida de ônibus "
                         "entre as rotas que não passam perto de tiroteio recente e cabem no limite de tempo")}


@router.get("/risco")
def risco(dia: str = DIA_VALIDACAO, hora: str = "06:40") -> dict[str, Any]:
    d = _dia(dia)
    try:
        agora = datetime.combine(d, time.fromisoformat(hora), FUSO)
    except ValueError as e:
        raise HTTPException(422, f"hora inválida: {hora} (use HH:MM)") from e
    brutos, origem = _tiroteios_do_dia(d)
    tiros = [_como_tiroteio(t) for t in brutos]
    out = []
    for u in unidades():
        un = Unidade(id=u["id"], nome=u["nome"], lat=u["lat"], lon=u["lon"],
                     servicos=u["servicos"], hora_abertura=u["hora_abertura"])
        res = guarda.avaliar(un, tiros, [], agora)
        out.append({"unidade_id": u["id"], "nivel": res.nivel, "regra_id": res.regra_id,
                    "descricao": res.descricao, "evidencias": res.evidencias})
    return {"dia": d.isoformat(), "hora": hora, "origem": origem,
            "regra_versao": str(guarda.carregar_config()["versao"]), "unidades": out}
