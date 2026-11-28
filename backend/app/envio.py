"""Envio real dos avisos de uma execução para quem pediu para recebê-los (PLANO 2.7).

Os pacientes são fictícios: o único destinatário é o endereço que a pessoa que está testando informou.
Travas (em código):
  1. só saem avisos de execução `concluida`: até a conferência passar, o agente ainda pode corrigi-los;
  2. por público e por atendimento, vale o aviso mais recente;
  3. no máximo MAX_POR_PEDIDO avisos por pedido;
  4. cada aviso sai uma vez por destinatário.
Sem chave ou com o provedor fora, nada quebra: o aviso continua na caixa de saída como "não enviado".
"""
from __future__ import annotations

import re
from typing import Any, Callable

from app.clients import email_resend

MAX_POR_PEDIDO = 12
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s.]{2,24}$")
_ROTULO = {"equipe": "à equipe", "coordenacao": "à coordenação", "paciente": "ao paciente"}
RODAPE = ("\n\n--\nDemonstração do Copiloto do Programa Acesso (Builders Day Rio). Dados fictícios: nenhum paciente "
          "real. Você recebeu esta mensagem porque informou este endereço para ver os avisos do teste.")


def email_valido(endereco: str) -> bool:
    return bool(_EMAIL.match(endereco or ""))


def avisos_a_enviar(avisos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """O mais recente de cada público e atendimento, na ordem em que foram escritos."""
    ultimo: dict[tuple[str, str], dict[str, Any]] = {}
    for a in avisos:
        ultimo[(a.get("publico") or "", a.get("atendimento_id") or "")] = a
    return list(ultimo.values())[:MAX_POR_PEDIDO]


def enviar_avisos(p: Any, execucao_id: str, para: str,
                  enviar: Callable[[str, str, str], dict[str, Any]] | None = None) -> dict[str, Any]:
    """Manda por e-mail os avisos da execução. Devolve o que saiu e o que ficou, com o motivo."""
    execucao = p.obter_execucao(execucao_id)
    if execucao is None:
        return {"ok": False, "motivo": "execução não encontrada", "enviados": 0, "avisos": []}
    if execucao["status"] != "concluida":
        return {"ok": False, "enviados": 0, "avisos": [],
                "motivo": f"a execução está '{execucao['status']}'; os avisos só saem depois de concluída e conferida"}
    if not email_valido(para):
        return {"ok": False, "motivo": "endereço de e-mail inválido", "enviados": 0, "avisos": []}
    enviar = enviar or email_resend.enviar
    resultado = []
    for a in avisos_a_enviar(p.listar_avisos(execucao_id)):
        marca = f"enviado:{para.lower()}"
        if marca in (a.get("envio") or ""):
            resultado.append({"aviso_id": a["id"], "publico": a.get("publico"), "enviado": False,
                              "motivo": "já enviado a este endereço"})
            continue
        assunto = f"[Teste · Programa Acesso] Aviso {_ROTULO.get(a.get('publico'), '')}".strip()
        r = enviar(para, assunto, a["texto"] + RODAPE)
        p.marcar_envio(a["id"], marca if r.get("enviado") else "nao_enviado")
        resultado.append({"aviso_id": a["id"], "publico": a.get("publico"), "enviado": bool(r.get("enviado")),
                          "motivo": r.get("motivo", "")})
    enviados = sum(x["enviado"] for x in resultado)
    return {"ok": enviados > 0, "enviados": enviados, "avisos": resultado, "origem": "ao_vivo",
            "motivo": "" if enviados else (resultado[0]["motivo"] if resultado else "a execução não tem avisos")}
