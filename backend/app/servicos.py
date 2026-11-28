"""Montagem da plataforma: banco, dados fixos, cliente do Fogo Cruzado e execução do agente em fundo.

As rotas pegam tudo daqui. Os testes trocam as peças com `configurar(...)`.
"""
from __future__ import annotations

import contextvars
import csv
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from app import clock, contexto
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
    da_requisicao = contexto.plataforma.get()  # requisição de uma simulação isolada (?sim=)
    if da_requisicao is not None:
        return da_requisicao
    with _trava:
        if _plataforma is None:
            _plataforma = PlataformaSQLite(os.environ.get("DATABASE_PATH", "/data/copiloto.db"),
                                           fogo_cruzado=FogoCruzado.do_ambiente(),
                                           rotas=transito.rota,
                                           geocodificador=_geocodificador())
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
        global _tiroteios_vistos
        _tiroteios_vistos = None
        _plataforma, _tipos, _chamar, _fundo = p, tipos_cnes or {}, chamar, fundo


def chamador_do_teste() -> Chamador | None:
    """O modelo falso injetado pelos testes; None em produção (cada tarefa usa o modelo dela)."""
    return _chamar


def _em_fundo(tarefa: Callable[[], None]) -> None:
    # o trabalho em fundo herda o contexto da requisição: numa simulação, segue no banco dela
    ctx = contextvars.copy_context()
    if _fundo is not None:
        _fundo(lambda: ctx.run(tarefa))
    else:
        _executor.submit(ctx.run, tarefa)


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


def iniciar_fase_a(gatilho: Gatilho) -> str:
    """Cria a execução, devolve o id na hora e roda a fase A em fundo.

    Decisão que sai valendo em nível médio segue direto para a fase B (o agente age sozinho
    no médio). Alto, crítico e reabertura esperam o gerente aprovar.
    """
    p = plataforma()
    eid = p.criar_execucao(gatilho)

    def rodar() -> None:
        loop.executar(gatilho, p, _chamar, execucao_id=eid)
        _fase_b_das_medias(eid)

    _em_fundo(_protegido("fase A", eid, rodar))
    return eid


def _fase_b_das_medias(execucao_id: str) -> None:
    for d in plataforma().decisoes_da_execucao(execucao_id):
        if d["status"] == "vigente" and d["nivel"] == "medio":
            if not _dispensar_fase_b(execucao_id, d):
                iniciar_fase_b(d["id"])


def _dispensar_fase_b(execucao_id: str, d: dict) -> bool:
    """Reavaliação que mantém o médio não refaz a fase B nem reescreve os avisos à equipe.

    Só dispensa quando a fase B da decisão anterior (também em médio) chegou a `concluida`.
    Como a próxima reavaliação só é marcada pela fase B, a dispensa agenda ela mesma, no
    `reavaliar_em` da nova decisão, e grava um passo `fase_b_dispensada` na execução da fase A.
    """
    if d.get("nivel_anterior") != "medio":
        return False
    p = plataforma()
    anterior = p.decisao_substituida_por(d["id"])
    fase_b = p.fase_b_concluida_da_decisao(anterior) if anterior else None
    if not fase_b:
        return False
    p.agendar_reavaliacao(d["unidade_id"], d["reavaliar_em"], execucao_id)
    ordem = max((s["ordem"] for s in p.listar_passos(execucao_id)), default=0) + 1
    p.salvar_passo(execucao_id, ordem, "fase_b_dispensada",
                   {"decisao_id": d["id"], "decisao_anterior": anterior, "execucao_fase_b": fase_b},
                   f"Nível mantido em médio: a fase B da decisão {anterior} já foi concluída "
                   f"({fase_b}); nenhum aviso novo. Reavaliação agendada.", 0, None, False)
    log.info("fase B dispensada para %s: nível mantido em médio (fase B %s concluída)", d["id"], fase_b)
    return True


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


# ---------------------------------------------------------------- recuperação no boot
MOTIVO_REINICIO = "o serviço reiniciou durante a execução"


def recuperar_execucoes_orfas() -> list[str]:
    """Roda uma vez no boot, antes do agendador. Execução 'rodando' nessa hora não tem thread
    nenhuma cuidando dela (o processo anterior morreu): vai para revisão manual pelo mesmo caminho
    das outras falhas. Na fase A, a unidade do gatilho fica com o nível da regra se ainda não tinha
    decisão desta execução. 'aguardando_humano' não é órfã e fica como está. A ligação também fica:
    ela guarda a conversa e segue 'rodando' entre as falas, sem thread no executor.
    Devolve os ids recuperados."""
    p = plataforma()
    recuperadas = []
    for e in p.execucoes_rodando():
        tipo = e["gatilho"].get("tipo")
        if tipo == "ligacao":
            continue
        try:
            conversa = p.carregar_conversa(e["id"]) or {}
            fase = loop.FASE_B if tipo == "fase_b" else loop.FASE_R if tipo == "resposta_paciente" else loop.FASE_A
            ja_decididas = [d["unidade_id"] for d in p.decisoes_da_execucao(e["id"])]
            loop._revisao_manual(e["id"], e["unidade_id"], fase, loop._PlataformaCarimbada(p, fase),
                                 MOTIVO_REINICIO, conversa.get("metricas") or e.get("metricas"), ja_decididas)
            recuperadas.append(e["id"])
        except Exception:  # uma falha não impede as outras nem a subida do serviço
            log.exception("recuperação: falha na execução %s", e["id"])
    log.info("recuperação no boot: %d execuções órfãs foram para revisão manual", len(recuperadas))
    return recuperadas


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


