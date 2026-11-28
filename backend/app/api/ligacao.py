"""Ligação do agente ao paciente quando a unidade fecha (nível alto ou crítico, decisão valendo).

Dois canais para a mesma conversa:
  - telefone, pelo Twilio: POST /atendimentos/{id}/ligacao com o número de quem está testando;
  - voz no navegador, sem conta nenhuma: a página GET /ligacao/{id}, rotulada como ligação simulada.

Os pacientes são fictícios. O telefone que toca é o de quem informou o próprio número no teste; o número
não é gravado no banco.
"""
from __future__ import annotations

import html
import logging
import os
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as Demorou
from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from app import servicos
from app.agente import ligacao
from app.clients import telefonia_twilio as tel
from app.clients import voz_elevenlabs as voz
from app.limites import contar_execucao

log = logging.getLogger("ligacao")
router = APIRouter()

ESPERA_S = 8.0          # quanto o Twilio espera por uma fala antes de ouvir "só um instante"
MAX_ESPERAS = 3
_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ligacao")
_em_andamento: dict[str, Future] = {}
_esperas: dict[str, int] = {}
_ultimo_audio: dict[str, tuple[str, str]] = {}  # ligação -> (última fala do agente, id do áudio dela)


def _base(request: Request) -> str:
    base = os.environ.get("BASE_URL") or os.environ.get("RAILWAY_PUBLIC_DOMAIN") or ""
    if base and not base.startswith("http"):
        base = "https://" + base
    return (base or str(request.base_url)).rstrip("/")


def _xml(corpo: str) -> Response:
    return Response(content=corpo, media_type="application/xml")


# ------------------------------------------------------------------ voz do ElevenLabs (opcional)
def _audio_url(base: str, audio_id: str | None) -> str | None:
    return f"{base}/voz/audio/{audio_id}.mp3" if audio_id else None


def _com_voz(ligacao_id: str, r: dict[str, Any]) -> dict[str, Any]:
    """Gera o áudio da fala do agente (se o ElevenLabs estiver configurado) e põe o id em r["audio_id"].

    Roda dentro da mesma tarefa que produz a fala, então a espera do webhook do Twilio já cobre a síntese.
    """
    fala = r.get("fala") or ""
    if fala and voz.configurado():
        aid = voz.falar(fala)
        if aid:
            r["audio_id"] = aid
            _ultimo_audio[ligacao_id] = (fala, aid)
    return r


def _responder_com_voz(ligacao_id: str, dito: str, p: Any, chamar: Any) -> dict[str, Any]:
    return _com_voz(ligacao_id, ligacao.responder(ligacao_id, dito, p, chamar))


def _aquecer_frases_fixas() -> None:
    for frase in (tel.ESPERE, ligacao.FALA_DE_CONTINGENCIA):
        voz.fixo(frase)


def _audio_fixo(base: str, frase: str) -> str | None:
    """Áudio já pronto de uma frase fixa; nunca sintetiza dentro do webhook."""
    return _audio_url(base, voz.fixo_pronto(frase)) if voz.configurado() else None


def _audio_da_ultima_fala(ligacao_id: str, falas_do_agente: list[str]) -> str | None:
    guardado = _ultimo_audio.get(ligacao_id)
    if guardado and falas_do_agente and guardado[0] == falas_do_agente[-1] and voz.obter(guardado[1]):
        return guardado[1]
    return None


def voz_da_primeira_fala(ligacao_id: str, fala: str, base: str) -> str | None:
    """URL do áudio da primeira fala (ElevenLabs), ou None sem voz. Usada ao abrir a ligação e ao atender a agendada.

    A primeira fala vira áudio antes de discar: /voz/{id}/inicio só toca o que já está pronto.
    """
    if not voz.configurado():
        return None
    audio = _audio_url(base, _com_voz(ligacao_id, {"fala": fala}).get("audio_id"))
    if not (voz.fixo_pronto(tel.ESPERE) and voz.fixo_pronto(ligacao.FALA_DE_CONTINGENCIA)):
        _executor.submit(_aquecer_frases_fixas)
    return audio


@router.get("/voz/audio/{audio_id}.mp3", include_in_schema=False)
def audio_da_voz(audio_id: str) -> Response:
    audio = voz.obter(audio_id)
    if audio is None:
        raise HTTPException(404, "áudio não encontrado")
    return Response(content=audio, media_type="audio/mpeg")


