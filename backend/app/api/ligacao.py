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
from app.limites import contar_execucao

log = logging.getLogger("ligacao")
router = APIRouter()

ESPERA_S = 8.0          # quanto o Twilio espera por uma fala antes de ouvir "só um instante"
MAX_ESPERAS = 3
_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ligacao")
_em_andamento: dict[str, Future] = {}
_esperas: dict[str, int] = {}


def _base(request: Request) -> str:
    base = os.environ.get("BASE_URL") or os.environ.get("RAILWAY_PUBLIC_DOMAIN") or ""
    if base and not base.startswith("http"):
        base = "https://" + base
    return (base or str(request.base_url)).rstrip("/")


def _xml(corpo: str) -> Response:
    return Response(content=corpo, media_type="application/xml")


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
    if numero:
        r = tel.ligar(numero, f"{base}/voz/{lid}/inicio")
        saida.update(canal="telefone" if r["ok"] else "navegador", telefone=tel.mascarar(numero),
                     discagem="discando" if r["ok"] else f"não foi possível ligar: {r.get('motivo', '')}")
    return saida


@router.get("/ligacao/{ligacao_id}/estado")
def ver_ligacao(ligacao_id: str) -> dict[str, Any]:
    try:
        return ligacao.estado(ligacao_id, servicos.plataforma())
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


class Fala(BaseModel):
    texto: str = Field(default="", max_length=600)


@router.post("/ligacao/{ligacao_id}/fala")
def falar(ligacao_id: str, f: Fala) -> dict[str, Any]:
    """Canal de texto e de voz no navegador: entra a fala do paciente, sai a do agente."""
    try:
        return ligacao.responder(ligacao_id, f.texto, servicos.plataforma(), servicos.chamador_do_teste())
    except ValueError as e:
        raise HTTPException(404, str(e)) from e


# ------------------------------------------------------------------ voz pelo Twilio (TwiML)
def _fim(ligacao_id: str) -> None:
    _em_andamento.pop(ligacao_id, None)
    _esperas.pop(ligacao_id, None)


def _responder_ao_twilio(ligacao_id: str, request: Request) -> Response:
    """Espera a fala do agente. Se demorar, o paciente ouve "só um instante" e o Twilio pergunta de novo."""
    base, futuro = _base(request), _em_andamento.get(ligacao_id)
    if futuro is None:
        return _xml(tel.twiml_falar_e_desligar(ligacao.FALA_DE_CONTINGENCIA))
    try:
        r = futuro.result(timeout=ESPERA_S)
    except Demorou:
        _esperas[ligacao_id] = _esperas.get(ligacao_id, 0) + 1
        if _esperas[ligacao_id] > MAX_ESPERAS:
            _fim(ligacao_id)
            return _xml(tel.twiml_falar_e_desligar(ligacao.FALA_DE_CONTINGENCIA))
        return _xml(tel.twiml_esperar(f"{base}/voz/{ligacao_id}/continua"))
    except Exception:
        log.exception("ligação %s: falha ao responder", ligacao_id)
        _fim(ligacao_id)
        return _xml(tel.twiml_falar_e_desligar(ligacao.FALA_DE_CONTINGENCIA))
    _fim(ligacao_id)
    if r.get("encerrada"):
        return _xml(tel.twiml_falar_e_desligar(r.get("fala") or "Obrigada. Até logo."))
    return _xml(tel.twiml_falar_e_ouvir(r["fala"], f"{base}/voz/{ligacao_id}/fala"))


@router.post("/voz/{ligacao_id}/inicio", include_in_schema=False)
def voz_inicio(ligacao_id: str, request: Request) -> Response:
    """O paciente atendeu: o Twilio pede a primeira fala, que já foi preparada ao abrir a ligação."""
    try:
        e = ligacao.estado(ligacao_id, servicos.plataforma())
    except ValueError:
        return _xml(tel.twiml_falar_e_desligar("Desculpe, esta ligação não está mais disponível."))
    falas = [t["texto"] for t in e["transcricao"] if t["quem"] == "agente"]
    if e["encerrada"] or not falas:
        return _xml(tel.twiml_falar_e_desligar(ligacao.FALA_DE_CONTINGENCIA))
    return _xml(tel.twiml_falar_e_ouvir(falas[-1], f"{_base(request)}/voz/{ligacao_id}/fala"))


