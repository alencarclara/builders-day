"""Prepara os dados da página Validação (24/01/2025). Roda uma vez; o resultado fica em data/validacao/.

Fontes:
  - Tiroteios: API v2 do Fogo Cruzado, com a conta do time (FOGO_CRUZADO_EMAIL / FOGO_CRUZADO_PASSWORD).
    Só ficam id, horário, coordenada, ação policial e número de vítimas. Endereço e bairro não são gravados.
  - Coordenadas das Clínicas da Família: OpenStreetMap, pela API pública Nominatim
    (dados © colaboradores do OpenStreetMap, licença ODbL). Uma consulta por segundo.
  - Gabarito: digitado à mão a partir da reportagem da CNN Brasil de 24/01/2025 sobre unidades de saúde
    afetadas por operação policial (o que cada unidade fez). Nada foi raspado da página.

Uso, na raiz do repositório:
    PYTHONPATH=backend python scripts/preparar_validacao.py
"""
from __future__ import annotations

import csv
import json
import os
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from app.clients.fogo_cruzado import FogoCruzado

RAIZ = Path(__file__).resolve().parents[1]
SAIDA = RAIZ / "data" / "validacao"
BRT = timezone(timedelta(hours=-3))
NOMINATIM = "https://nominatim.openstreetmap.org/search"
AGENTE_HTTP = {"User-Agent": "copiloto-validacao/0.1 (hackathon; consulta pontual)"}

# Gabarito digitado à mão. Equivalência de nível proposta pelo time (PLANO 0.3: conferir com a SMS).
GABARITO = [
    ("Clínica da Família Rodrigo Y Aguilar Roig", "adiou a abertura", "alto"),
    ("Clínica da Família Klebel de Oliveira Rocha", "adiou a abertura", "alto"),
    ("Clínica da Família Aloysio Augusto Novis", "adiou a abertura", "alto"),
    ("Clínica da Família Felippe Cardoso", "adiou a abertura", "alto"),
    ("Clínica da Família Valter Felisbino", "suspendeu visitas domiciliares", "medio"),
    ("Clínica da Família Zilda Arns", "suspendeu visitas domiciliares", "medio"),
]
# Nome como está no OpenStreetMap, quando difere do usado na reportagem.
NOME_NO_MAPA = {"Clínica da Família Rodrigo Y Aguilar Roig": "Clínica da Família Rodrigo Yamawaki Aguilar Roig"}
FONTE_GABARITO ="CNN Brasil, 24/01/2025, unidades de saúde afetadas por operação policial (digitado à mão)"
MAX_CONTROLES = 12
RAIO_CONTROLE_GRAUS = 0.05  # cerca de 5 km em torno das unidades do gabarito


def _slug(nome: str) -> str:
    s = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    s = s.replace("clinica da familia", "cf")
    return "-".join("".join(c if c.isalnum() else " " for c in s).split())


def _buscar(params: dict) -> list[dict]:
    time.sleep(1.1)  # política de uso do Nominatim: no máximo uma consulta por segundo
    r = httpx.get(NOMINATIM, params={"format": "json", "countrycodes": "br", **params},
                  headers=AGENTE_HTTP, timeout=30)
    r.raise_for_status()
    return r.json()


def unidades() -> list[dict]:
    achadas: list[dict] = []
    for nome, _, _ in GABARITO:
        res = _buscar({"q": f"{NOME_NO_MAPA.get(nome, nome)}, Rio de Janeiro", "limit": 3})
        res = [x for x in res if x.get("class") == "amenity"] or res
        if not res:
            print(f"  NÃO ENCONTRADA: {nome}", file=sys.stderr)
            continue
        x = res[0]
        achadas.append({"id": _slug(nome), "nome": nome, "lat": float(x["lat"]), "lon": float(x["lon"]),
                        "grupo": "gabarito", "fonte": "OpenStreetMap/Nominatim"})
        print(f"  {nome}: {x['lat']}, {x['lon']} ({x.get('type')})")
    if not achadas:
        return achadas
    lats, lons = [u["lat"] for u in achadas], [u["lon"] for u in achadas]
    caixa = (min(lons) - RAIO_CONTROLE_GRAUS, max(lats) + RAIO_CONTROLE_GRAUS,
             max(lons) + RAIO_CONTROLE_GRAUS, min(lats) - RAIO_CONTROLE_GRAUS)
    res = _buscar({"q": "Clínica da Família", "limit": 50, "bounded": 1,
                   "viewbox": ",".join(str(v) for v in caixa)})
    ids = {u["id"] for u in achadas} | {_slug(n) for n in NOME_NO_MAPA.values()}
    for x in res:
        nome = (x.get("name") or "").strip()
        if x.get("class") != "amenity" or not _slug(nome).startswith("cf-") or _slug(nome) in ids:
            continue
        ids.add(_slug(nome))
        achadas.append({"id": _slug(nome), "nome": nome, "lat": float(x["lat"]), "lon": float(x["lon"]),
                        "grupo": "controle", "fonte": "OpenStreetMap/Nominatim"})
        if sum(1 for u in achadas if u["grupo"] == "controle") >= MAX_CONTROLES:
            break
    return achadas


def tiroteios() -> list[dict]:
    fc = FogoCruzado.do_ambiente()
    if fc is None:
        raise SystemExit("Defina FOGO_CRUZADO_EMAIL e FOGO_CRUZADO_PASSWORD (arquivo .env).")
    desde = datetime(2025, 1, 23, 0, 0, tzinfo=BRT)
    ate = datetime(2025, 1, 25, 23, 59, tzinfo=BRT)
    return [{"id": t.id, "quando_como_veio": t.quando.isoformat(), "lat": t.lat, "lon": t.lon,
             "acao_policial": t.acao_policial, "vitimas": t.vitimas}
            for t in sorted(fc.buscar(desde, ate), key=lambda t: t.quando)]


def main() -> None:
    env = RAIZ / ".env"
    if env.exists():
        for linha in env.read_text(encoding="utf-8").splitlines():
            if "=" in linha and not linha.lstrip().startswith("#"):
                k, v = linha.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())
    SAIDA.mkdir(parents=True, exist_ok=True)

    print("Unidades (OpenStreetMap):")
    us = unidades()
    with open(SAIDA / "unidades.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", "nome", "lat", "lon", "grupo", "fonte"])
        w.writeheader()
        w.writerows(us)

    with open(SAIDA / "gabarito.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["unidade_id", "nome", "o_que_aconteceu", "nivel_equivalente", "fonte"])
        for nome, fato, nivel in GABARITO:
            w.writerow([_slug(nome), nome, fato, nivel, FONTE_GABARITO])

    ts = tiroteios()
    (SAIDA / "tiroteios_2025-01-23_a_25.json").write_text(json.dumps({
        "fonte": "Fogo Cruzado, API v2", "origem": "historico",
        "baixado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "nota_fuso": "quando_como_veio é o campo date da API lido como UTC (ele vem com sufixo Z). "
                     "A documentação diz horário de Brasília; o backtest testa as duas leituras.",
        "tiroteios": ts}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{len(us)} unidades ({sum(1 for u in us if u['grupo'] == 'gabarito')} do gabarito), "
          f"{len(ts)} tiroteios no estado entre 23 e 25/01/2025 -> {SAIDA}")


if __name__ == "__main__":
    main()
