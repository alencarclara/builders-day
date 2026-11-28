"""Placar da Validação (PLANO 2.6): regra-guarda x gabarito de 24/01/2025.

Roda `app.regra.guarda.avaliar` (a regra do time, sem mudança) em cada unidade do gabarito e
nas vizinhas de controle: Clínicas da Família a até 3 km de alguma citada e que a imprensa não
citou. O esperado para o controle é "baixo", com a ressalva de que a matéria pode só não ter
citado a unidade. A equivalência do gabarito com os níveis é inferência do time.

Dado histórico, relógio simulado: tudo que sai daqui leva `origem: "historico"`.
"""
from __future__ import annotations

import csv
import json
import os
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.contratos import ORDEM_NIVEL, Tiroteio, Unidade
from app.regra.guarda import avaliar, carregar_config, distancia_m

FUSO = ZoneInfo("America/Sao_Paulo")
DIA = date(2025, 1, 24)
RAIO_CONTROLE_M = 3000
TIPO_CLINICA = "Centro de saúde / Clínica da Família"


def dados_dir() -> Path:
    """DADOS_DIR, ou /app/data (Dockerfile), ou data/ na raiz do repo."""
    for c in (os.environ.get("DADOS_DIR"), "/app/data",
              str(Path(__file__).resolve().parents[3] / "data")):
        if c and (Path(c) / "unidades.csv").exists():
            return Path(c)
    return Path(__file__).resolve().parents[3] / "data"


# ---------- leitura dos arquivos de data/ ----------

def carregar_unidades(caminho: Path | None = None) -> tuple[list[Unidade], dict[str, str]]:
    """Unidades de data/unidades.csv e o tipo CNES de cada uma (id -> tipo)."""
    caminho = caminho or dados_dir() / "unidades.csv"
    unidades, tipos = [], {}
    with open(caminho, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            unidades.append(Unidade(r["id"], r["nome"], float(r["lat"]), float(r["lon"]),
                                    [s for s in r["servicos"].split(";") if s],
                                    r["hora_abertura"] or "07:00"))
            tipos[r["id"]] = r["tipo"]
    return unidades, tipos


def carregar_tiroteios(caminho: Path | None = None) -> list[Tiroteio]:
    caminho = caminho or dados_dir() / f"tiroteios_{DIA.isoformat()}.json"
    brutos = json.loads(Path(caminho).read_text(encoding="utf-8"))
    return [Tiroteio(t["id"], datetime.fromisoformat(t["quando"]).astimezone(timezone.utc),
                     t["lat"], t["lon"], bool(t["acao_policial"]), int(t["vitimas"]))
            for t in brutos]


def carregar_gabarito(caminho: Path | None = None) -> list[dict[str, str]]:
    caminho = caminho or dados_dir() / f"gabarito_{DIA.isoformat()}.csv"
    with open(caminho, encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ---------- placar ----------

def _eh_clinica(u: Unidade, tipos: dict[str, str] | None) -> bool:
    if tipos is not None:
        return tipos.get(u.id) == TIPO_CLINICA
    nome = f" {u.nome.upper()} "
    return " CF " in nome or "CLINICA DA FAMILIA" in nome or "CLÍNICA DA FAMÍLIA" in nome


def _abertura(u: Unidade, dia: date) -> datetime:
    h, m = (int(x) for x in u.hora_abertura.split(":"))
    return datetime.combine(dia, time(h, m), FUSO).astimezone(timezone.utc)


def placar(
    unidades: list[Unidade],
    tiroteios: list[Tiroteio],
    gabarito: list[dict[str, str]],
    horario: datetime | None = None,
    tipos: dict[str, str] | None = None,
    raio_controle_m: float = RAIO_CONTROLE_M,
    dia: date = DIA,
) -> dict[str, Any]:
    """Placar regra x gabarito.

    horario: instante único da avaliação; None = horário de abertura de cada unidade em `dia`.
    tipos: id -> tipo CNES, para escolher as Clínicas de controle; sem ele, vale o nome ("CF").
    """
    por_id = {u.id: u for u in unidades}
    esperado = {g["unidade_id"]: g for g in gabarito}
    citadas = [por_id[i] for i in esperado if i in por_id]
    alvos: list[tuple[Unidade, str, bool, dict[str, str] | None]] = [
        (por_id[i], g["nivel_esperado"], False, g) for i, g in esperado.items() if i in por_id]
    for u in unidades:
        if u.id in esperado or not _eh_clinica(u, tipos):
            continue
        if any(distancia_m(u.lat, u.lon, c.lat, c.lon) <= raio_controle_m for c in citadas):
            alvos.append((u, "baixo", True, None))

    linhas = []
    for u, nivel_esperado, controle, g in alvos:
        agora = horario or _abertura(u, dia)
        r = avaliar(u, tiroteios, [], agora)
        passados = [t for t in tiroteios if t.quando <= agora]
        dist = min((distancia_m(u.lat, u.lon, t.lat, t.lon) for t in passados), default=None)
        erro = ORDEM_NIVEL[r.nivel] - ORDEM_NIVEL[nivel_esperado]
        linhas.append({
            "unidade_id": u.id,
            "nome": u.nome,
            "controle": controle,
            "acao_observada": g["acao_observada"] if g else "",
            "nivel_esperado": nivel_esperado,
            "nivel_regra": r.nivel,
            "regra_id": r.regra_id,
            "acertou": erro == 0,
            "erro_niveis": erro,  # positivo = regra mais grave que o gabarito
            "tiroteio_mais_perto_m": round(dist) if dist is not None else None,
            "avaliado_em": agora.isoformat(),
            "evidencias": r.evidencias,
        })

    cit = [l for l in linhas if not l["controle"]]
    ctl = [l for l in linhas if l["controle"]]
    return {
        "dia": dia.isoformat(),
        "versao_regra": str(carregar_config()["versao"]),
        "origem": "historico",
        "fonte_gabarito": gabarito[0].get("fonte", "") if gabarito else "",
        "citadas_acerto_exato": sum(l["acertou"] for l in cit),
        "citadas_ate_um_nivel": sum(abs(l["erro_niveis"]) <= 1 for l in cit),
        "citadas_total": len(cit),
        "controle_em_baixo": sum(l["acertou"] for l in ctl),
        "controle_total": len(ctl),
        "faltando_no_cadastro": [i for i in esperado if i not in por_id],
        "unidades": linhas,
    }


def placar_do_dia() -> dict[str, Any]:
    """Placar com os arquivos de data/ (o que a rota GET /replay/placar deve devolver)."""
    unidades, tipos = carregar_unidades()
    return placar(unidades, carregar_tiroteios(), carregar_gabarito(), tipos=tipos)


if __name__ == "__main__":
    p = placar_do_dia()
    print(f"regra {p['versao_regra']} em {p['dia']}: exatas {p['citadas_acerto_exato']}/"
          f"{p['citadas_total']}, até um nível {p['citadas_ate_um_nivel']}/{p['citadas_total']}, "
          f"controle em baixo {p['controle_em_baixo']}/{p['controle_total']}")
    for l in p["unidades"]:
        print(f"  {'C' if l['controle'] else ' '} {l['unidade_id']} {l['nome'][:40]:40} "
              f"esperado {l['nivel_esperado']:7} regra {l['nivel_regra']:7} ({l['regra_id']}) "
              f"perto {l['tiroteio_mais_perto_m']} m")
