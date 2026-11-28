"""Montagem da plataforma: banco, dados fixos, cliente do Fogo Cruzado e execução do agente em fundo.

As rotas pegam tudo daqui. Os testes trocam as peças com `configurar(...)`.
"""
from __future__ import annotations

import csv
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from app import clock
from app.agente import loop
from app.agente.modelo import Chamador
from app.clients import transito
from app.clients.fogo_cruzado import FogoCruzado
from app.contratos import Atendimento, Gatilho
from app.db import PlataformaSQLite
from app.regra import placar

log = logging.getLogger(__name__)

_trava = threading.Lock()
_plataforma: PlataformaSQLite | None = None
_tipos: dict[str, str] = {}
_chamar: Chamador | None = None  # None = modelo real (OpenRouter ou Anthropic)
_fundo: Callable[[Callable[[], None]], None] | None = None
_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="agente")


def carregar_dados(p: PlataformaSQLite) -> dict[str, str]:
    """Unidades do CNES e tiroteios de 24/01/2025 (data/), gerados por scripts/preparar_dados.py."""
    pasta = placar.dados_dir()
    tipos: dict[str, str] = {}
    try:
        unidades, tipos = placar.carregar_unidades(pasta / "unidades.csv")
        p.inserir_unidades(unidades)
        log.info("%d unidades carregadas de %s", len(unidades), pasta)
    except FileNotFoundError:
        log.warning("sem data/unidades.csv: o painel sobe vazio")
    try:
        n = p.inserir_tiroteios(placar.carregar_tiroteios(), "historico")
        log.info("%d tiroteios históricos carregados", n)
    except FileNotFoundError:
        log.warning("sem tiroteios históricos: a Validação fica sem dados")
    try:
        with open(pasta / "agenda.csv", encoding="utf-8") as f:
            agenda = [Atendimento(r["id"], r["unidade_id"], r["paciente"], r["tipo"], r["servico"], r["hora"],
                                  r["prioridade"], r["microarea"], float(r["lat"]) if r["lat"] else None,
                                  float(r["lon"]) if r["lon"] else None) for r in csv.DictReader(f)]
        p.inserir_agenda(agenda)
        log.info("%d atendimentos fictícios carregados", len(agenda))
    except FileNotFoundError:
        log.warning("sem data/agenda.csv: a fase B não tem pacientes (rode scripts/gerar_agenda.py)")
    return tipos


def _geocodificador():
    """Nominatim (OpenStreetMap), sem chave. GEOCODIFICACAO=0 desliga (o agente pergunta ao gerente)."""
    if os.environ.get("GEOCODIFICACAO", "1") == "0":
        return None
    from app.clients import geocodificacao
    return geocodificacao.localizar


def plataforma() -> PlataformaSQLite:
    global _plataforma, _tipos
    with _trava:
        if _plataforma is None:
            _plataforma = PlataformaSQLite(os.environ.get("DATABASE_PATH", "/data/copiloto.db"),
                                           fogo_cruzado=FogoCruzado.do_ambiente(),
                                           rotas=transito.rota,
                                           geocodificador=_geocodificador(),
                                           ao_salvar_aviso=lambda aid: _em_fundo(lambda: enviar_aviso(aid)))
            # o GTFS leva cerca de 20 s para carregar: fora do caminho da primeira execução do agente
            threading.Thread(target=transito.carregar, name="gtfs", daemon=True).start()
            _tipos = carregar_dados(_plataforma)
        return _plataforma


def tipos() -> dict[str, str]:
    plataforma()
    return _tipos


def configurar(p: PlataformaSQLite, *, tipos_cnes: dict[str, str] | None = None,
               chamar: Chamador | None = None,
               fundo: Callable[[Callable[[], None]], None] | None = None) -> None:
    """Para testes: banco em memória, modelo falso e execução síncrona."""
    global _plataforma, _tipos, _chamar, _fundo
    with _trava:
        _plataforma, _tipos, _chamar, _fundo = p, tipos_cnes or {}, chamar, fundo


def _em_fundo(tarefa: Callable[[], None]) -> None:
    if _fundo is not None:
        _fundo(tarefa)
    else:
        _executor.submit(tarefa)


def _protegido(nome: str, execucao_id: str, tarefa: Callable[[], None]) -> Callable[[], None]:
    """Erro inesperado não some na thread: a execução vai para revisão manual com o motivo."""
    def rodar() -> None:
        try:
            tarefa()
        except Exception as e:
            log.exception("%s falhou na execução %s", nome, execucao_id)
            plataforma().finalizar_execucao(execucao_id, "revisao_manual", f"falha interna: {type(e).__name__}")
    return rodar


