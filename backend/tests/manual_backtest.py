"""Backtest de 24/01/2025. A regra roda sempre; o agente e o comentário chamam o modelo (gastam crédito).

Uso, a partir de backend/:
    python -m tests.manual_backtest              só a regra, nas duas leituras de horário
    python -m tests.manual_backtest agente       regra + agente (unidades do gabarito e controles)
    python -m tests.manual_backtest comentario   regra + comentário do agente sobre os erros
"""
from __future__ import annotations

import sys

from app.agente import backtest
from tests.fakes import PlataformaMemoria
from tests.manual_fase_a import _carregar_env


def mostrar(p: dict) -> None:
    print(f"\n== {p['quem']} | referência {p['hora_de_referencia']} | horários lidos como {p['leitura_do_horario']} ==")
    print(f"   gabarito: {p['gabarito_acertos']}/{p['gabarito_total']} | controle em baixo: "
          f"{p['controle_acertos']}/{p['controle_total']} | erros para baixo: {p['erros_para_baixo']} | "
          f"sem resposta: {p['sem_resposta']}")
    for x in p["linhas"]:
        marca = "ok  " if x["acertou"] else ("BAIXO" if x["erro_para_baixo"] else "erro")
        print(f"   {marca:<5} {x['grupo']:<8} {x['unidade'][22:52]:<30} esperado {x['esperado']:<7} "
              f"previsto {str(x['previsto']):<7} {x['detalhe'][:90]}")


def plataforma_para(dados: backtest.Dados) -> PlataformaMemoria:
    p = PlataformaMemoria(agora=dados.hora_ref)
    p.unidades = {u.id: u for u in dados.unidades}
    p.tiroteios = list(dados.tiroteios)
    p.origem = "historico"
    return p


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    _carregar_env()
    modo = sys.argv[1] if len(sys.argv) > 1 else "regra"
    for brasilia in (True, False):
        mostrar(backtest.placar_da_regra(backtest.carregar(z_e_brasilia=brasilia)))
    dados = backtest.carregar(z_e_brasilia=True)
    regra = backtest.placar_da_regra(dados)
    if modo == "agente":
        mostrar(backtest.rodar_agente(dados, plataforma_para(dados)))
    if modo == "comentario":
        print("\n== comentário do agente sobre os erros da regra ==\n")
        print(backtest.comentar_erros(regra, dados)["comentario"])


if __name__ == "__main__":
    main()
