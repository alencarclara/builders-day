"""Ligação telefônica pelo Twilio (API REST de chamadas e TwiML).

Variáveis: TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM (número com voz, formato +55...). Na conta
de teste do Twilio, só é possível ligar para números verificados no painel, e a ligação começa com um
aviso da própria Twilio.

O Twilio conduz a ligação chamando as rotas /voz/... do nosso servidor, que respondem em TwiML: o que
falar (<Say>, ou <Play> com o áudio da voz do ElevenLabs) e quando ouvir o paciente (<Gather input="speech">).
"""
from __future__ import annotations

import html
import logging
import os
import re
from typing import Any

import httpx

log = logging.getLogger("telefonia")

TEMPO_LIMITE_S = 10.0
IDIOMA = "pt-BR"
_E164 = re.compile(r"^\+[1-9]\d{9,14}$")


def configurado() -> bool:
    return all(os.environ.get(v) for v in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM"))


def telefone_valido(numero: str) -> bool:
    return bool(_E164.match(numero or ""))


def normalizar(numero: str) -> str:
    """Aceita o número como as pessoas digitam no Brasil e devolve no formato +55DDDNÚMERO."""
    so_digitos = re.sub(r"\D", "", numero or "")
    if (numero or "").strip().startswith("+"):
        return "+" + so_digitos
    if len(so_digitos) in (10, 11):  # DDD + número
        return "+55" + so_digitos
    if so_digitos.startswith("55") and len(so_digitos) in (12, 13):
        return "+" + so_digitos
    return "+" + so_digitos if so_digitos else ""


def mascarar(numero: str) -> str:
    return f"{numero[:3]}…{numero[-4:]}" if len(numero) > 7 else "…"


def ligar(para: str, url_de_voz: str, *, cliente: Any = httpx) -> dict[str, Any]:
    """Pede ao Twilio para discar. Nunca levanta: devolve {"ok": bool, "sid" | "motivo"}."""
    if not configurado():
        return {"ok": False, "motivo": "telefonia não configurada (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM)"}
    if not telefone_valido(para):
        return {"ok": False, "motivo": "número de telefone inválido"}
    sid = os.environ["TWILIO_ACCOUNT_SID"]
    try:
        r = cliente.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
                         auth=(sid, os.environ["TWILIO_AUTH_TOKEN"]), timeout=TEMPO_LIMITE_S,
                         data={"To": para, "From": os.environ["TWILIO_FROM"], "Url": url_de_voz, "Method": "POST"})
    except Exception as e:
        log.warning("Twilio sem resposta (%s)", type(e).__name__)
        return {"ok": False, "motivo": f"sem resposta do Twilio ({type(e).__name__})"}
    if r.status_code in (200, 201):
        try:
            return {"ok": True, "sid": r.json().get("sid")}
        except Exception:
            return {"ok": True, "sid": None}
    try:
        detalhe = (r.json() or {}).get("message", "")
    except Exception:
        detalhe = ""
    log.warning("Twilio recusou a ligação: %s %s", r.status_code, detalhe[:200])
    return {"ok": False, "motivo": f"Twilio respondeu {r.status_code}" + (f": {detalhe}"[:220] if detalhe else "")}


# ------------------------------------------------------------------ TwiML
def _say(texto: str, audio_url: str | None = None) -> str:
    """Com o áudio da voz do ElevenLabs, toca o MP3 (<Play>); sem ele, a voz do Twilio diz o texto (<Say>)."""
    if audio_url:
        return f"<Play>{html.escape(audio_url)}</Play>"
    voz = os.environ.get("TWILIO_VOZ", "")
    atributo = f' voice="{html.escape(voz, quote=True)}"' if voz else ""
    return f'<Say language="{IDIOMA}"{atributo}>{html.escape(texto)}</Say>'


def twiml_falar_e_ouvir(fala: str, url_da_fala: str, audio_url: str | None = None) -> str:
    """Diz a fala e fica ouvindo o paciente. Sem resposta, chama a mesma rota com a fala vazia."""
    acao = html.escape(url_da_fala, quote=True)
    return ('<?xml version="1.0" encoding="UTF-8"?><Response>'
            f'<Gather input="speech" language="{IDIOMA}" speechTimeout="auto" timeout="6" action="{acao}" '
            f'method="POST" actionOnEmptyResult="true">{_say(fala, audio_url)}</Gather>'
            f'<Redirect method="POST">{acao}</Redirect></Response>')


def twiml_falar_e_desligar(fala: str, audio_url: str | None = None) -> str:
    return f'<?xml version="1.0" encoding="UTF-8"?><Response>{_say(fala, audio_url)}<Hangup/></Response>'


ESPERE = "Só um instante, por favor."


def twiml_esperar(url_de_continuacao: str, audio_url: str | None = None) -> str:
    """O agente ainda está pensando: avisa e volta a perguntar pelo resultado."""
    return ('<?xml version="1.0" encoding="UTF-8"?><Response>' + _say(ESPERE, audio_url)
            + f'<Pause length="2"/><Redirect method="POST">{html.escape(url_de_continuacao, quote=True)}</Redirect>'
            + '</Response>')