def iniciar_fase_b(decisao_id: str) -> str:
    """Cria a execução da fase B e roda o agente em fundo. Devolve o id da execução."""
    p = plataforma()
    d = p.obter_decisao(decisao_id)
    eid = p.criar_execucao(Gatilho("fase_b", d["unidade_id"], decisao_id=decisao_id))
    _em_fundo(_protegido("fase B", eid, lambda: loop.executar_fase_b(decisao_id, p, _chamar, execucao_id=eid)))
    return eid


def iniciar_resposta(oferta_id: str) -> str:
    """O paciente respondeu pelo link: cria a execução e o agente resolve o caso dele em fundo."""
    p = plataforma()
    oferta = p.obter_oferta(oferta_id)
    eid = p.criar_execucao(Gatilho("resposta_paciente", oferta["unidade_id"], oferta_id=oferta_id))
    _em_fundo(_protegido("resposta do paciente", eid,
                         lambda: loop.executar_resposta(oferta_id, p, _chamar, execucao_id=eid)))
    return eid


def iniciar_fase_a(gatilho: Gatilho, execucao_id: str | None = None) -> str:
    """Cria a execução, devolve o id na hora e roda a fase A em fundo.

    Decisão que sai valendo em nível médio segue direto para a fase B (o agente age sozinho
    no médio). Alto, crítico e reabertura esperam o gerente aprovar.
    """
    p = plataforma()
    eid = execucao_id or p.criar_execucao(gatilho)

    def rodar() -> None:
        loop.executar(gatilho, p, _chamar, execucao_id=eid)
        _fase_b_das_medias(eid)

    _em_fundo(_protegido("fase A", eid, rodar))
    return eid


def _fase_b_das_medias(execucao_id: str) -> None:
    for d in plataforma().decisoes_da_execucao(execucao_id):
        if d["status"] == "vigente" and d["nivel"] == "medio":
            iniciar_fase_b(d["id"])


def retomar(pendencia_id: str, resposta: str, gerente: str) -> str:
    """O gerente respondeu a um pedir_humano: grava a resposta e a mesma execução continua em fundo."""
    p = plataforma()
    pend = p.obter_pendencia(pendencia_id)
    eid = pend["execucao_id"]
    p.responder_pendencia(pendencia_id, resposta, gerente)
    fase_b = p.obter_execucao(eid)["gatilho"]["tipo"] == "fase_b"

    def rodar() -> None:
        loop.retomar(pendencia_id, resposta, p, _chamar)
        if not fase_b:
            _fase_b_das_medias(eid)

    _em_fundo(_protegido("retomada", eid, rodar))
    return eid


def atual() -> PlataformaSQLite | None:
    """A plataforma, se já foi montada (o /saude não deve montar o banco)."""
    return _plataforma


# ---------------------------------------------------------------- agendador da reavaliação
def rodar_reavaliacoes_vencidas() -> list[str]:
    """Dispara a fase A para cada unidade com reavaliação vencida. Devolve os ids das execuções.

    Uma execução por unidade, mesmo com várias reavaliações vencidas. Conta no limite de custo;
    se o limite estourar, as que sobraram esperam a próxima volta.
    """
    from fastapi import HTTPException

    from app.limites import limitador
    p = plataforma()
    if clock.modo() == "simulado":
        return []
    por_unidade: dict[str, list[int]] = {}
    for r in p.reavaliacoes_vencidas():
        por_unidade.setdefault(r["unidade_id"], []).append(r["id"])
    disparadas = []
    for unidade_id, ids in por_unidade.items():
        try:
            limitador.registrar("agendador")
        except HTTPException:
            log.warning("limite de custo atingido: %d reavaliações esperam a próxima volta", len(por_unidade))
            break
        p.marcar_reavaliacoes(ids, "disparada")
        disparadas.append(iniciar_fase_a(Gatilho("reavaliacao", unidade_id,
                                                 observacao="Reavaliação agendada: chegou a hora marcada.")))
    return disparadas


def iniciar_agendador(intervalo_s: float | None = None) -> threading.Event:
    """Thread que confere as reavaliações vencidas a cada `intervalo_s`. Devolve o evento que a para."""
    intervalo = intervalo_s or float(os.environ.get("AGENDADOR_INTERVALO_S", "30"))
    parar = threading.Event()

    def volta() -> None:
        while not parar.wait(intervalo):
            try:
                rodar_reavaliacoes_vencidas()
            except Exception:
                log.exception("agendador: falha ao conferir reavaliações")

    threading.Thread(target=volta, name="agendador", daemon=True).start()
    log.info("agendador da reavaliação ligado (a cada %.0f s)", intervalo)
    return parar


