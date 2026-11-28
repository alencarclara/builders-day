"""Ligação agendada: simulação, no navegador do celular, da ligação que no produto real sai pelo Twilio.

O gerente marca a hora (horário de Brasília, hoje) para ligar ao paciente de um atendimento afetado. Quem testa
abre /l/{codigo} no próprio celular; na hora, a página "toca" e, ao atender, a conversa é a mesma da ligação
simulada (api/ligacao.py), com a voz do ElevenLabs quando configurada. Nenhum telefone é pedido nem gravado.

Status: 'agendada', 'atendida' e 'cancelada' ficam no banco; 'tocando' (da hora até 15 min depois) e 'perdida'
(depois disso, sem atender) saem da hora, pelo relógio da plataforma.
"""
from __future__ import annotations

import html
import json
import re
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app import clock, servicos
from app.agente import ligacao
from app.api.ligacao import CSS_CONVERSA, JS_CONVERSA, _base, voz_da_primeira_fala
from app.limites import Limitador, contar_execucao, ip_de

router = APIRouter()

TOCA_POR = timedelta(minutes=15)       # depois disso, sem atender, a ligação é perdida
FOLGA_ATENDER = timedelta(seconds=30)  # relógio do celular adiantado: aceita atender um pouco antes
FOLGA_PASSADO = timedelta(minutes=1)   # agendar "agora" com o minuto já começado
_HORA = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)")

# Criar não chama o modelo (não entra em contar_execucao), mas o deploy é aberto: limite por IP.
limitador_de_agendamento = Limitador(60, 10)


def _vigente_fechada(p: Any, unidade_id: str) -> Any:
    vigente = p.decisao_vigente(unidade_id)
    if vigente is None or vigente.nivel not in ("alto", "critico"):
        raise HTTPException(409, "só há ligação quando a unidade está em nível alto ou crítico, com a decisão valendo")
    return vigente


def status_de(reg: dict[str, Any], agora: datetime) -> str:
    if reg["status"] != "agendada":
        return reg["status"]
    if agora < reg["hora"]:
        return "agendada"
    return "tocando" if agora < reg["hora"] + TOCA_POR else "perdida"


def _pagina(base: str, codigo: str) -> str:
    """Endereço único para todas as ligações: /ligacao toca a próxima agendada. /l/{codigo} continua valendo."""
    return f"{base}/ligacao"


def resumo(p: Any, atendimento_id: str, base: str) -> dict[str, Any] | None:
    """A ligação agendada mais recente do atendimento, para a agenda do gerente (hora ainda em UTC)."""
    regs = p.ligacoes_agendadas_do_atendimento(atendimento_id)
    if not regs:
        return None
    r = regs[-1]
    return {"codigo": r["codigo"], "hora": r["hora"], "status": status_de(r, p.agora()),
            "pagina": _pagina(base, r["codigo"])}


def _local(d: datetime) -> str:
    return clock.local(d).isoformat(timespec="seconds")


def _ou_404(p: Any, codigo: str) -> dict[str, Any]:
    reg = p.ligacao_agendada(codigo)
    if reg is None:
        raise HTTPException(404, "ligação agendada não encontrada")
    return reg


class PedidoAgendamento(BaseModel):
    hora: str = Field(max_length=5)


@router.post("/atendimentos/{atendimento_id}/ligacao-agendada", status_code=201)
def agendar(atendimento_id: str, pedido: PedidoAgendamento, request: Request) -> dict[str, Any]:
    """Agenda a ligação simulada para hoje, na hora dada (HH:MM, Brasília). Não chama o modelo."""
    p = servicos.plataforma()
    atendimento = p.obter_atendimento(atendimento_id)
    if atendimento is None:
        raise HTTPException(404, "atendimento não encontrado")
    _vigente_fechada(p, atendimento.unidade_id)
    m = _HORA.fullmatch(pedido.hora.strip())
    if not m:
        raise HTTPException(422, "hora inválida; use HH:MM, horário de Brasília")
    agora = p.agora()
    hoje = clock.local(agora)
    hora = hoje.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
    if hora < agora - FOLGA_PASSADO:
        raise HTTPException(422, "essa hora já passou; escolha um horário de hoje a partir de agora")
    limitador_de_agendamento.registrar(ip_de(request))
    reg = p.criar_ligacao_agendada(atendimento_id, atendimento.unidade_id, hora, ativa_desde=agora - TOCA_POR)
    if reg is None:
        raise HTTPException(409, "este atendimento já tem uma ligação agendada ou tocando; cancele antes de agendar outra")
    return {"id": reg["id"], "codigo": reg["codigo"], "hora": _local(reg["hora"]), "status": "agendada",
            "pagina": _pagina(_base(request), reg["codigo"])}


