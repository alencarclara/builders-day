"""Execução REAL da remarcação (chama o modelo, gasta crédito) sobre dados SINTÉTICOS em memória.

Roda a fase B em nível alto e, depois, responde como paciente a cada oferta com uma escolha diferente.
Uso, a partir de backend/:  python -m tests.manual_remarcacao
"""
from __future__ import annotations

import sys

from app.agente import loop
from app.contratos import ESCOLHA_NAO_CONSIGO, ESCOLHA_OUTRA_CLINICA, PREFIXO_HORARIO
from tests.fakes import cenario, decisao_vigente
from tests.manual_fase_a import _carregar_env


def _passos(p, eid: str) -> None:
    for s in (x for x in p.passos if x["execucao_id"] == eid):
        print(f"{s['ordem']:>2}. {s['ferramenta']:<22} {'ERRO' if s['erro'] else 'ok':<4} {str(s['entrada'])[:120]}")
        if s["erro"]:
            print(f"      -> {s['saida'][:300]}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    _carregar_env()
    p = cenario()
    eid = loop.executar_fase_b(decisao_vigente(p, "cf-a", "alto"), p)
    respondidas: set[str] = set()
    while p.execucoes[eid]["status"] == "aguardando_humano":  # faz o papel do gerente
        pend = next(x for x in p.pendencias.values() if x["id"] not in respondidas)
        respondidas.add(pend["id"])
        print(f"?? pergunta ao gerente: {pend['pergunta']}\n   resposta: ofereça remarcação.\n")
        loop.retomar(pend["id"], "Esse paciente pode esperar. Ofereça remarcação pelo link.", p)
    print(f"== fase B: {p.execucoes[eid]['status']} ==")
    _passos(p, eid)
    for av in p.avisos:
        print(f"\n[{av['publico']} {av.get('atendimento_id') or ''}] ({len(av['texto'])} caracteres)\n{av['texto']}")

    escolhas = [lambda o: PREFIXO_HORARIO + o["horario_ids"][0], lambda o: ESCOLHA_OUTRA_CLINICA,
                lambda o: ESCOLHA_NAO_CONSIGO]
    for oferta, escolher in zip(list(p.ofertas.values()), escolhas):
        escolha = escolher(oferta)
        p.responder_oferta(oferta["id"], escolha)
        n_avisos = len(p.avisos)
        rid = loop.executar_resposta(oferta["id"], p)
        print(f"\n== resposta '{escolha}' para {oferta['atendimento_id']}: {p.execucoes[rid]['status']} ==")
        _passos(p, rid)
        print("   resultado:", p.ofertas[oferta["id"]]["resultado"])
        for pend in (x for x in p.pendencias.values() if x["execucao_id"] == rid):
            print("   pergunta à equipe:", pend["pergunta"])
        for av in p.avisos[n_avisos:]:
            print(f"   aviso: {av['texto']}")
    print("\n-- agenda ao final:", {a.id: a.status for a in p.agenda})


if __name__ == "__main__":
    main()