@router.post("/voz/{ligacao_id}/fala", include_in_schema=False)
async def voz_fala(ligacao_id: str, request: Request) -> Response:
    """O Twilio entrega o que o paciente disse (SpeechResult), já transcrito."""
    # corpo application/x-www-form-urlencoded, lido sem depender de python-multipart
    campos = parse_qs((await request.body()).decode("utf-8", "replace"))
    dito = (campos.get("SpeechResult") or [""])[0][:600]
    if ligacao_id not in _em_andamento:
        p, chamar = servicos.plataforma(), servicos.chamador_do_teste()
        _em_andamento[ligacao_id] = _executor.submit(ligacao.responder, ligacao_id, dito, p, chamar)
    return _responder_ao_twilio(ligacao_id, request)


@router.post("/voz/{ligacao_id}/continua", include_in_schema=False)
def voz_continua(ligacao_id: str, request: Request) -> Response:
    return _responder_ao_twilio(ligacao_id, request)


# ------------------------------------------------------------------ ligação simulada no navegador
_PAGINA = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Ligação simulada</title>
<style>
body{font-family:system-ui,sans-serif;max-width:560px;margin:0 auto;padding:16px;background:#f3f5f2;color:#17211c}
.faixa{background:#fbeed3;border:1px solid #e0c98f;border-radius:8px;padding:8px 12px;font-size:13px;margin-bottom:12px}
#falas{display:flex;flex-direction:column;gap:8px;min-height:220px}
.f{padding:10px 12px;border-radius:12px;max-width:85%;line-height:1.45}
.agente{background:#fff;border:1px solid #c9d1ca;align-self:flex-start}
.paciente{background:#dff2ea;align-self:flex-end}
form{display:flex;gap:8px;margin-top:14px}input{flex:1;padding:10px;border:1px solid #c9d1ca;border-radius:8px;font-size:16px}
button{padding:10px 14px;border-radius:8px;border:1px solid #0e6a52;background:#0e6a52;color:#fff;font-size:15px;cursor:pointer}
button.sec{background:#fff;color:#0e6a52}#fim{margin-top:14px;font-size:14px;color:#56635b}
</style></head><body>
<div class="faixa"><b>Ligação simulada no navegador.</b> Dados fictícios: nenhum paciente real. As falas do agente
são geradas na hora pelo modelo; a voz é a do seu navegador.</div>
<div id="falas"></div>
<form id="f"><input id="t" placeholder="Fale ou digite a resposta do paciente" autocomplete="off">
<button type="button" class="sec" id="mic" hidden>Falar</button><button>Enviar</button></form>
<div id="fim"></div>
<script>
const id = __ID__, falas = document.getElementById('falas'), t = document.getElementById('t');
let encerrada = false;
function dizer(quem, texto){ const d = document.createElement('div'); d.className = 'f ' + quem; d.textContent = texto;
  falas.appendChild(d); d.scrollIntoView({behavior:'smooth'});
  if (quem === 'agente' && 'speechSynthesis' in window){ const u = new SpeechSynthesisUtterance(texto); u.lang = 'pt-BR';
    speechSynthesis.speak(u); } }
async function enviar(texto){ if (encerrada) return; dizer('paciente', texto || '(silêncio)'); t.value = ''; t.disabled = true;
  try { const r = await fetch('/ligacao/' + id + '/fala', {method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({texto})}); const j = await r.json(); if (j.fala) dizer('agente', j.fala);
    if (j.encerrada){ encerrada = true; document.getElementById('fim').textContent =
      'Ligação encerrada. Resultado registrado: ' + (j.resultado || '—') + '.'; document.getElementById('f').hidden = true; } }
  catch (e) { dizer('agente', 'Não foi possível continuar a ligação agora.'); }
  t.disabled = false; t.focus(); }
document.getElementById('f').addEventListener('submit', e => { e.preventDefault(); enviar(t.value.trim()); });
const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
if (Rec){ const mic = document.getElementById('mic'); mic.hidden = false; const rec = new Rec(); rec.lang = 'pt-BR';
  rec.onresult = e => enviar(e.results[0][0].transcript); rec.onend = () => { mic.textContent = 'Falar'; };
  mic.addEventListener('click', () => { speechSynthesis.cancel(); mic.textContent = 'Ouvindo…'; rec.start(); }); }
fetch('/ligacao/' + id + '/estado').then(r => r.json()).then(e => { (e.transcricao || []).forEach(x => dizer(x.quem, x.texto));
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