@router.get("/l/{codigo}/estado")
def estado(codigo: str) -> dict[str, Any]:
    p = servicos.plataforma()
    reg = _ou_404(p, codigo)
    agora = p.agora()
    a = p.obter_atendimento(reg["atendimento_id"])
    u = p.obter_unidade(reg["unidade_id"])
    return {"status": status_de(reg, agora), "hora": _local(reg["hora"]), "agora": _local(agora),
            "unidade": u.nome if u else reg["unidade_id"], "paciente": a.paciente if a else "",
            "servico": a.servico if a else "", "ligacao_id": reg["ligacao_id"]}


@router.post("/l/{codigo}/atender")
def atender(codigo: str, request: Request) -> dict[str, Any]:
    """O celular atendeu: abre a ligação do agente (chama o modelo) e devolve a primeira fala."""
    p = servicos.plataforma()
    reg = _ou_404(p, codigo)
    agora = p.agora()
    st = status_de(reg, agora + FOLGA_ATENDER)
    if st != "tocando":
        raise HTTPException(409, f"a ligação não está tocando (status: {status_de(reg, agora)})")
    vigente = _vigente_fechada(p, reg["unidade_id"])
    contar_execucao(request)  # a ligação chama o modelo: entra no limite de custo
    if not p.mudar_ligacao_agendada(codigo, "agendada", "atendida"):
        raise HTTPException(409, "a ligação já foi atendida ou cancelada")
    try:
        inicio = ligacao.iniciar(reg["atendimento_id"], vigente.id, p, servicos.chamador_do_teste())
    except Exception as e:
        p.mudar_ligacao_agendada(codigo, "atendida", "agendada")  # volta a tocar: dá para tentar de novo
        if isinstance(e, ValueError):
            raise HTTPException(409, str(e)) from e
        raise
    lid = inicio["ligacao_id"]
    p.ligar_execucao_agendada(codigo, lid)
    saida: dict[str, Any] = {"ligacao_id": lid, "fala": inicio["fala"]}
    audio = voz_da_primeira_fala(lid, inicio["fala"], _base(request))
    if audio:
        saida["audio_url"] = audio
    return saida


@router.post("/l/{codigo}/cancelar")
def cancelar(codigo: str) -> dict[str, Any]:
    """Recusar na página ou cancelar pelo gerente. Só antes de atender e enquanto não foi perdida."""
    p = servicos.plataforma()
    reg = _ou_404(p, codigo)
    st = status_de(reg, p.agora())
    if st not in ("agendada", "tocando") or not p.mudar_ligacao_agendada(codigo, "agendada", "cancelada"):
        raise HTTPException(409, f"não dá para cancelar uma ligação {st}")
    return {"codigo": codigo, "status": "cancelada"}


# ------------------------------------------------------------------ página do celular
_FAIXA = ("<div class=\"faixa\">Ligação simulada: no produto real ela chega pelo telefone (Twilio). "
          "Pacientes e dados fictícios.</div>")

