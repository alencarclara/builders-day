"""Página pública do paciente: escolher a remarcação pelo link de uso único (docs/REMARCACAO.md).

O código do link é a única proteção da página, então: token inválido, expirado ou já usado
devolvem a mesma resposta; a página mostra só o rótulo fictício do paciente; e a escolha é um
valor de lista fechada, nunca texto livre.
"""
from __future__ import annotations

import html
from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from app import clock, servicos
from app.contratos import ESCOLHA_NAO_CONSIGO, ESCOLHA_OUTRA_CLINICA, PREFIXO_HORARIO
from app.limites import contar_execucao

router = APIRouter()

INDISPONIVEL = "Este link não está mais disponível. Para remarcar, procure a sua unidade de saúde."
_DIAS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")

_CSS = """
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:#f3f5f2;color:#17211c}
main{max-width:520px;margin:0 auto;padding:22px 18px 40px}
.aviso{font-size:13px;background:#fbeed3;color:#5a3a00;border-radius:8px;padding:8px 12px;margin-bottom:18px}
h1{font-size:22px;line-height:1.25;margin:0 0 8px}p{font-size:16px;line-height:1.5;margin:0 0 14px;color:#34413a}
.dados{background:#fff;border:1px solid #c9d1ca;border-radius:12px;padding:12px 14px;margin-bottom:18px;font-size:15px}
.dados b{display:block;font-size:13px;color:#56635b;font-weight:600}
button{display:block;width:100%;font:600 17px system-ui,sans-serif;padding:15px 16px;margin:0 0 10px;border-radius:12px;
border:2px solid #0e6a52;background:#0e6a52;color:#fff;cursor:pointer;text-align:left}
button.sec{background:#fff;color:#0e6a52}h2{font-size:15px;margin:20px 0 10px;color:#56635b;font-weight:600}
"""


def _pagina(titulo: str, corpo: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(
        "<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<meta name='robots' content='noindex'><meta name='referrer' content='no-referrer'>"
        f"<title>{html.escape(titulo)}</title><style>{_CSS}</style></head><body><main>"
        "<div class='aviso'>Demonstração com dados fictícios. Nenhum paciente real.</div>"
        f"{corpo}</main></body></html>", status_code=status,
        headers={"Cache-Control": "no-store"})


def _indisponivel() -> HTMLResponse:
    """A mesma resposta para token inexistente, expirado ou já usado."""
    return _pagina("Link indisponível", f"<h1>Link indisponível</h1><p>{INDISPONIVEL}</p>", 404)


def _quando(inicio) -> str:
    local = clock.local(inicio)
    return f"{_DIAS[local.weekday()]}, {local:%d/%m} às {local:%H:%M}"


def _plataforma_do(token: str) -> Any:
    """O link pode ser de uma simulação de 24/01/2025: nesse caso a resposta fica dentro dela."""
    from app import simulacoes
    s = simulacoes.do_token(token)
    return s.p if s else servicos.plataforma()


def _aberta(token: str) -> dict[str, Any] | None:
    if not 8 <= len(token) <= 64:
        return None
    oferta = _plataforma_do(token).oferta_por_token(token)
    return oferta if oferta and oferta["status"] == "aberta" else None


def escolhas_permitidas(oferta: dict[str, Any]) -> list[str]:
    return [PREFIXO_HORARIO + h.id for h in oferta["horarios"]] + [ESCOLHA_OUTRA_CLINICA, ESCOLHA_NAO_CONSIGO]


@router.get("/r/{token}", response_class=HTMLResponse, include_in_schema=False)
def ver_oferta(token: str) -> HTMLResponse:
    oferta = _aberta(token)
    if oferta is None:
        return _indisponivel()
    p = _plataforma_do(token)
    a = p.obter_atendimento(oferta["atendimento_id"])
    u = p.obter_unidade(oferta["unidade_id"])
    botoes = "".join(
        f"<button name='escolha' value='{html.escape(PREFIXO_HORARIO + h.id)}'>{html.escape(_quando(h.inicio))}</button>"
        for h in oferta["horarios"])
    corpo = (
        "<h1>Seu atendimento de hoje foi suspenso por segurança</h1>"
        "<p>Escolha abaixo como prefere continuar. Sua resposta vai direto para a unidade.</p>"
        f"<div class='dados'><b>Paciente</b>{html.escape(a.paciente if a else '')}"
        f"<b style='margin-top:8px'>Atendimento</b>{html.escape(a.servico if a else '')}"
        f"<b style='margin-top:8px'>Unidade</b>{html.escape(u.nome if u else '')}</div>"
        "<form method='post'>"
        + ("<h2>Remarcar na mesma unidade</h2>" + botoes if botoes else "")
        + "<h2>Outras opções</h2>"
        f"<button class='sec' name='escolha' value='{ESCOLHA_OUTRA_CLINICA}'>Quero ser atendido em outra clínica próxima</button>"
        f"<button class='sec' name='escolha' value='{ESCOLHA_NAO_CONSIGO}'>Não consigo em nenhum desses horários</button>"
        "</form>")
    return _pagina("Remarcar atendimento", corpo)


@router.post("/r/{token}", response_class=HTMLResponse, include_in_schema=False)
async def responder_oferta(token: str, request: Request) -> HTMLResponse:
    oferta = _aberta(token)
    if oferta is None:
        return _indisponivel()
    corpo = (await request.body())[:2000].decode("utf-8", errors="replace")
    escolha = (parse_qs(corpo).get("escolha") or [""])[0]
    if escolha not in escolhas_permitidas(oferta):  # lista fechada: nada além do que foi oferecido
        return _pagina("Opção inválida", "<h1>Opção inválida</h1><p>Volte e escolha uma das opções da página.</p>", 400)
    try:
        contar_execucao(request)  # cada resposta dispara o agente: entra no limite por IP
    except HTTPException as e:
        return _pagina("Tente de novo", f"<h1>Tente de novo em alguns minutos</h1><p>{html.escape(str(e.detail))}</p>",
                       e.status_code)
    from app import simulacoes
    sim = simulacoes.do_token(token)
    oferta_id = (sim.p if sim else servicos.plataforma()).responder_oferta(token, escolha)
    if oferta_id is None:  # outra requisição respondeu primeiro
        return _indisponivel()
    if sim:
        simulacoes.resposta_do_paciente(sim, oferta_id)
    else:
        servicos.iniciar_resposta(oferta_id)
    return _pagina("Resposta recebida",
                   "<h1>Recebemos a sua resposta</h1>"
                   "<p>A unidade vai confirmar por mensagem. Você não precisa fazer mais nada agora.</p>")


def resumo_das_ofertas(p: Any, decisao_id: str) -> list[dict[str, Any]]:
    """Para o painel do gerente: as ofertas de uma decisão, com o link e o estado de cada uma."""
    saida = []
    for o in p.ofertas_da_decisao(decisao_id):
        a = p.obter_atendimento(o["atendimento_id"])
        saida.append({
            "id": o["id"], "atendimento_id": o["atendimento_id"], "paciente": a.paciente if a else "",
            "servico": a.servico if a else "", "status": o["status"], "escolha": o["escolha"],
            "resultado": o["resultado"], "link": p.url_da_oferta(o["token"]),
            "horarios": [{"id": h.id, "inicio": h.inicio} for h in o["horarios"]],
            "expira_em": o["expira_em"], "respondida_em": o["respondida_em"], "concluida_em": o["concluida_em"],
            "origem": "sintetico"})
    return saida
