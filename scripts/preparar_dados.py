"""Prepara os dados fixos da Validação (PLANO 2.6) em data/.

Saídas (todas em data/, versionadas, dado público e sem dado pessoal):
  unidades.csv               unidades públicas de saúde do município do Rio (CNES)
  tiroteios_2025-01-24.json  os tiroteios de 24/01/2025 no formato de contratos.Tiroteio
  gabarito_2025-01-24.csv    o que a imprensa relatou nas clínicas naquele dia
  gtfs_schedule.zip          GTFS planejado da SMTR (já no repo; o script só confere)

Fontes:
  CNES: API de dados abertos do Ministério da Saúde,
        https://apidadosabertos.saude.gov.br/cnes/estabelecimentos (município 330455).
        Cópia de 28/11/2026 em data/fontes/cnes_unidades_rio.json; `--baixar-cnes` atualiza.
        Só natureza jurídica 1xxx (administração pública) e com coordenada.
  Fogo Cruzado: API v2 oficial, com a conta do time (GET /occurrences, 24/01/2025, RJ).
        Cópia em data/fontes/fogo_cruzado_2025-01-24.json, já com o fuso explícito (-03:00).
        ATENÇÃO AO FUSO: a API devolve `date` em horário de Brasília com um `Z` no fim
        (o `Z` é falso, ver docs/PLATAFORMA.md). A cópia guardou a hora local com -03:00;
        aqui ela vira UTC de verdade, como pede contratos.py ("todo datetime é UTC").
  Gabarito: digitado à mão da matéria da CNN Brasil de 24/01/2025 (sem raspagem).
        Quatro Clínicas da Família adiaram a abertura e duas suspenderam as visitas.
        A equivalência com os níveis (adiou a abertura = alto; suspendeu visitas = medio)
        é INFERÊNCIA DO TIME, a conferir com a SMS.
  GTFS: feed planejado da SMTR, distribuído no repositório do evento.

SUPOSIÇÕES (não vêm do CNES, são do time):
  - hora_abertura = 07:00 para todas as unidades (horário típico das Clínicas da Família).
  - servicos = uma lista padrão por tipo de unidade (SERVICOS_POR_TIPO abaixo), não a
    oferta real de cada unidade.

Uso (da raiz do repo): python scripts/preparar_dados.py [--baixar-cnes] [--gtfs CAMINHO]
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DADOS = RAIZ / "data"
FONTES = DADOS / "fontes"
CNES_COPIA = FONTES / "cnes_unidades_rio.json"
FOGO_COPIA = FONTES / "fogo_cruzado_2025-01-24.json"

CNES_API = "https://apidadosabertos.saude.gov.br/cnes/estabelecimentos"
MUNICIPIO_RIO = 330455
# Tipos do CNES que um paciente procura.
TIPOS_CNES = {
    1: "Posto de saúde",
    2: "Centro de saúde / Clínica da Família",
    4: "Policlínica",
    5: "Hospital geral",
    7: "Hospital especializado",
    20: "Pronto-socorro geral",
    21: "Pronto-socorro especializado",
    73: "UPA / pronto atendimento",
}

HORA_ABERTURA_PADRAO = "07:00"  # SUPOSIÇÃO do time
# SUPOSIÇÃO do time: oferta padrão por tipo, não a real de cada unidade.
SERVICOS_POR_TIPO = {
    "Posto de saúde": ["consulta", "vacina", "curativo"],
    "Centro de saúde / Clínica da Família": [
        "consulta", "vacina", "pre-natal", "curativo", "visita_domiciliar"],
    "Policlínica": ["consulta", "especialidades", "exames"],
    "Hospital geral": ["emergencia", "internacao", "consulta"],
    "Hospital especializado": ["internacao", "especialidades"],
    "Pronto-socorro geral": ["emergencia"],
    "Pronto-socorro especializado": ["emergencia"],
    "UPA / pronto atendimento": ["emergencia", "curativo"],
}

FONTE_CNN = "CNN Brasil, 24/01/2025 (digitado à mão; nível = inferência do time)"
# (cnes, nome, acao observada, nivel esperado)
GABARITO = [
    ("6524486", "CF Rodrigo Y Aguilar Roig", "adiou a abertura", "alto"),
    ("9075143", "CF Klebel de Oliveira Rocha", "adiou a abertura", "alto"),
    ("5179726", "CF Aloysio Augusto Novis", "adiou a abertura", "alto"),
    ("6664075", "CF Felippe Cardoso", "adiou a abertura", "alto"),
    ("9107835", "CF Valter Felisbino de Souza", "suspendeu as visitas domiciliares", "medio"),
    ("3784975", "CF Zilda Arns", "suspendeu as visitas domiciliares", "medio"),
]

COLUNAS_UNIDADES = ["id", "nome", "tipo", "lat", "lon", "hora_abertura", "servicos"]
COLUNAS_GABARITO = ["unidade_id", "nome", "acao_observada", "nivel_esperado", "fonte"]


# ---------- CNES ----------

def _pagina_cnes(tipo: int, offset: int) -> list[dict]:
    url = (f"{CNES_API}?codigo_municipio={MUNICIPIO_RIO}&codigo_tipo_unidade={tipo}"
           f"&limit=20&offset={offset}")
    req = urllib.request.Request(url, headers={"User-Agent": "builders-day-client/0.1"})
    for tentativa in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r).get("estabelecimentos", [])
        except Exception:
            time.sleep(2 * (tentativa + 1))
    raise RuntimeError(f"CNES não respondeu: tipo {tipo} offset {offset}")


def baixar_cnes() -> list[dict]:
    """Baixa do CNES e devolve no formato da cópia em data/fontes/."""
    unidades = []
    for tipo, rotulo in TIPOS_CNES.items():
        offset = 0
        while True:
            lote = _pagina_cnes(tipo, offset)
            for e in lote:
                lat = e.get("latitude_estabelecimento_decimo_grau")
                lon = e.get("longitude_estabelecimento_decimo_grau")
                publica = str(e.get("descricao_natureza_juridica_estabelecimento") or "").startswith("1")
                if not publica or lat is None or lon is None:
                    continue
                unidades.append({
                    "cnes": str(e["codigo_cnes"]).zfill(7),
                    "nome": (e.get("nome_fantasia") or e.get("nome_razao_social") or "").strip(),
                    "tipo": rotulo,
                    "bairro": (e.get("bairro_estabelecimento") or "").strip(),
                    "endereco": " ".join(x for x in (e.get("endereco_estabelecimento"),
                                                     e.get("numero_estabelecimento")) if x),
                    "lat": float(lat),
                    "lon": float(lon),
                })
            if len(lote) < 20:
                break
            offset += 20
    return unidades


def linhas_unidades(brutas: list[dict]) -> list[dict]:
    vistos: set[str] = set()
    out = []
    for u in brutas:
        cnes = str(u["cnes"]).zfill(7)
        if cnes in vistos:
            continue
        vistos.add(cnes)
        out.append({
            "id": cnes,
            "nome": u["nome"],
            "tipo": u["tipo"],
            "lat": u["lat"],
            "lon": u["lon"],
            "hora_abertura": HORA_ABERTURA_PADRAO,
            "servicos": ";".join(SERVICOS_POR_TIPO.get(u["tipo"], ["consulta"])),
        })
    return sorted(out, key=lambda r: r["id"])


# ---------- Fogo Cruzado ----------

def tiroteio_utc(bruto: dict) -> dict:
    """Converte um registro da cópia (hora do Rio com -03:00) para o formato do contrato."""
    quando = datetime.fromisoformat(bruto["when"])
    if quando.tzinfo is None:
        raise ValueError(f"tiroteio {bruto['id']} sem fuso: {bruto['when']}")
    return {
        "id": bruto["id"],
        "quando": quando.astimezone(timezone.utc).isoformat(),
        "lat": bruto["lat"],
        "lon": bruto["lon"],
        "acao_policial": bool(bruto.get("police_action")),
        "vitimas": int(bruto.get("victims") or 0),
        "bairro": bruto.get("bairro", ""),
        "origem": "historico",
    }


# ---------- gravação ----------

def gravar_csv(caminho: Path, colunas: list[str], linhas: list[dict]) -> None:
    with open(caminho, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=colunas, lineterminator="\n")
        w.writeheader()
        w.writerows(linhas)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--baixar-cnes", action="store_true",
                    help="baixa de novo do CNES e atualiza data/fontes/cnes_unidades_rio.json")
    ap.add_argument("--gtfs", type=Path, help="copia este GTFS para data/gtfs_schedule.zip")
    ap.add_argument("--saida", type=Path, default=DADOS)
    a = ap.parse_args(argv)
    a.saida.mkdir(parents=True, exist_ok=True)

    if a.baixar_cnes:
        brutas = baixar_cnes()
        CNES_COPIA.write_text(json.dumps(brutas, ensure_ascii=False, indent=1),
                              encoding="utf-8", newline="\n")
    else:
        brutas = json.loads(CNES_COPIA.read_text(encoding="utf-8"))
    unidades = linhas_unidades(brutas)
    gravar_csv(a.saida / "unidades.csv", COLUNAS_UNIDADES, unidades)
    print(f"unidades.csv: {len(unidades)} unidades")

    tiroteios = [tiroteio_utc(t) for t in json.loads(FOGO_COPIA.read_text(encoding="utf-8"))]
    tiroteios.sort(key=lambda t: t["quando"])
    (a.saida / "tiroteios_2025-01-24.json").write_text(
        json.dumps(tiroteios, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"tiroteios_2025-01-24.json: {len(tiroteios)} tiroteios (UTC)")

    por_id = {u["id"]: u for u in unidades}
    faltam = [c for c, *_ in GABARITO if c not in por_id]
    if faltam:
        print(f"AVISO: unidades do gabarito fora do CNES: {faltam}", file=sys.stderr)
    gravar_csv(a.saida / "gabarito_2025-01-24.csv", COLUNAS_GABARITO, [
        {"unidade_id": c, "nome": n, "acao_observada": acao, "nivel_esperado": nivel,
         "fonte": FONTE_CNN} for c, n, acao, nivel in GABARITO])
    print(f"gabarito_2025-01-24.csv: {len(GABARITO)} unidades")

    gtfs = a.saida / "gtfs_schedule.zip"
    if a.gtfs:
        shutil.copyfile(a.gtfs, gtfs)
    print(f"gtfs_schedule.zip: {'ok' if gtfs.exists() else 'AUSENTE (use --gtfs)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