_CSS = """*{box-sizing:border-box}
html,body{margin:0;height:100%}
body{font-family:system-ui,sans-serif;background:#f3f5f2;color:#17211c}
.faixa{position:sticky;top:0;z-index:5;background:#fbeed3;border-bottom:1px solid #e0c98f;padding:8px 16px;font-size:13px;line-height:1.4}
main{max-width:560px;margin:0 auto;padding:16px}
section[hidden]{display:none!important}
h1{font-size:20px;margin:8px 0 4px}.sub{color:#56635b;margin:0 0 16px;font-size:15px}
.conta{font-size:44px;font-weight:700;font-variant-numeric:tabular-nums;margin:18px 0 4px}
.grande{display:block;width:100%;padding:18px;font-size:18px;border-radius:14px;margin-top:18px}
.nota{font-size:14px;color:#56635b;line-height:1.45}
#chamando{position:fixed;inset:0;top:0;z-index:4;background:#0f1f19;color:#fff;display:flex;flex-direction:column;
  align-items:center;justify-content:space-between;padding:72px 24px 48px;text-align:center}
#chamando .quem{font-size:26px;font-weight:600;margin-top:24px;overflow-wrap:anywhere}#chamando .tipo{opacity:.75;margin-top:8px}
.pulso{width:96px;height:96px;border-radius:50%;background:#1f7a5c;margin:32px auto 0;animation:p 1.2s ease-out infinite}
@keyframes p{0%{box-shadow:0 0 0 0 rgba(31,122,92,.7)}100%{box-shadow:0 0 0 36px rgba(31,122,92,0)}}
.botoes{display:flex;gap:48px;justify-content:center;width:100%}
.redondo{width:76px;height:76px;border-radius:50%;border:0;padding:0;display:flex;align-items:center;justify-content:center}
.atender{background:#1f9d55;border-color:#1f9d55}.recusar{background:#d64545;border-color:#d64545}
.rotulo{display:block;margin-top:8px;font-size:14px}
#final h1{margin-top:32px}
#agendar{display:grid;gap:6px;margin-top:16px}#agendar[hidden]{display:none}
.campo{width:100%;padding:12px;font-size:16px;border:1px solid #c9d2cc;border-radius:10px;background:#fff;color:#17211c}
"""

_HTML = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>Ligação agendada</title>
<style>""" + CSS_CONVERSA + _CSS + """</style></head><body>
""" + _FAIXA + """
<main>
<section id="espera">
  <h1 id="u-espera">Carregando…</h1><p class="sub" id="s-espera"></p>
  <div class="nota">A ligação toca em</div><div class="conta" id="conta">--:--</div>
  <div class="nota" id="hora-txt"></div>
  <form id="agendar" hidden>
    <label class="nota" for="ag-atend">Paciente</label>
    <select id="ag-atend" class="campo"></select>
    <label class="nota" for="ag-hora">Horário da ligação (Brasília)</label>
    <input id="ag-hora" class="campo" type="time" required>
    <button class="grande" id="ag-enviar">Agendar ligação</button>
    <p class="nota" id="ag-msg"></p>
  </form>
  <button class="grande" id="ativar">Ativar para receber a ligação</button>
  <p class="nota" id="aviso">Toque no botão acima: sem isso o celular não deixa a página tocar nem vibrar.
  Depois, deixe esta página aberta e a tela ligada até a hora marcada.</p>
</section>
<section id="conversa" hidden>
  <h1 id="u-conversa"></h1><p class="sub">Em ligação com o agente da unidade</p>
  <div id="falas"></div>
  <form id="f"><input id="t" placeholder="Fale ou digite a sua resposta" autocomplete="off">
  <button type="button" class="sec" id="mic" hidden>Falar</button><button>Enviar</button></form>
  <div id="fim"></div>
</section>
<section id="final" hidden><h1 id="titulo-final"></h1><p class="nota" id="msg"></p></section>
</main>
<section id="chamando" hidden>
  <div><div class="tipo">Ligação recebida</div><div class="quem" id="u-chamando"></div>
  <div class="tipo">chamando…</div><div class="pulso"></div>
  <p class="tipo" id="dica" hidden>Toque em Atender para ouvir.</p></div>
  <div class="botoes">
    <div><button class="redondo recusar" id="recusar" aria-label="Recusar"><svg width="30" height="30" viewBox="0 0 24 24" aria-hidden="true" style="transform:rotate(135deg)"><path fill="#fff" d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.25 11.4 11.4 0 0 0 3.6.57 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1c0 1.25.2 2.45.57 3.57a1 1 0 0 1-.25 1z"/></svg></button><span class="rotulo">Recusar</span></div>
    <div><button class="redondo atender" id="atender" aria-label="Atender"><svg width="30" height="30" viewBox="0 0 24 24" aria-hidden="true"><path fill="#fff" d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.25 11.4 11.4 0 0 0 3.6.57 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1c0 1.25.2 2.45.57 3.57a1 1 0 0 1-.25 1z"/></svg></button><span class="rotulo">Atender</span></div>
  </div>
