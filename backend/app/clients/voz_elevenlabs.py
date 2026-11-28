"""Voz da ligação pelo ElevenLabs (só texto para fala).

O agente continua escrevendo cada fala e o Twilio continua discando e ouvindo; o ElevenLabs só transforma a
fala em áudio MP3, que o Twilio toca com <Play> e a página simulada toca com Audio(). Sem chave, ou com
qualquer falha, devolve None e quem chamou volta à voz de antes (<Say> ou a voz do navegador).

Variáveis: ELEVENLABS_API_KEY (liga a voz), ELEVENLABS_VOICE_ID (padrão: voz em português da biblioteca
pública, aprovada pelo time), ELEVENLABS_MODELO (padrão: eleven_flash_v2_5, o de menor latência que fala
português).

Os áudios ficam em memória, sob um id aleatório (não o texto), e só os últimos MAX_AUDIOS são guardados.
"""
from __future__ import annotations

import logging
import os
import secrets
import threading
from collections import OrderedDict
from typing import Any

import httpx

log = logging.getLogger("voz")

URL = "https://api.elevenlabs.io/v1/text-to-speech/{voz}"
VOZ_PADRAO = "nTlnHbWVNC3Uiuychvrv"
MODELO_PADRAO = "eleven_flash_v2_5"
FORMATO = "mp3_22050_32"     # MP3 leve: o Twilio toca com <Play> e a linha telefônica não pede mais que isso
TEMPO_LIMITE_S = 4.0
MAX_CARACTERES = 600
MAX_AUDIOS = 300

_audios: OrderedDict[str, bytes] = OrderedDict()
_fixos: dict[str, str] = {}   # frases fixas ("só um instante", contingência) -> id do áudio, geradas uma vez
_fixos_audio: dict[str, bytes] = {}
_trava = threading.Lock()


def configurado() -> bool:
    return bool(os.environ.get("ELEVENLABS_API_KEY"))


def sintetizar(texto: str, *, cliente: Any = httpx) -> bytes | None:
    """Gera o MP3 da fala. Nunca levanta: sem chave, texto vazio ou longo, erro ou resposta vazia, devolve None."""
    chave = os.environ.get("ELEVENLABS_API_KEY", "")
    texto = (texto or "").strip()
    if not chave or not texto or len(texto) > MAX_CARACTERES:
        return None
    voz = os.environ.get("ELEVENLABS_VOICE_ID") or VOZ_PADRAO
    try:
        r = cliente.post(URL.format(voz=voz), params={"output_format": FORMATO}, timeout=TEMPO_LIMITE_S,
                         headers={"xi-api-key": chave, "Content-Type": "application/json", "Accept": "audio/mpeg"},
                         json={"text": texto, "model_id": os.environ.get("ELEVENLABS_MODELO") or MODELO_PADRAO})
        if r.status_code != 200 or not r.content:
            log.warning("ElevenLabs não gerou a voz: HTTP %s, %d bytes", r.status_code, len(r.content or b""))
            return None
        return r.content
    except Exception as e:
        log.warning("ElevenLabs sem resposta (%s)", type(e).__name__)
        return None


def guardar(audio: bytes) -> str:
    aid = secrets.token_urlsafe(16)
    with _trava:
        _audios[aid] = audio
        while len(_audios) > MAX_AUDIOS:
            _audios.popitem(last=False)
    return aid


def obter(aid: str) -> bytes | None:
    with _trava:
        return _audios.get(aid) or _fixos_audio.get(aid)


def falar(texto: str) -> str | None:
    """Sintetiza e guarda; devolve o id do áudio ou None (aí quem chamou usa a voz de antes)."""
    if not configurado():
        return None
    audio = sintetizar(texto)
    return guardar(audio) if audio else None


def fixo(texto: str) -> str | None:
    """Áudio de uma frase fixa, gerado uma vez e reaproveitado (fora do limite). Não chamar dentro do webhook."""
    aid = fixo_pronto(texto)
    if aid is None and configurado():
        audio = sintetizar(texto)
        if audio:
            aid = secrets.token_urlsafe(16)
            with _trava:
                _fixos_audio[aid] = audio
                _fixos[texto] = aid
    return aid


def fixo_pronto(texto: str) -> str | None:
    """Id do áudio de uma frase fixa, só se já foi gerado: não sintetiza, serve dentro do webhook."""
    return _fixos.get(texto)


def limpar() -> None:
    with _trava:
        _audios.clear()
        _fixos.clear()
        _fixos_audio.clear()
