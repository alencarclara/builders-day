"""Envio de e-mail pelo Resend (https://resend.com/docs/api-reference/emails/send-email).

Chave em RESEND_API_KEY e remetente em EMAIL_FROM. Sem domínio verificado, o remetente de teste
`onboarding@resend.dev` só entrega no e-mail de quem criou a conta do Resend.

Nunca levanta exceção: devolve {"enviado": bool, "id" | "motivo"}. Sem chave, com o serviço fora ou
com o pedido recusado, o aviso continua na caixa de saída, marcado como não enviado.
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any

import httpx

log = logging.getLogger("email")

URL = "https://api.resend.com/emails"
TEMPO_LIMITE_S = 10.0
TENTATIVAS = 2


def configurado() -> bool:
    return bool(os.environ.get("RESEND_API_KEY") and os.environ.get("EMAIL_FROM"))


def enviar(para: str, assunto: str, texto: str, *, cliente: Any = httpx) -> dict[str, Any]:
    if not configurado():
        return {"enviado": False, "motivo": "e-mail não configurado (RESEND_API_KEY e EMAIL_FROM)"}
    corpo = {"from": os.environ["EMAIL_FROM"], "to": [para], "subject": assunto, "text": texto}
    motivo = ""
    for tentativa in range(TENTATIVAS):
        try:
            r = cliente.post(URL, json=corpo, timeout=TEMPO_LIMITE_S,
                             headers={"Authorization": f"Bearer {os.environ['RESEND_API_KEY']}"})
        except Exception as e:  # sem conexão, tempo limite
            motivo = f"sem resposta do Resend ({type(e).__name__})"
        else:
            if r.status_code in (200, 201):
                try:
                    return {"enviado": True, "id": r.json().get("id")}
                except Exception:
                    return {"enviado": True, "id": None}
            try:
                detalhe = (r.json() or {}).get("message", "")
            except Exception:
                detalhe = ""
            motivo = f"Resend respondeu {r.status_code}" + (f": {detalhe}"[:200] if detalhe else "")
            if r.status_code not in (429, 500, 502, 503, 504):
                break  # pedido recusado: repetir não adianta
        time.sleep(1.0 * (tentativa + 1))
    log.warning("e-mail não enviado: %s", motivo)
    return {"enviado": False, "motivo": motivo}