</section>
<script>
let id = null;  // a ligação do agente, aberta ao atender (a conversa usa as rotas /ligacao/{id})
let CODIGO = __CODIGO__;
const UNICA = CODIGO === null;  // /ligacao: sem código, toca a próxima ligação agendada
""" + JS_CONVERSA + """
const $ = x => document.getElementById(x);
let ctx = null, trava = null, ativo = false, toque = null, atendendo = false, horaMs = null, desvio = 0, fim = false;
function mostrar(qual){ for (const s of ['espera','conversa','final','chamando']) $(s).hidden = s !== qual; }
function terminar(titulo, msg){ fim = true; pararToque(); mostrar('final'); $('titulo-final').textContent = titulo;
  $('msg').textContent = msg || ''; }
async function pedirTela(){ try { if ('wakeLock' in navigator) trava = await navigator.wakeLock.request('screen'); } catch (e) {} }
async function ativar(){
  try { const C = window.AudioContext || window.webkitAudioContext; ctx = ctx || new C(); await ctx.resume();
    const b = ctx.createBuffer(1, 1, 22050), s = ctx.createBufferSource(); s.buffer = b; s.connect(ctx.destination); s.start(0);
  } catch (e) {}
  if (navigator.vibrate) navigator.vibrate(1);
  await pedirTela(); ativo = true; $('ativar').hidden = true;
  $('aviso').textContent = 'Pronto. Deixe esta página aberta e a tela ligada: o celular vai tocar na hora marcada.'
    + ('wakeLock' in navigator ? '' : ' Este navegador não mantém a tela acesa sozinho: desligue o bloqueio automático.');
  consultar(); }
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible'){
  if (ativo && (!trava || trava.released)) pedirTela(); if (!id) consultar(); } });
function bip(){ if (!ctx) return; const t0 = ctx.currentTime;
  for (const [a, b] of [[0, 0.4], [0.6, 1.0]]){ const g = ctx.createGain(); g.connect(ctx.destination);
    g.gain.setValueAtTime(0, t0 + a); g.gain.linearRampToValueAtTime(0.3, t0 + a + 0.02);
    g.gain.setValueAtTime(0.3, t0 + b - 0.03); g.gain.linearRampToValueAtTime(0, t0 + b);
    for (const fq of [440, 480]){ const o = ctx.createOscillator(); o.frequency.value = fq; o.connect(g); o.start(t0 + a); o.stop(t0 + b); } }
  if (navigator.vibrate) navigator.vibrate([400, 200, 400]); }
function tocarCampainha(){ if (toque) return; bip(); toque = setInterval(bip, 3000); }
function pararToque(){ if (toque){ clearInterval(toque); toque = null; } if (navigator.vibrate) navigator.vibrate(0); }
function nomes(e){ for (const k of ['u-espera','u-chamando','u-conversa']) $(k).textContent = e.unidade;
  $('s-espera').textContent = 'Atendimento: ' + e.servico + ' · ' + e.paciente; }
function semLigacao(){ CODIGO = null; horaMs = null; mostrar('espera'); pararToque();
  for (const k of ['u-espera','u-chamando','u-conversa']) $(k).textContent = 'Nenhuma ligação agendada';
  $('s-espera').textContent = textoEspera();
  $('conta').textContent = '--:--'; $('hora-txt').textContent = ''; carregarOpcoes(); }
