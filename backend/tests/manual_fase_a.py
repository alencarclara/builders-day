"""Execução REAL da fase A (chama o modelo, gasta crédito) sobre dados SINTÉTICOS em memória.

Uso, a partir de backend/:  python -m tests.manual_fase_a
Lê ANTHROPIC_API_KEY do ambiente ou do .env na raiz do repositório.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from app.agente import loop
from app.contratos import Gatilho
from tests.fakes import cenario


def _carregar_env() -> None:
    env = Path(__file__).resolve().parents[2] / ".env"
    if env.exists():
        for linha in env.read_text(encoding="utf-8").splitlines():
            if "=" in linha and not linha.lstrip().startswith("#"):
                k, v = linha.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    _carregar_env()
    p = cenario()
    eid = loop.executar(Gatilho("relato", "cf-a", relato_id="r1"), p)
    ex = p.execucoes[eid]
    print(f"== execução {eid}: {ex['status']} ==")
    for s in p.passos:
        marca = "ERRO" if s["erro"] else "ok"
        print(f"{s['ordem']:>2}. {s['ferramenta']:<18} {marca:<4} {s['entrada']}")
        if s["erro"]:
            print(f"      -> {s['saida']}")
    for d in p.decisoes:
        print(f"\n-- decisão {d['unidade_id']}: {d['nivel_agente']} (regra: {d['nivel_regra']}, {d['regra_id']}) -> {d['status']}")
        print(f"   ações: {d['acoes']}")
        print(f"   por quê: {d['justificativa']}")
        if d["diverge_da_regra"]:
            print(f"   divergência: {d['divergencia_da_regra']}")
        print(f"   evidências: {d['ids_tiroteios']} {d['ids_relatos']} | reavaliar: {d['reavaliar_em']}")
    for pend in p.pendencias.values():
        print(f"\n-- pergunta ao gerente ({pend['unidade_id']}): {pend['pergunta']}\n   motivo: {pend['motivo']}")
    print(f"\nResumo:\n{ex['resumo']}")


if __name__ == "__main__":
    main()