class Pedido(BaseModel):
    telefone: str = Field(default="", max_length=24)


@router.post("/atendimentos/{atendimento_id}/ligacao", status_code=201)
def abrir_ligacao(atendimento_id: str, pedido: Pedido, request: Request) -> dict[str, Any]:
    """Abre a ligação para o paciente de um atendimento afetado.

    Com `telefone` e o Twilio configurado, o telefone informado toca. Sem isso, devolve o endereço da
    ligação simulada no navegador. Só vale com a unidade em nível alto ou crítico, decisão valendo.
    """
    p = servicos.plataforma()
    atendimento = p.obter_atendimento(atendimento_id)
    if atendimento is None:
        raise HTTPException(404, "atendimento não encontrado")
    vigente = p.decisao_vigente(atendimento.unidade_id)
    if vigente is None or vigente.nivel not in ("alto", "critico"):
        raise HTTPException(409, "só há ligação quando a unidade está em nível alto ou crítico, com a decisão valendo")
    numero = tel.normalizar(pedido.telefone) if pedido.telefone.strip() else ""
    if numero and not tel.telefone_valido(numero):
        raise HTTPException(422, "número de telefone inválido; use DDD e número")
    contar_execucao(request)  # cada ligação chama o modelo várias vezes: entra no limite de custo
    try:
        inicio = ligacao.iniciar(atendimento_id, vigente.id, p, servicos.chamador_do_teste())
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    lid, base = inicio["ligacao_id"], _base(request)
    saida: dict[str, Any] = {"ligacao_id": lid, "primeira_fala": inicio["fala"], "pagina": f"{base}/ligacao/{lid}",
                             "canal": "navegador", "origem": "sintetico"}
    audio = voz_da_primeira_fala(lid, inicio["fala"], base)
    if audio:
        saida["audio_url"] = audio
    if numero:
        r = tel.ligar(numero, f"{base}/voz/{lid}/inicio")
        saida.update(canal="telefone" if r["ok"] else "navegador", telefone=tel.mascarar(numero),
                     discagem="discando" if r["ok"] else f"não foi possível ligar: {r.get('motivo', '')}")
    return saida


@router.get("/ligacao/{ligacao_id}/estado")
def ver_ligacao(ligacao_id: str, request: Request) -> dict[str, Any]:
    try:
        e = ligacao.estado(ligacao_id, servicos.plataforma())
    except ValueError as erro:
        raise HTTPException(404, str(erro)) from erro
    if voz.configurado():  # reaproveita o áudio da última fala do agente; nunca sintetiza aqui
        aid = _audio_da_ultima_fala(ligacao_id, [t["texto"] for t in e["transcricao"] if t["quem"] == "agente"])
        if aid:
            e["audio_url"] = _audio_url(_base(request), aid)
    return e


class Fala(BaseModel):
    texto: str = Field(default="", max_length=600)


@router.post("/ligacao/{ligacao_id}/fala")
def falar(ligacao_id: str, f: Fala, request: Request) -> dict[str, Any]:
    """Canal de texto e de voz no navegador: entra a fala do paciente, sai a do agente (com audio_url se houver voz)."""
    try:
        r = _responder_com_voz(ligacao_id, f.texto, servicos.plataforma(), servicos.chamador_do_teste())
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    aid = r.pop("audio_id", None)
    if aid:
        r["audio_url"] = _audio_url(_base(request), aid)
    return r


# ------------------------------------------------------------------ voz pelo Twilio (TwiML)
def _fim(ligacao_id: str) -> None:
    _em_andamento.pop(ligacao_id, None)
    _esperas.pop(ligacao_id, None)