// agendar daqui mesmo: só na página única (/ligacao), quando não há ligação esperando
let opcoesEm = 0, temOpcoes = false;
function textoEspera(){ return temOpcoes ? 'Escolha o paciente e a hora: esta página toca nesse horário.'
  : 'Agende na sala da gerente, aba Agenda. Esta página toca sozinha na hora marcada.'; }
async function carregarOpcoes(){
  if (!UNICA || Date.now() - opcoesEm < 15000) return; opcoesEm = Date.now();
  let j; try { j = await (await fetch('/ligacao-agendada/opcoes', {cache: 'no-store'})).json(); } catch (x) { return; }
  const sel = $('ag-atend'), antes = sel.value; sel.textContent = '';
  for (const a of j.atendimentos || []){ const o = document.createElement('option'); o.value = a.id;
    o.textContent = a.paciente + ' · ' + a.servico + ' ' + a.hora + ' · ' + a.unidade; sel.appendChild(o); }
  if (antes) sel.value = antes;
  if (!$('ag-hora').value) $('ag-hora').value = j.sugestao || '';
  const tem = sel.options.length > 0; temOpcoes = tem; $('agendar').hidden = false; $('ag-enviar').disabled = !tem; sel.disabled = !tem;
  $('ag-msg').textContent = tem ? '' : 'Nenhuma unidade em alto ou crítico agora: sem paciente para ligar.';
  $('s-espera').textContent = textoEspera(); }
$('agendar').addEventListener('submit', async (ev) => { ev.preventDefault();
  const id_ = $('ag-atend').value, hora = $('ag-hora').value; if (!id_ || !hora) return;
  $('ag-enviar').disabled = true; $('ag-msg').textContent = 'Agendando…';
  try { const r = await fetch('/atendimentos/' + encodeURIComponent(id_) + '/ligacao-agendada',
      {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({hora})});
    const j = await r.json();
    if (!r.ok){ $('ag-msg').textContent = j.detail || 'Não deu para agendar.'; $('ag-enviar').disabled = false; return; }
    $('agendar').hidden = true; $('ag-msg').textContent = ''; $('ag-hora').value = ''; opcoesEm = 0;
    CODIGO = j.codigo; consultar();
  } catch (x) { $('ag-msg').textContent = 'Falha de conexão. Tente de novo.'; $('ag-enviar').disabled = false; } });
async function consultar(){
  if (fim || id || atendendo) return;
  if (UNICA && !CODIGO){
    try { const j = await (await fetch('/ligacao-agendada/proxima', {cache: 'no-store'})).json();
      if (!j.codigo) return semLigacao(); CODIGO = j.codigo; } catch (x) { return; } }
  let r, e; try { r = await fetch('/l/' + CODIGO + '/estado', {cache: 'no-store'}); e = await r.json(); } catch (x) { return; }
  if (r.status === 404) return UNICA ? semLigacao() : terminar('Ligação não encontrada', 'Confira o código na sala do gerente.');
  // na página única, ligação cancelada ou perdida antes de atender: volta a esperar a próxima
  if (UNICA && ['perdida','cancelada','atendida'].includes(e.status)){ semLigacao(); return consultar(); }
  desvio = Date.parse(e.agora) - Date.now(); horaMs = Date.parse(e.hora); nomes(e); $('agendar').hidden = true;
  $('hora-txt').textContent = 'Marcada para ' + e.hora.slice(11, 16) + ' (horário de Brasília).';
  if (e.status === 'agendada') mostrar('espera');
  else if (e.status === 'tocando'){ mostrar('chamando'); $('dica').hidden = ativo; if (ativo) tocarCampainha(); }
  else if (e.status === 'perdida') terminar('Ligação perdida', 'Ninguém atendeu em 15 minutos. O gerente pode agendar outra.');
  else if (e.status === 'cancelada') terminar('Ligação recusada', 'Esta ligação foi recusada ou cancelada.');
  else if (e.status === 'atendida') terminar('Ligação já atendida', 'Esta ligação já foi atendida em outra tela.'); }
