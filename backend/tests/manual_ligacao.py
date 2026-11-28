"""Conversa REAL da ligação (chama o modelo, gasta centavos) sobre dados SINTÉTICOS em memória.

Uso, a partir de backend/:  python -m tests.manual_ligacao            (roteiro pronto)
                            python -m tests.manual_ligacao conversar  (você digita as falas do paciente)
"""
from __future__ import annotations

import sys
import time

from app.agente import ligacao
from tests.fakes import cenario, decisao_vigente
from tests.manual_fase_a import _carregar_env

ROTEIRO = [
    "sou eu sim, mas por que fechou? é perigoso eu ir aí?",
    "e se eu for em outra clínica hoje, qual seria? dá pra ir de ônibus?",
    "ah, fica longe, eu tô com criança pequena. prefiro remarcar. tem de manhã?",
    "pode ser o primeiro",
    "não, só isso, obrigada",
]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    _carregar_env()
    ao_vivo = len(sys.argv) > 1
    p = cenario()
    did = decisao_vigente(p, "cf-a", "alto")
    t = time.time()
    r = ligacao.iniciar("a1", did, p)
    lid, tempos = r["ligacao_id"], [time.time() - t]
    print(f"AGENTE ({tempos[-1]:.1f}s): {r['fala']}\n")
    falas = iter(ROTEIRO)
    while not r["encerrada"]:
        dito = input("PACIENTE: ") if ao_vivo else next(falas, "tchau")
        if not ao_vivo:
            print(f"PACIENTE: {dito}")
        t = time.time()
        r = ligacao.responder(lid, dito, p)
        tempos.append(time.time() - t)
        print(f"AGENTE ({tempos[-1]:.1f}s): {r['fala']}\n")
    ex = p.execucoes[lid]
    print(f"== resultado: {r.get('resultado')} | falas: {len(tempos)} | tempo por fala: média "
          f"{sum(tempos) / len(tempos):.1f}s, pior {max(tempos):.1f}s ==")
    print("-- ferramentas:", [(s["ferramenta"], "ERRO" if s["erro"] else "ok") for s in p.passos])
    print("-- métricas:", ex.get("metricas"))
    print("-- agenda:", {a.id: a.status for a in p.agenda})
    for av in p.avisos:
        print(f"-- aviso [{av['publico']}]: {av['texto']}")


if __name__ == "__main__":
    main()
