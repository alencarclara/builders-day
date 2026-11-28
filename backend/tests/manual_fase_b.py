"""Execução REAL da fase B (chama o modelo, gasta crédito) sobre dados SINTÉTICOS em memória.

Uso, a partir de backend/:  python -m tests.manual_fase_b [nivel]     (padrão: alto)
"""
from __future__ import annotations

import sys

from app.agente import loop
from tests.fakes import cenario, decisao_vigente
from tests.manual_fase_a import _carregar_env


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    _carregar_env()
    nivel = sys.argv[1] if len(sys.argv) > 1 else "alto"
    p = cenario()
    did = decisao_vigente(p, "cf-a", nivel)
    eid = loop.executar_fase_b(did, p)
    ex = p.execucoes[eid]
    respondidas: set[str] = set()
    while ex["status"] == "aguardando_humano":  # faz o papel do gerente
        pend = next(x for x in p.pendencias.values() if x["id"] not in respondidas)
        respondidas.add(pend["id"])
        resposta = "Esse paciente não consegue se deslocar. Remarque para amanhã cedo."
        print(f"\n?? pergunta ao gerente: {pend['pergunta']}\n   motivo: {pend['motivo']}\n   resposta: {resposta}\n")
        loop.retomar(pend["id"], resposta, p)
        ex = p.execucoes[eid]
    print(f"== fase B, nível {nivel}, execução {eid}: {ex['status']} ==")
    for s in p.passos:
        marca = "ERRO" if s["erro"] else "ok"
        entrada = str(s["entrada"])
        print(f"{s['ordem']:>2}. {s['ferramenta']:<22} {marca:<4} {entrada[:110]}")
        if s["erro"] or s["ferramenta"] == "conferir_resultado":
            print(f"      -> {s['saida'][:400]}")
    print("\n-- agenda ao final:", {a.id: a.status for a in p.agenda})
    print("-- reavaliações:", [str(r["quando"]) for r in p.reavaliacoes])
    for av in p.avisos:
        destino = f" -> {av['unidade_destino_id']}" if av["unidade_destino_id"] else ""
        print(f"\n[{av['publico']}{' ' + av['atendimento_id'] if av['atendimento_id'] else ''}{destino}]\n{av['texto']}")
    print(f"\nResumo:\n{ex['resumo']}")


if __name__ == "__main__":
    main()