def _responder_ao_twilio(ligacao_id: str, request: Request) -> Response:
    """Espera a fala do agente. Se demorar, o paciente ouve "só um instante" e o Twilio pergunta de novo."""
    base, futuro = _base(request), _em_andamento.get(ligacao_id)
    contingencia = _audio_fixo(base, ligacao.FALA_DE_CONTINGENCIA)
    if futuro is None:
        return _xml(tel.twiml_falar_e_desligar(ligacao.FALA_DE_CONTINGENCIA, contingencia))
    try:
        r = futuro.result(timeout=ESPERA_S)  # a tarefa gera a fala e o áudio dela: a espera cobre os dois
    except Demorou:
        _esperas[ligacao_id] = _esperas.get(ligacao_id, 0) + 1
        if _esperas[ligacao_id] > MAX_ESPERAS:
            _fim(ligacao_id)
            return _xml(tel.twiml_falar_e_desligar(ligacao.FALA_DE_CONTINGENCIA, contingencia))
        return _xml(tel.twiml_esperar(f"{base}/voz/{ligacao_id}/continua", _audio_fixo(base, tel.ESPERE)))
    except Exception:
        log.exception("ligação %s: falha ao responder", ligacao_id)
        _fim(ligacao_id)
        return _xml(tel.twiml_falar_e_desligar(ligacao.FALA_DE_CONTINGENCIA, contingencia))
    _fim(ligacao_id)
    audio = _audio_url(base, r.get("audio_id")) if r.get("fala") else None
    if r.get("encerrada"):
        return _xml(tel.twiml_falar_e_desligar(r.get("fala") or "Obrigada. Até logo.", audio))
    return _xml(tel.twiml_falar_e_ouvir(r["fala"], f"{base}/voz/{ligacao_id}/fala", audio))


@router.post("/voz/{ligacao_id}/inicio", include_in_schema=False)
def voz_inicio(ligacao_id: str, request: Request) -> Response:
    """O paciente atendeu: o Twilio pede a primeira fala, que já foi preparada ao abrir a ligação."""
    try:
        e = ligacao.estado(ligacao_id, servicos.plataforma())
    except ValueError:
        return _xml(tel.twiml_falar_e_desligar("Desculpe, esta ligação não está mais disponível."))
    falas = [t["texto"] for t in e["transcricao"] if t["quem"] == "agente"]
    base = _base(request)
    if e["encerrada"] or not falas:
        return _xml(tel.twiml_falar_e_desligar(ligacao.FALA_DE_CONTINGENCIA,
                                               _audio_fixo(base, ligacao.FALA_DE_CONTINGENCIA)))
    audio = _audio_url(base, _audio_da_ultima_fala(ligacao_id, falas)) if voz.configurado() else None
    return _xml(tel.twiml_falar_e_ouvir(falas[-1], f"{base}/voz/{ligacao_id}/fala", audio))


@router.post("/voz/{ligacao_id}/fala", include_in_schema=False)
async def voz_fala(ligacao_id: str, request: Request) -> Response:
    """O Twilio entrega o que o paciente disse (SpeechResult), já transcrito."""
    # corpo application/x-www-form-urlencoded, lido sem depender de python-multipart
    campos = parse_qs((await request.body()).decode("utf-8", "replace"))
    dito = (campos.get("SpeechResult") or [""])[0][:600]
    if ligacao_id not in _em_andamento:
        p, chamar = servicos.plataforma(), servicos.chamador_do_teste()
        _em_andamento[ligacao_id] = _executor.submit(_responder_com_voz, ligacao_id, dito, p, chamar)
    return _responder_ao_twilio(ligacao_id, request)


@router.post("/voz/{ligacao_id}/continua", include_in_schema=False)
def voz_continua(ligacao_id: str, request: Request) -> Response:
    return _responder_ao_twilio(ligacao_id, request)


# ------------------------------------------------------------------ ligação simulada no navegador
# Peças da conversa no navegador, usadas aqui e na página da ligação agendada (api/ligacao_agendada.py).
# O JS espera `id` (a ligação) declarado antes e os elementos #falas, #f, #t, #mic e #fim.
CSS_CONVERSA = """#falas{display:flex;flex-direction:column;gap:8px;min-height:220px}
.f{padding:10px 12px;border-radius:12px;max-width:85%;line-height:1.45}
.agente{background:#fff;border:1px solid #c9d1ca;align-self:flex-start}
.paciente{background:#dff2ea;align-self:flex-end}
form{display:flex;gap:8px;margin-top:14px}input{flex:1;padding:10px;border:1px solid #c9d1ca;border-radius:8px;font-size:16px}
button{padding:10px 14px;border-radius:8px;border:1px solid #0e6a52;background:#0e6a52;color:#fff;font-size:15px;cursor:pointer}
button.sec{background:#fff;color:#0e6a52}.ouvir{display:block;margin-top:6px;padding:4px 10px;font-size:13px}#fim{margin-top:14px;font-size:14px;color:#56635b}
"""