# ---------------------------------------------------------------- prazo da pergunta ao gerente
def expirar_pendencias_vencidas() -> list[str]:
    """Pergunta do agente sem resposta há mais de PRAZO_PENDENCIA_MIN minutos (padrão 15; 0 desliga):
    a execução deixa de esperar e vai para revisão manual. Na fase A, a unidade fica com o nível da regra.
    Devolve os ids das pendências expiradas."""
    from datetime import datetime, timedelta, timezone

    prazo_min = float(os.environ.get("PRAZO_PENDENCIA_MIN", "15"))
    p = plataforma()
    if prazo_min <= 0 or clock.modo() == "simulado":
        return []
    limite = p.agora() - timedelta(minutes=prazo_min)
    expiradas = []
    for pend in p.listar_pendencias(abertas=True):
        criada = datetime.fromisoformat(pend["criada_em"])
        if criada.tzinfo is None:
            criada = criada.replace(tzinfo=timezone.utc)
        if criada > limite:
            continue
        try:
            loop.expirar_pendencia(pend["id"], p)
        except ValueError:  # a execução já seguiu por outro caminho; só fecha a pergunta
            log.info("pendência %s vencida sem execução esperando", pend["id"])
        p.responder_pendencia(pend["id"], f"(sem resposta em {prazo_min:g} min; seguiu para revisão manual)", "sistema")
        expiradas.append(pend["id"])
    return expiradas


# ---------------------------------------------------------------- gatilho: tiroteio novo
_CENTRO_DO_RIO, _RAIO_DA_CIDADE_M = (-22.90, -43.35), 70_000
_tiroteios_vistos: set[str] | None = None


def rodar_tiroteios_novos() -> list[str]:
    """Acorda o agente quando o Fogo Cruzado registra um tiroteio novo perto de uma unidade.

    Uma execução por tiroteio, para a unidade da atenção primária mais próxima dentro do raio da
    regra-guarda; as vizinhas ficam com o agente, que as avalia na mesma execução. Só dispara se a
    regra vê risco e a unidade ainda não tem decisão nesse nível nem proposta esperando o gerente.
    A primeira volta só toma nota do que já existia. Conta no limite de custo, como as reavaliações.
    GATILHO_TIROTEIO=0 desliga. Devolve os ids das execuções.
    """
    global _tiroteios_vistos
    from datetime import timedelta

    from fastapi import HTTPException

    from app.contratos import ORDEM_NIVEL
    from app.ferramentas import no_escopo
    from app.limites import limitador
    from app.regra import guarda

    p = plataforma()
    if clock.modo() == "simulado" or os.environ.get("GATILHO_TIROTEIO", "1") == "0":
        return []
    agora = p.agora()
    desde = agora - timedelta(hours=guarda.janela_maxima_h())
    recentes, _ = p.buscar_tiroteios(*_CENTRO_DO_RIO, _RAIO_DA_CIDADE_M, desde, agora)  # sincroniza com o Fogo Cruzado
    ids = {t.id for t in recentes}
    if _tiroteios_vistos is None:
        _tiroteios_vistos = ids
        return []
    novos = sorted((t for t in recentes if t.id not in _tiroteios_vistos), key=lambda t: t.quando)
    _tiroteios_vistos |= ids
    if not novos:
        return []
    unidades = [u for u in p.listar_unidades() if no_escopo(u)]
    situacao = p.situacao_das_unidades()
    disparadas: list[str] = []
    feitas: set[str] = set()
    for t in novos:
        perto = min(((guarda.distancia_m(u.lat, u.lon, t.lat, t.lon), u.id, u) for u in unidades), default=None)
        if perto is None or perto[0] > guarda.raio_maximo_m() or perto[1] in feitas:
            continue
        distancia, _, u = perto
        regra = guarda.avaliar(u, recentes, p.ler_relatos(u.id, desde), agora)
        s = situacao.get(u.id) or {}
        vigente = s.get("vigente") or {}
        ja_coberta = vigente.get("nivel") in ORDEM_NIVEL and ORDEM_NIVEL[vigente["nivel"]] >= ORDEM_NIVEL[regra.nivel]
        if regra.nivel == "baixo" or s.get("aguardando") or ja_coberta:
            continue
        try:
            limitador.registrar("agendador")
        except HTTPException:
            log.warning("limite de custo atingido: tiroteio %s espera a próxima volta", t.id)
            _tiroteios_vistos.discard(t.id)
            break
        feitas.add(u.id)
        disparadas.append(iniciar_fase_a(Gatilho(
            "tiroteio", u.id, tiroteio_id=t.id,
            observacao=f"Tiroteio novo registrado no Fogo Cruzado a {round(distancia)} m da unidade.")))
    return disparadas


def iniciar_agendador(intervalo_s: float | None = None) -> threading.Event:
    """Thread que confere as reavaliações vencidas a cada `intervalo_s`. Devolve o evento que a para."""
    intervalo = intervalo_s or float(os.environ.get("AGENDADOR_INTERVALO_S", "30"))
    parar = threading.Event()

    def volta() -> None:
        while not parar.wait(intervalo):
            for nome, tarefa in (("reavaliações", rodar_reavaliacoes_vencidas),
                                 ("perguntas sem resposta", expirar_pendencias_vencidas),
                                 ("tiroteios novos", rodar_tiroteios_novos)):
                try:
                    tarefa()
                except Exception:  # uma falha não impede as outras nem para o laço
                    log.exception("agendador: falha em %s", nome)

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
