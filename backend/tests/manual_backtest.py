"""Backtest de 24/01/2025 com chamadas REAIS ao modelo (gasta crédito). O placar da regra não gasta.

Uso, a partir de backend/:
    python -m tests.manual_backtest              só o placar da regra
    python -m tests.manual_backtest agente       regra + agente (6 citadas e 8 controles; alguns minutos)
    python -m tests.manual_backtest comentario   regra + comentário do agente sobre os erros da regra
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from app.agente import backtest
from app.regra import placar as placar_regra
from tests.manual_fase_a import _carregar_env


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    _carregar_env()
    modo = sys.argv[1] if len(sys.argv) > 1 else "regra"
    regra = placar_regra.placar_do_dia()
    print(f"== regra {regra['versao_regra']}: citadas {regra['citadas_acerto_exato']}/{regra['citadas_total']} "
          f"(até um nível: {regra['citadas_ate_um_nivel']}) | controle em baixo "
          f"{regra['controle_em_baixo']}/{regra['controle_total']}")
    if modo == "agente":
        p = backtest.rodar_agente(regra=regra)
        r = p["regra_nas_mesmas_unidades"]
        print(f"\n== agente ({p['modelo']}, {p['execucoes']} execuções), referência {p['hora_de_referencia']}")
        print(f"   citadas: agente {p['citadas_acerto_exato']}/{p['citadas_total']} x regra {r['citadas_acerto_exato']}"
              f"/{p['citadas_total']} | controle em baixo: agente {p['controle_em_baixo']}/{p['controle_total']} x "
              f"regra {r['controle_em_baixo']}/{p['controle_total']} | erros para baixo: agente "
              f"{p['erros_para_baixo']} x regra {r['erros_para_baixo']} | sem resposta: {p['sem_resposta']}")
        for x in p["unidades"]:
            marca = "ok   " if x["acertou"] else ("BAIXO" if (x["erro_niveis"] or 0) < 0 else "erro ")
            print(f"   {marca} {'ctl' if x['controle'] else 'GAB'} {x['nome'][4:34]:<30} esperado {x['nivel_esperado']:<6}"
                  f" regra {x['nivel_regra']:<6} agente {str(x['nivel_agente']):<6} "
                  f"{'[divergiu] ' if x['divergiu_da_regra'] else ''}{x['justificativa'][:110]}")
        saida = Path(__file__).resolve().parents[2] / "data" / "placar_agente_2025-01-24.json"
        saida.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\ngravado em {saida} (executado em {p['executado_em']})")
    if modo == "comentario":
        print("\n== comentário do agente sobre os erros da regra ==\n")
        print(backtest.comentar_erros(regra)["comentario"])


if __name__ == "__main__":
    main()