# ---------------------------------------------------------------- backtest da Validação
_backtest = {"rodando": False, "iniciado_em": None, "erro": ""}


def estado_backtest() -> dict:
    return dict(_backtest)


def iniciar_backtest() -> bool:
    """Roda o agente de verdade em 24/01/2025 (minutos) e grava o resultado. False se já está rodando."""
    from app.agente import backtest
    with _trava:
        if _backtest["rodando"]:
            return False
        _backtest.update(rodando=True, iniciado_em=clock.agora().isoformat(), erro="")

    def rodar() -> None:
        try:
            plataforma().salvar_backtest(backtest.rodar_agente(chamar=_chamar))
        except Exception as e:
            log.exception("backtest falhou")
            _backtest["erro"] = f"{type(e).__name__}: {e}"[:300]
        finally:
            _backtest["rodando"] = False

    _em_fundo(rodar)
    return True



# ---------------------------------------------------------------- envio real dos avisos (PLANO 2.7)
LIMITE_EMAIL_HORA = int(os.environ.get("LIMITE_EMAIL_HORA", "25"))
LIMITE_SMS_HORA = int(os.environ.get("LIMITE_SMS_HORA", "5"))
_PUBLICO = {"equipe": "à equipe", "paciente": "ao paciente", "coordenacao": "à coordenação"}


def _texto_email(aviso: dict, unidade: str) -> str:
    return (
        "Este é um aviso de TESTE do Copiloto do Programa Acesso (Builders Day Rio).\n"
        "Você recebe porque informou este e-mail na tela. Pacientes, agenda e contatos são fictícios.\n\n"
        f"Aviso {_PUBLICO.get(aviso.get('publico'), '')} · {unidade}\n"
        "------------------------------------------------------------\n"
        f"{aviso.get('texto', '')}\n"
        "------------------------------------------------------------\n"
        "Redigido pelo agente; a decisão de fechar ou reabrir a unidade é sempre do gerente.\n"
    )


def enviar_aviso(aviso_id: str, p: PlataformaSQLite | None = None) -> list[dict]:
    """Manda o aviso para o contato de quem testa. Devolve o que foi registrado em `envios`.

    E-mail: todos os avisos daquele teste. SMS: só o aviso ao paciente (o que leva o link), para
    gastar pouco. Nada sai se a decisão não estiver valendo, nem acima do limite por destinatário.
    """
    from datetime import timedelta

    from app.clients import avisos as canal
    p = p or plataforma()
    aviso = p.obter_aviso(aviso_id)
    contato = p.contato_da_decisao(aviso.get("decisao_id")) if aviso else None
    if not contato:
        return []  # ninguém pediu para receber: fica só na caixa de saída
    decisao = p.obter_decisao(aviso["decisao_id"])
    u = p.obter_unidade(aviso.get("unidade_id") or "")
    unidade = u.nome if u else ""
    desde = p.agora() - timedelta(hours=1)
    registros = []

    def registrar(c: str, destino: str, r: "canal.Resultado") -> None:
        status = "enviado" if r.enviado else "nao_enviado"
        p.registrar_envio(aviso_id, c, destino, status, r.motivo)
        registros.append({"canal": c, "status": status, "motivo": r.motivo})

    alvos = []
    if contato.get("email"):
        alvos.append(("email", contato["email"], LIMITE_EMAIL_HORA))
    if contato.get("celular") and aviso.get("publico") == "paciente":
        alvos.append(("sms", contato["celular"], LIMITE_SMS_HORA))
    for c, destino, limite in alvos:
        if not decisao or decisao.get("status") != "vigente":
            registrar(c, destino, canal.Resultado(False, "a decisão ainda não está valendo (espera o gerente)"))
        elif p.envios_recentes(destino, desde) >= limite:
            registrar(c, destino, canal.Resultado(False, f"limite de {limite} envios por hora para este contato"))
        elif c == "email":
            registrar(c, destino, canal.enviar_email(
                destino, f"[Teste · Copiloto] Aviso {_PUBLICO.get(aviso.get('publico'), '')} · {unidade}",
                _texto_email(aviso, unidade)))
        else:
            registrar(c, destino, canal.enviar_sms(destino, f"[Teste] {aviso.get('texto', '')}"))
    return registros
