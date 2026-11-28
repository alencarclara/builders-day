"""Envio real dos avisos: e-mail pelo Resend e SMS pela Twilio (PLANO 2.7).

Só para o contato que QUEM TESTA informou na tela. Pacientes são fictícios e nunca recebem nada.
Sem chave, com o serviço fora do ar ou com a conta de teste recusando, o aviso fica na caixa de
saída como "não enviado", com um motivo legível, e o fluxo do agente segue (REGRAS, seção 4).

Resend:  POST https://api.resend.com/emails  (Bearer RESEND_API_KEY; from, to, subject, text)
Twilio:  POST https://api.twilio.com/2010-04-01/Accounts/{SID}/Messages.json  (Basic SID:TOKEN; To, From, Body)
"""
from __future__ import annotations

import logging
import os
import re
import time
import unicodedata
from dataclasses import dataclass

import httpx

log = logging.getLogger(__name__)

TEMPO_LIMITE_S = 10.0
TENTATIVAS = 2

# A Twilio está na conta gratuita (trial). Conferido em 28/11, na API: no trial o SMS só aceita os
# modelos prontos da Twilio (erro 572006: "Trial accounts can only use predefined SMS templates"), com
# texto fixo em inglês ("Reminder: Appt Tue Oct 29..."), e só para celulares verificados (erro 572002).
# Nosso aviso e o link de remarcação não cabem nisso; no trial o SMS não é enviado e a tela avisa.
AVISO_TRIAL = ("Estamos usando a conta gratuita (trial) do serviço de SMS, que não permite enviar o texto "
               "dos nossos avisos. Por isso, apenas o e-mail será enviado. Todos os avisos também aparecem "
               "na caixa de saída da tela, com o link clicável.")
MOTIVO_TRIAL = "conta gratuita (trial) do SMS: só permite mensagens prontas da Twilio; o aviso foi por e-mail"


@dataclass
class Resultado:
    enviado: bool
    motivo: str = ""


def sms_em_trial() -> bool:
    return os.environ.get("TWILIO_TRIAL", "1") != "0"


def email_configurado() -> bool:
    return bool(os.environ.get("RESEND_API_KEY") and os.environ.get("EMAIL_FROM"))


def sms_configurado() -> bool:
    return all(os.environ.get(v) for v in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM"))


def canais() -> dict[str, dict]:
    """Para a tela: o que está ligado e o texto que avisa quem testa."""
    return {
        "email": {"ativo": email_configurado(),
                  "texto": "O e-mail chega a qualquer endereço." if email_configurado()
                  else "Envio de e-mail desligado agora: os avisos ficam na caixa de saída."},
        "sms": {"ativo": sms_configurado() and not sms_em_trial(), "trial": sms_em_trial(),
                "texto": AVISO_TRIAL if sms_em_trial()
                else ("O SMS chega a qualquer celular." if sms_configurado()
                      else "Envio de SMS desligado agora: os avisos ficam na caixa de saída.")},
    }


# ------------------------------------------------------------------ formatos
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalizar_email(texto: str | None) -> str | None:
    t = (texto or "").strip()
    return t if t and EMAIL_RE.match(t) and len(t) <= 200 else None


def normalizar_celular(texto: str | None) -> str | None:
    """Celular brasileiro em E.164 (+55DDNNNNNNNNN). Aceita com ou sem +55, espaços e traços."""
    d = re.sub(r"\D", "", texto or "")
    if d.startswith("55") and len(d) in (12, 13):
        d = d[2:]
    return f"+55{d}" if len(d) in (10, 11) else None


def mascarar(destino: str) -> str:
    """Nunca devolver o contato inteiro numa rota pública."""
    if "@" in destino:
        nome, dominio = destino.split("@", 1)
        return f"{nome[:1]}***@{dominio}"
    return f"{destino[:5]}****{destino[-4:]}"


def sem_acentos(texto: str) -> str:
    """SMS com acento muda de codificação e cabe só 70 caracteres por parte; sem acento, 160."""
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


# ------------------------------------------------------------------ envio
def _post(url: str, **kw) -> httpx.Response:
    ultimo: Exception | None = None
    for tentativa in range(TENTATIVAS):
        if tentativa:
            time.sleep(0.5)
        try:
            r = httpx.post(url, timeout=TEMPO_LIMITE_S, **kw)
        except httpx.HTTPError as e:
            ultimo = e
            continue
        if r.status_code >= 500 or r.status_code == 429:
            ultimo = RuntimeError(f"HTTP {r.status_code}")
            continue
        return r
    raise RuntimeError(f"serviço indisponível ({ultimo})")


def enviar_email(para: str, assunto: str, texto: str) -> Resultado:
    if not email_configurado():
        return Resultado(False, "envio de e-mail desligado (sem chave do Resend)")
    try:
        r = _post("https://api.resend.com/emails",
                  headers={"Authorization": f"Bearer {os.environ['RESEND_API_KEY']}"},
                  json={"from": os.environ["EMAIL_FROM"], "to": [para], "subject": assunto, "text": texto})
    except RuntimeError as e:
        return Resultado(False, f"e-mail: {e}")
    if r.status_code >= 400:
        log.warning("Resend recusou: HTTP %s %s", r.status_code, r.text[:200])
        return Resultado(False, f"e-mail recusado pelo Resend (HTTP {r.status_code})")
    return Resultado(True)


def enviar_sms(para: str, texto: str) -> Resultado:
    if not sms_configurado():
        return Resultado(False, "envio de SMS desligado (sem chave da Twilio)")
    if sms_em_trial():  # não chama a API: o trial recusaria o texto (572006) e gastaria a cota à toa
        return Resultado(False, MOTIVO_TRIAL)
    sid = os.environ["TWILIO_ACCOUNT_SID"]
    try:
        r = _post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                  auth=(sid, os.environ["TWILIO_AUTH_TOKEN"]),
                  data={"To": para, "From": os.environ["TWILIO_FROM"], "Body": sem_acentos(texto)})
    except RuntimeError as e:
        return Resultado(False, f"SMS: {e}")
    if r.status_code >= 400:
        try:
            codigo = r.json().get("code")
        except ValueError:
            codigo = None
        if codigo in (21608, 572002, 572006):  # trial: número não verificado ou texto próprio
            return Resultado(False, MOTIVO_TRIAL)
        if codigo == 21408:  # país não liberado em Geo permissions
            return Resultado(False, "SMS para o Brasil não liberado na conta (Geo permissions)")
        log.warning("Twilio recusou: HTTP %s código %s", r.status_code, codigo)
        return Resultado(False, f"SMS recusado pela Twilio (código {codigo or r.status_code})")
    return Resultado(True)