function contar(){ if (horaMs === null || fim || id) return;
  const s = Math.max(0, Math.round((horaMs - (Date.now() + desvio)) / 1000));
  const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), ss = s % 60, d = n => String(n).padStart(2, '0');
  $('conta').textContent = (h ? h + ':' + d(m) : d(m)) + ':' + d(ss);
  if (s === 0 && !$('espera').hidden) consultar(); }
async function atender(){ if (atendendo) return; atendendo = true; pararToque();
  try { if (ctx) ctx.resume(); } catch (e) {}
  mostrar('conversa'); $('fim').textContent = 'Conectando…';
  try { const r = await fetch('/l/' + CODIGO + '/atender', {method: 'POST'}); const j = await r.json();
    if (!r.ok){ atendendo = false; return terminar('Não foi possível atender', j.detail || ''); }
    id = j.ligacao_id; $('fim').textContent = ''; dizer('agente', j.fala, j.audio_url);
  } catch (e) { atendendo = false; terminar('Falha de conexão', 'Não foi possível atender agora.'); } }
async function recusar(){ pararToque(); try { await fetch('/l/' + CODIGO + '/cancelar', {method: 'POST'}); } catch (e) {}
  terminar('Ligação recusada', 'Você recusou a ligação. O gerente pode agendar outra.'); }
$('ativar').addEventListener('click', ativar); $('atender').addEventListener('click', atender);
$('recusar').addEventListener('click', recusar);
consultar(); setInterval(consultar, 3000); setInterval(contar, 1000);
</script></body></html>"""

_NAO_ENCONTRADA = ("<!doctype html><html lang=\"pt-BR\"><head><meta charset=\"utf-8\">"
                   "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>Ligação não encontrada</title>"
                   "<style>" + _CSS + "</style></head><body>" + _FAIXA +
                   "<main><h1>Ligação não encontrada</h1><p class=\"nota\">Confira o código na sala do gerente.</p>"
                   "</main></body></html>")


def pagina_html(codigo: str | None) -> str:
    return _HTML.replace("__CODIGO__", html.escape(json.dumps(codigo), quote=False))


@router.get("/ligacao-agendada/proxima")
def proxima() -> dict[str, Any]:
    """Código da próxima ligação agendada que ainda vai tocar ou está tocando; null se não há nenhuma."""
    p = servicos.plataforma()
    reg = p.proxima_ligacao_agendada(p.agora() - TOCA_POR)
    return {"codigo": reg["codigo"] if reg else None}


@router.get("/ligacao-agendada/opcoes")
def opcoes() -> dict[str, Any]:
    """Para agendar pela própria página do celular: os atendimentos de unidade em alto ou crítico (decisão
    valendo) que ainda não têm ligação agendada ou tocando, e uma hora sugerida (daqui a 2 minutos)."""
    p = servicos.plataforma()
    agora = p.agora()
    itens = []
    for u in p.listar_unidades():
        vigente = p.decisao_vigente(u.id)
        if vigente is None or vigente.nivel not in ("alto", "critico"):
            continue
        for a in p.ler_agenda(u.id):
            regs = p.ligacoes_agendadas_do_atendimento(a.id)
            if regs and status_de(regs[-1], agora) in ("agendada", "tocando"):
                continue
            itens.append({"id": a.id, "paciente": a.paciente, "servico": a.servico, "hora": a.hora,
                          "unidade": u.nome, "nivel": vigente.nivel})
    sugestao = clock.local(agora + timedelta(minutes=2)).strftime("%H:%M")
    return {"origem": "sintetico", "sugestao": sugestao, "atendimentos": itens}


@router.get("/ligacao", response_class=HTMLResponse, include_in_schema=False)
def pagina_unica() -> HTMLResponse:
    """Endereço único no celular: sem código, a página toca a próxima ligação agendada."""
    return HTMLResponse(pagina_html(None))


@router.get("/l/{codigo}", response_class=HTMLResponse, include_in_schema=False)
def pagina(codigo: str) -> HTMLResponse:
    if servicos.plataforma().ligacao_agendada(codigo) is None:
        return HTMLResponse(_NAO_ENCONTRADA, status_code=404)
    return HTMLResponse(pagina_html(codigo))
