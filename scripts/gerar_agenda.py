"""Gera data/agenda.csv: a agenda do dia de cada Clínica da Família. DADOS SINTÉTICOS.

Fonte: nenhuma. Tudo é inventado por este script, com semente fixa (reprodutível).
Pacientes são só rótulos ("Paciente 12"), sem nome, telefone ou endereço (REGRAS, seção 1).
O ponto de saída do paciente é sorteado a até 800 m da unidade, só para calcular a rota.

Uso, na raiz do repo:  docker compose run --rm api python /app/scripts/gerar_agenda.py
"""
from __future__ import annotations

import csv
import math
import random
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DADOS = RAIZ / "data" if (RAIZ / "data").exists() else Path("/app/data")
TIPO_CLINICA = "Centro de saúde / Clínica da Família"
SEMENTE = 20250124
POR_UNIDADE = 8

CONSULTAS = ["pre-natal", "vacina", "curativo", "consulta"]
VISITAS = ["curativo", "pre-natal", "consulta"]
COLUNAS = ["id", "unidade_id", "paciente", "tipo", "servico", "hora", "prioridade", "microarea", "lat", "lon"]


def ponto_perto(lat: float, lon: float, rnd: random.Random, raio_m: float = 800) -> tuple[float, float]:
    d, ang = raio_m * math.sqrt(rnd.random()), rnd.uniform(0, 2 * math.pi)
    return (round(lat + d * math.cos(ang) / 111_320, 6),
            round(lon + d * math.sin(ang) / (111_320 * math.cos(math.radians(lat))), 6))


def gerar(unidades: list[dict[str, str]]) -> list[dict[str, object]]:
    rnd = random.Random(SEMENTE)
    linhas = []
    for u in unidades:
        lat, lon = float(u["lat"]), float(u["lon"])
        horas = sorted(rnd.sample(range(7 * 60, 16 * 60, 15), POR_UNIDADE))
        for n, minutos in enumerate(horas, start=1):
            visita = n % 3 == 0  # um terço são visitas domiciliares
            servico = rnd.choice(VISITAS if visita else CONSULTAS)
            alta = servico == "pre-natal" or (servico == "curativo" and rnd.random() < 0.5)
            plat, plon = ponto_perto(lat, lon, rnd)
            linhas.append({
                "id": f"{u['id']}-{n:02d}", "unidade_id": u["id"], "paciente": f"Paciente {n}",
                "tipo": "visita" if visita else "consulta", "servico": servico,
                "hora": f"{minutos // 60:02d}:{minutos % 60:02d}", "prioridade": "alta" if alta else "normal",
                "microarea": str(rnd.randint(1, 6)) if visita else "", "lat": plat, "lon": plon,
            })
    return linhas


def main() -> None:
    with open(DADOS / "unidades.csv", encoding="utf-8") as f:
        clinicas = [u for u in csv.DictReader(f) if u["tipo"] == TIPO_CLINICA]
    linhas = gerar(clinicas)
    with open(DADOS / "agenda.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUNAS, lineterminator="\n")
        w.writeheader()
        w.writerows(linhas)
    print(f"agenda.csv: {len(linhas)} atendimentos fictícios em {len(clinicas)} clínicas")


if __name__ == "__main__":
    main()