JS_CONVERSA = """const falas = document.getElementById('falas'), t = document.getElementById('t');
let encerrada = false, tocando = null;
function vozDoNavegador(texto){ if ('speechSynthesis' in window){ const u = new SpeechSynthesisUtterance(texto);
  u.lang = 'pt-BR'; speechSynthesis.speak(u); } }
function tocar(texto, url, d){ if (!url) return vozDoNavegador(texto);
  const a = new Audio(url); tocando = a;
  a.play().catch(err => { if (err && err.name === 'NotAllowedError'){
      // o navegador bloqueia som antes do primeiro clique: oferece o botão em vez de ficar mudo
      const b = document.createElement('button'); b.type = 'button'; b.className = 'sec ouvir'; b.textContent = 'Ouvir';
      b.onclick = () => { b.remove(); tocando = a; a.play().catch(() => vozDoNavegador(texto)); }; d.appendChild(b);
    } else vozDoNavegador(texto); }); }
function dizer(quem, texto, url, falar = true){ const d = document.createElement('div'); d.className = 'f ' + quem;
  d.textContent = texto; falas.appendChild(d); d.scrollIntoView({behavior:'smooth'});
  if (quem === 'agente' && falar) tocar(texto, url, d); }
async function enviar(texto){ if (encerrada) return; dizer('paciente', texto || '(silêncio)'); t.value = ''; t.disabled = true;
  try { const r = await fetch('/ligacao/' + id + '/fala', {method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({texto})}); const j = await r.json(); if (j.fala) dizer('agente', j.fala, j.audio_url);
    if (j.encerrada){ encerrada = true; document.getElementById('fim').textContent =
      'Ligação encerrada. Resultado registrado: ' + (j.resultado || '—') + '.'; document.getElementById('f').hidden = true; } }
  catch (e) { dizer('agente', 'Não foi possível continuar a ligação agora.'); }
  t.disabled = false; t.focus(); }
document.getElementById('f').addEventListener('submit', e => { e.preventDefault(); enviar(t.value.trim()); });
const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
if (Rec){ const mic = document.getElementById('mic'); mic.hidden = false; const rec = new Rec(); rec.lang = 'pt-BR';
  rec.onresult = e => enviar(e.results[0][0].transcript); rec.onend = () => { mic.textContent = 'Falar'; };
  mic.addEventListener('click', () => { speechSynthesis.cancel(); if (tocando) tocando.pause(); mic.textContent = 'Ouvindo…';
    rec.start(); }); }
"""

_PAGINA = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Ligação simulada</title>
<style>
body{font-family:system-ui,sans-serif;max-width:560px;margin:0 auto;padding:16px;background:#f3f5f2;color:#17211c}
.faixa{background:#fbeed3;border:1px solid #e0c98f;border-radius:8px;padding:8px 12px;font-size:13px;margin-bottom:12px}
""" + CSS_CONVERSA + """</style></head><body>
<div class="faixa"><b>Ligação simulada no navegador.</b> Dados fictícios: nenhum paciente real. As falas do agente
são geradas na hora pelo modelo; a voz é sintetizada (ElevenLabs quando configurado, senão a do seu navegador).</div>
<div id="falas"></div>
<form id="f"><input id="t" placeholder="Fale ou digite a resposta do paciente" autocomplete="off">
<button type="button" class="sec" id="mic" hidden>Falar</button><button>Enviar</button></form>
<div id="fim"></div>
<script>
const id = __ID__;
""" + JS_CONVERSA + """fetch('/ligacao/' + id + '/estado').then(r => r.json()).then(e => { const ts = e.transcricao || [];
  // só a última fala é dita ao abrir a página (com a voz do ElevenLabs, se veio audio_url)
  ts.forEach((x, i) => dizer(x.quem, x.texto, i === ts.length - 1 ? e.audio_url : null, i === ts.length - 1 && !e.encerrada));
  if (e.encerrada){ encerrada = true; document.getElementById('f').hidden = true;
    document.getElementById('fim').textContent = 'Ligação encerrada. Resultado registrado: ' + (e.resultado || '—') + '.'; } });
</script></body></html>"""


@router.get("/ligacao/{ligacao_id}", response_class=HTMLResponse, include_in_schema=False)
def pagina_da_ligacao(ligacao_id: str) -> HTMLResponse:
    try:
        ligacao.estado(ligacao_id, servicos.plataforma())
    except ValueError:
        return HTMLResponse("<h1>Ligação não encontrada</h1>", status_code=404)
    import json
    return HTMLResponse(_PAGINA.replace("__ID__", html.escape(json.dumps(ligacao_id), quote=False)))
