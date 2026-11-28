"""PlataformaSQLite: o protocolo `contratos.Plataforma` sobre SQLite.

Uma conexão compartilhada, protegida por trava: a aplicação roda numa instância só
(PLANO 2.1) e o agente roda em threads de fundo.
"""
from __future__ import annotations

import json
import logging
import math
import os
import secrets
import sqlite3
import threading
import uuid
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Protocol

from app import clock
from app.agenda_ficticia import gerar_horarios
from app.contratos import (Atendimento, DecisaoVigente, Gatilho, Horario, Origem, Relato, StatusExecucao,
                           Tiroteio, Unidade)
from app.regra.guarda import distancia_m

log = logging.getLogger(__name__)

_ESQUEMA = (Path(__file__).with_name("schema.sql")).read_text(encoding="utf-8")
_CAMPOS_DATA = ("reavaliar_em", "criada_em")  # campos de decisão que voltam como datetime
_SINCRONIA_S = 120  # não consulta o Fogo Cruzado de novo antes disso


class FonteTiroteios(Protocol):
    """O que o cliente do Fogo Cruzado oferece (app.clients.fogo_cruzado)."""

    def buscar(self, desde: datetime, ate: datetime) -> list[Tiroteio]: ...


def _novo_id(prefixo: str) -> str:
    return f"{prefixo}-{uuid.uuid4().hex[:10]}"


def _iso(d: datetime) -> str:
    if d.tzinfo is None:
        raise ValueError("datetime sem fuso horário")
    return d.astimezone(timezone.utc).isoformat()


def _data(texto: str | None) -> datetime | None:
    return datetime.fromisoformat(texto) if texto else None


def _json_padrao(valor: Any) -> Any:
    if isinstance(valor, datetime):
        return _iso(valor)
    if isinstance(valor, date):
        return valor.isoformat()
    raise TypeError(f"não sei gravar {type(valor).__name__} em JSON")


def _dump(valor: Any) -> str:
    return json.dumps(valor, default=_json_padrao, ensure_ascii=False)


class PlataformaSQLite:
    def __init__(self, caminho: str | Path = ":memory:", *,
                 agora: Callable[[], datetime] = clock.agora,
                 fogo_cruzado: FonteTiroteios | None = None,
                 rotas: Callable[..., dict[str, Any] | None] | None = None,
                 geocodificador: Callable[..., dict[str, Any] | None] | None = None):
        if caminho != ":memory:":
            Path(caminho).parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(str(caminho), check_same_thread=False, isolation_level=None)
        self._con.row_factory = sqlite3.Row
        self._trava = threading.RLock()
        self._agora = agora
        self._fonte = fogo_cruzado
        self._rotas = rotas                    # rota(origem, destino, quando) -> dict | None
        self._geocodificador = geocodificador  # localizar(texto, perto) -> dict | None
        self._sincronizado: tuple[datetime, datetime] | None = None  # (desde, quando)
        self.ultima_consulta_fc: dict[str, str] | None = None  # para o /saude
        with self._trava:
            if caminho != ":memory:":
                self._con.execute("PRAGMA journal_mode=WAL")
            self._con.executescript(_ESQUEMA)

    # ---------------------------------------------------------------- utilidades
    def _q(self, sql: str, args: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._trava:
            return self._con.execute(sql, tuple(args)).fetchall()

    def _x(self, sql: str, args: Iterable[Any] = ()) -> None:
        with self._trava:
            self._con.execute(sql, tuple(args))

    def _muitos(self, sql: str, linhas: list[tuple[Any, ...]]) -> None:
        """Várias linhas numa transação só (sem isso, cada linha é um commit no disco)."""
        with self._trava:
            self._con.execute("BEGIN")
            try:
                self._con.executemany(sql, linhas)
            except Exception:
                self._con.execute("ROLLBACK")
                raise
            self._con.execute("COMMIT")

    def _agora_iso(self) -> str:
        return _iso(self._agora())

    # ---------------------------------------------------------------- carga (só a plataforma usa)
    def inserir_unidades(self, unidades: Iterable[Unidade]) -> None:
        self._muitos(
                "INSERT OR REPLACE INTO unidades VALUES (?, ?, ?, ?, ?, ?)",
                [(u.id, u.nome, u.lat, u.lon, _dump(u.servicos), u.hora_abertura) for u in unidades])

    def inserir_tiroteios(self, tiroteios: Iterable[Tiroteio], origem: str) -> int:
        """Grava no cache. Registro sem coordenada ou sem hora é descartado com log."""
        linhas, recebido = [], self._agora_iso()
        for t in tiroteios:
            if t.lat is None or t.lon is None or t.quando is None:
                log.warning("tiroteio %s descartado: sem coordenada ou sem hora", t.id)
                continue
            linhas.append((t.id, _iso(t.quando), t.lat, t.lon, int(t.acao_policial), t.vitimas, origem, recebido))
        self._muitos(
                "INSERT INTO tiroteios VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
                "quando=excluded.quando, lat=excluded.lat, lon=excluded.lon, acao_policial=excluded.acao_policial, "
                "vitimas=excluded.vitimas, origem=excluded.origem, recebido_em=excluded.recebido_em", linhas)
        return len(linhas)

    def inserir_relatos(self, relatos: Iterable[Relato]) -> None:
        self._muitos("INSERT OR REPLACE INTO relatos VALUES (?, ?, ?, ?, ?)",
                     [(r.id, r.unidade_id, r.texto, _iso(r.quando), r.autor) for r in relatos])

    def salvar_relato(self, unidade_id: str, texto: str, autor: str = "",
                      quando: datetime | None = None) -> str:
        rid = _novo_id("rel")
        self._x("INSERT INTO relatos VALUES (?, ?, ?, ?, ?)",
                (rid, unidade_id, texto, _iso(quando or self._agora()), autor))
        return rid

    def inserir_agenda(self, atendimentos: Iterable[Atendimento]) -> None:
        self._muitos(
                "INSERT OR IGNORE INTO agenda VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",  # não desfaz remarcação
                [(a.id, a.unidade_id, a.paciente, a.tipo, a.servico, a.hora, a.prioridade, a.microarea,
                  a.lat, a.lon, a.status) for a in atendimentos])

    # ---------------------------------------------------------------- fase A: leitura
    def agora(self) -> datetime:
        return self._agora()

    @staticmethod
    def _unidade(r: sqlite3.Row) -> Unidade:
        return Unidade(r["id"], r["nome"], r["lat"], r["lon"], json.loads(r["servicos"]), r["hora_abertura"])

    def obter_unidade(self, unidade_id: str) -> Unidade | None:
        r = self._q("SELECT * FROM unidades WHERE id = ?", (unidade_id,))
        return self._unidade(r[0]) if r else None

    def listar_unidades(self) -> list[Unidade]:
        return [self._unidade(r) for r in self._q("SELECT * FROM unidades ORDER BY nome")]

    def buscar_unidades(self, lat: float, lon: float, raio_m: float) -> list[Unidade]:
        return [u for u in self.listar_unidades() if distancia_m(lat, lon, u.lat, u.lon) <= raio_m]

    def _sincronizar(self, desde: datetime, ate: datetime) -> Origem:
        """Traz o Fogo Cruzado para o cache. Sem fonte, no relógio simulado ou com a API fora: cache."""
        if clock.modo() == "simulado":
            return "historico"
        if self._fonte is None:
            return "cache"
        agora = self._agora()
        s = self._sincronizado
        if s and s[0] <= desde and (agora - s[1]).total_seconds() < _SINCRONIA_S:
            return "ao_vivo"
        try:
            novos = self._fonte.buscar(desde, max(ate, agora))
        except Exception as e:  # a API caiu: segue com o cache e avisa pela origem
            log.warning("Fogo Cruzado indisponível (%s); usando o cache", e)
            self.ultima_consulta_fc = {"origem": "cache", "quando": _iso(agora), "erro": type(e).__name__}
            return "cache"
        self.inserir_tiroteios(novos, "ao_vivo")
        self._sincronizado = (desde, agora)
        self.ultima_consulta_fc = {"origem": "ao_vivo", "quando": _iso(agora), "erro": ""}
        return "ao_vivo"

    def buscar_tiroteios(self, lat: float, lon: float, raio_m: float, desde: datetime,
                         ate: datetime) -> tuple[list[Tiroteio], Origem]:
        origem = self._sincronizar(desde, ate)
        # pré-filtro por retângulo no SQL, distância exata em Python
        dlat = raio_m / 111_320.0
        dlon = raio_m / (111_320.0 * max(math.cos(math.radians(lat)), 0.01))
        linhas = self._q(
            "SELECT * FROM tiroteios WHERE quando BETWEEN ? AND ? AND lat BETWEEN ? AND ? "
            "AND lon BETWEEN ? AND ? ORDER BY quando",
            (_iso(desde), _iso(ate), lat - dlat, lat + dlat, lon - dlon, lon + dlon))
        achados = [Tiroteio(r["id"], datetime.fromisoformat(r["quando"]), r["lat"], r["lon"],
                            bool(r["acao_policial"]), r["vitimas"]) for r in linhas
                   if distancia_m(lat, lon, r["lat"], r["lon"]) <= raio_m]
        if origem != "ao_vivo" and linhas and all(r["origem"] == "sintetico" for r in linhas):
            origem = "sintetico"
        return achados, origem

    def ler_relatos(self, unidade_id: str, desde: datetime) -> list[Relato]:
        return [Relato(r["id"], r["unidade_id"], r["texto"], datetime.fromisoformat(r["quando"]), r["autor"])
                for r in self._q("SELECT * FROM relatos WHERE unidade_id = ? AND quando >= ? ORDER BY quando",
                                 (unidade_id, _iso(desde)))]

    # ---------------------------------------------------------------- decisões
    def _estado(self, decisao_id: str) -> tuple[str, str | None] | None:
        """(status atual, nível que vale) de uma decisão."""
        d = self._q("SELECT status, nivel_agente FROM decisoes WHERE id = ?", (decisao_id,))
        if not d:
            return None
        status, nivel = d[0]["status"], d[0]["nivel_agente"]
        for e in self._q("SELECT status, nivel FROM decisoes_eventos WHERE decisao_id = ? ORDER BY id",
                         (decisao_id,)):
            status = e["status"]
            nivel = e["nivel"] or nivel
        return status, nivel

    def _substituir_vigente(self, unidade_id: str, nova_id: str) -> None:
        anterior = self.decisao_vigente(unidade_id)
        if anterior and anterior.id != nova_id:
            self._evento(anterior.id, "substituida", motivo=f"substituída por {nova_id}")

    def _evento(self, decisao_id: str, status: str, nivel: str | None = None,
                gerente: str = "", motivo: str = "") -> None:
        self._x("INSERT INTO decisoes_eventos (decisao_id, status, nivel, gerente, motivo, criado_em) "
                "VALUES (?, ?, ?, ?, ?, ?)", (decisao_id, status, nivel, gerente, motivo, self._agora_iso()))

    def decisao_vigente(self, unidade_id: str) -> DecisaoVigente | None:
        for r in self._q("SELECT id FROM decisoes WHERE unidade_id = ? ORDER BY criada_em DESC, rowid DESC",
                         (unidade_id,)):
            status, nivel = self._estado(r["id"])
            if status == "vigente":
                return DecisaoVigente(r["id"], unidade_id, nivel, "vigente")
        return None

    def salvar_decisao(self, decisao: dict[str, Any]) -> str:
        did = _novo_id("dec")
        with self._trava:
            if decisao["status"] == "vigente":
                self._substituir_vigente(decisao["unidade_id"], did)
            criada = decisao.get("criada_em") or self._agora()
            self._x("INSERT INTO decisoes VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (did, decisao["execucao_id"], decisao["unidade_id"], decisao.get("nivel_agente"),
                     decisao["status"], _dump(decisao), _iso(criada)))
        return did

    def obter_decisao(self, decisao_id: str) -> dict[str, Any] | None:
        r = self._q("SELECT dados FROM decisoes WHERE id = ?", (decisao_id,))
        if not r:
            return None
        dados = json.loads(r[0]["dados"])
        for campo in _CAMPOS_DATA:
            if isinstance(dados.get(campo), str):
                dados[campo] = _data(dados[campo])
        status, nivel = self._estado(decisao_id)
        return {**dados, "id": decisao_id, "status": status, "nivel": nivel or dados.get("nivel_regra")}

    def tem_pendencia_grave(self, unidade_id: str) -> bool:
        for r in self._q("SELECT id, nivel_agente FROM decisoes WHERE unidade_id = ?", (unidade_id,)):
            if r["nivel_agente"] in ("alto", "critico") and self._estado(r["id"])[0] == "pendente_aprovacao":
                return True
        return False

    def decisoes_da_execucao(self, execucao_id: str) -> list[dict[str, Any]]:
        ids = [r["id"] for r in self._q("SELECT id FROM decisoes WHERE execucao_id = ? ORDER BY rowid",
                                        (execucao_id,))]
        return [self.obter_decisao(i) for i in ids]

    def eventos_da_decisao(self, decisao_id: str) -> list[dict[str, Any]]:
        return [dict(r) for r in self._q("SELECT status, nivel, gerente, motivo, criado_em FROM decisoes_eventos "
                                          "WHERE decisao_id = ? ORDER BY id", (decisao_id,))]

    def situacao_das_unidades(self) -> dict[str, dict[str, Any]]:
        """Para o painel: por unidade, a decisão vigente e a mais recente que espera o gerente."""
        situacao: dict[str, dict[str, Any]] = {}
        for r in self._q("SELECT id, unidade_id FROM decisoes ORDER BY criada_em, rowid"):
            status, nivel = self._estado(r["id"])
            s = situacao.setdefault(r["unidade_id"], {"vigente": None, "aguardando": None})
            if status == "vigente":
                s["vigente"] = {"decisao_id": r["id"], "nivel": nivel}
            elif status in ("pendente_aprovacao", "revisao_manual"):
                s["aguardando"] = {"decisao_id": r["id"], "nivel": nivel, "status": status}
        return situacao

    # o que o gerente faz pela tela (rotas /decisoes/{id}/...)
    def aprovar(self, decisao_id: str, nivel: str | None = None, gerente: str = "", motivo: str = "") -> None:
        """Aprova a decisão; com `nivel`, o gerente mudou o nível e é esse que vale."""
        with self._trava:
            d = self._q("SELECT unidade_id FROM decisoes WHERE id = ?", (decisao_id,))
            if not d:
                raise KeyError(decisao_id)
            self._substituir_vigente(d[0]["unidade_id"], decisao_id)
            self._evento(decisao_id, "vigente", nivel, gerente, motivo)

    def descartar(self, decisao_id: str, gerente: str = "", motivo: str = "") -> None:
        if not self._q("SELECT 1 FROM decisoes WHERE id = ?", (decisao_id,)):
            raise KeyError(decisao_id)
        self._evento(decisao_id, "descartada", None, gerente, motivo)

    # ---------------------------------------------------------------- execuções e passos
    def criar_execucao(self, gatilho: Gatilho) -> str:
        eid = _novo_id("exec")
        self._x("INSERT INTO execucoes (id, gatilho, unidade_id, status, criada_em) VALUES (?, ?, ?, ?, ?)",
                (eid, _dump(asdict(gatilho)), gatilho.unidade_id, "rodando", self._agora_iso()))
        return eid

    def execucao_de_relato_repetido(self, unidade_id: str, texto: str, desde: datetime) -> str | None:
        """Idempotência: o mesmo texto para a mesma unidade, desde `desde`, já gerou uma execução?"""
        r = self._q("SELECT e.id FROM relatos r JOIN execucoes e ON json_extract(e.gatilho, '$.relato_id') = r.id "
                    "WHERE r.unidade_id = ? AND lower(trim(r.texto)) = lower(trim(?)) AND r.quando >= ? "
                    "ORDER BY r.quando DESC LIMIT 1", (unidade_id, texto, _iso(desde)))
        return r[0]["id"] if r else None

    def finalizar_execucao(self, execucao_id: str, status: StatusExecucao, resumo: str,
                           metricas: dict[str, Any] | None = None) -> None:
        self._x("UPDATE execucoes SET status = ?, resumo = ?, metricas = ?, finalizada_em = ? WHERE id = ?",
                (status, resumo, _dump(metricas) if metricas is not None else None, self._agora_iso(),
                 execucao_id))

    def execucoes_rodando(self) -> list[dict[str, Any]]:
        """Execuções com status 'rodando', da mais antiga para a mais nova (recuperação no boot)."""
        ids = [r["id"] for r in self._q("SELECT id FROM execucoes WHERE status = 'rodando' ORDER BY criada_em, rowid")]
        return [self.obter_execucao(i) for i in ids]

    def obter_execucao(self, execucao_id: str) -> dict[str, Any] | None:
        r = self._q("SELECT * FROM execucoes WHERE id = ?", (execucao_id,))
        if not r:
            return None
        e = dict(r[0])
        e["gatilho"] = json.loads(e["gatilho"])
        e["metricas"] = json.loads(e["metricas"]) if e["metricas"] else None
        return e

    def salvar_passo(self, execucao_id: str, ordem: int, ferramenta: str, entrada: dict[str, Any],
                     saida: str, duracao_ms: int, origem: str | None, erro: bool) -> None:
        self._x("INSERT INTO passos_agente (execucao_id, ordem, ferramenta, entrada, saida, duracao_ms, "
                "origem, erro, criado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (execucao_id, ordem, ferramenta, _dump(entrada), saida, duracao_ms, origem, int(erro),
                 self._agora_iso()))

    def listar_passos(self, execucao_id: str, depois_de: int = 0) -> list[dict[str, Any]]:
        """Passos em ordem de gravação; `depois_de` é o id do último já lido (para o SSE)."""
        return [{**dict(r), "entrada": json.loads(r["entrada"]), "erro": bool(r["erro"])}
                for r in self._q("SELECT * FROM passos_agente WHERE execucao_id = ? AND id > ? ORDER BY id",
                                 (execucao_id, depois_de))]

    def localizar(self, texto: str, perto: tuple[float, float]) -> dict[str, Any] | None:
        """Lugar citado num relato. None (sem serviço, erro ou não achou) faz o agente perguntar ao gerente."""
        if self._geocodificador is None:
            return None
        try:
            return self._geocodificador(texto, perto)
        except Exception as e:
            log.warning("localizar falhou (%s)", type(e).__name__)
            return None

    # ---------------------------------------------------------------- fase B
    def ler_agenda(self, unidade_id: str) -> list[Atendimento]:
        return [Atendimento(r["id"], r["unidade_id"], r["paciente"], r["tipo"], r["servico"], r["hora"],
                            r["prioridade"], r["microarea"], r["lat"], r["lon"], r["status"])
                for r in self._q("SELECT * FROM agenda WHERE unidade_id = ? ORDER BY hora", (unidade_id,))]

    def remarcar(self, atendimento_id: str, execucao_id: str, motivo: str) -> None:
        with self._trava:
            self._x("UPDATE agenda SET status = 'remarcado' WHERE id = ?", (atendimento_id,))
            self._x("INSERT INTO remarcacoes (atendimento_id, execucao_id, motivo, criada_em) VALUES (?, ?, ?, ?)",
                    (atendimento_id, execucao_id, motivo, self._agora_iso()))

    def rota(self, origem: tuple[float, float], destino: tuple[float, float]) -> dict[str, Any] | None:
        """Rota de transporte público. None (sem serviço, erro ou sem linha) faz o agente usar a linha reta."""
        if self._rotas is None:
            return None
        try:
            return self._rotas(origem, destino, self._agora())
        except Exception as e:
            log.warning("rota falhou (%s)", type(e).__name__)
            return None

    def salvar_aviso(self, aviso: dict[str, Any]) -> str:
        aid = _novo_id("av")
        self._x("INSERT INTO avisos (id, execucao_id, decisao_id, unidade_id, publico, texto, dados, criado_em) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (aid, aviso["execucao_id"], aviso.get("decisao_id"), aviso.get("unidade_id"), aviso.get("publico"),
                 aviso.get("texto", ""), _dump(aviso), self._agora_iso()))
        return aid

    def avisos_da_decisao(self, decisao_id: str) -> list[dict[str, Any]]:
        return [{**json.loads(r["dados"]), "id": r["id"], "envio": r["envio"], "criado_em": r["criado_em"]}
                for r in self._q("SELECT * FROM avisos WHERE decisao_id = ? ORDER BY rowid", (decisao_id,))]

    def avisos_do_atendimento(self, atendimento_id: str) -> list[dict[str, Any]]:
        """Avisos ao paciente deste atendimento (o agente grava o atendimento_id nos avisos ao paciente)."""
        return [{**json.loads(r["dados"]), "id": r["id"], "criado_em": r["criado_em"]}
                for r in self._q("SELECT * FROM avisos WHERE json_extract(dados, '$.atendimento_id') = ? ORDER BY rowid",
                                 (atendimento_id,))]

    def listar_todos_avisos(self, limite: int = 200) -> list[dict[str, Any]]:
        return [{**json.loads(r["dados"]), "id": r["id"], "envio": r["envio"], "criado_em": r["criado_em"]}
                for r in self._q("SELECT * FROM avisos ORDER BY rowid DESC LIMIT ?", (limite,))]

    def marcar_envio(self, aviso_id: str, estado: str) -> None:
        """Estado de envio do aviso: caixa_de_saida, nao_enviado ou enviado:<destinatário>."""
        self._x("UPDATE avisos SET envio = ? WHERE id = ?", (estado, aviso_id))

    def listar_avisos(self, execucao_id: str) -> list[dict[str, Any]]:
        return [{**json.loads(r["dados"]), "id": r["id"], "envio": r["envio"]}
                for r in self._q("SELECT * FROM avisos WHERE execucao_id = ? ORDER BY rowid", (execucao_id,))]

    def agendar_reavaliacao(self, unidade_id: str, quando: datetime, execucao_id: str) -> None:
        self._x("INSERT INTO reavaliacoes (unidade_id, quando, execucao_id, criada_em) VALUES (?, ?, ?, ?)",
                (unidade_id, _iso(quando), execucao_id, self._agora_iso()))

    def marcar_reavaliacoes(self, ids: list[int], status: str) -> None:
        with self._trava:
            for i in ids:
                self._x("UPDATE reavaliacoes SET status = ? WHERE id = ?", (status, i))

    def salvar_backtest(self, resultado: dict[str, Any]) -> None:
        self._x("INSERT INTO backtests (executado_em, resultado) VALUES (?, ?)",
                (resultado.get("executado_em") or self._agora_iso(), _dump(resultado)))

    def ultimo_backtest(self) -> dict[str, Any] | None:
        r = self._q("SELECT resultado FROM backtests ORDER BY id DESC LIMIT 1")
        return json.loads(r[0]["resultado"]) if r else None

    def todas_decisoes(self) -> list[dict[str, Any]]:
        """Para a exportação: cada decisão com o estado atual e o último ato do gerente."""
        saida = []
        for r in self._q("SELECT id FROM decisoes ORDER BY criada_em, rowid"):
            d = self.obter_decisao(r["id"])
            eventos = [e for e in self.eventos_da_decisao(r["id"]) if e["gerente"]]
            d["gerente"] = eventos[-1]["gerente"] if eventos else ""
            d["motivo_gerente"] = eventos[-1]["motivo"] if eventos else ""
            d["decidido_em"] = eventos[-1]["criado_em"] if eventos else ""
            saida.append(d)
        return saida

    def reavaliacoes_vencidas(self) -> list[dict[str, Any]]:
        """Para o agendador: reavaliações cuja hora já chegou."""
        return [dict(r) for r in self._q("SELECT * FROM reavaliacoes WHERE status = 'agendada' AND quando <= ? "
                                          "ORDER BY quando", (self._agora_iso(),))]

    # ---------------------------------------------------------------- remarcação pelo paciente
    def horarios_livres(self, unidade_id: str, servico: str, desde: datetime, quantos: int) -> list[Horario]:
        """Próximos horários livres. A agenda é fictícia e nasce na primeira consulta de cada unidade."""
        with self._trava:
            if not self._q("SELECT 1 FROM horarios WHERE unidade_id = ? AND inicio > ? LIMIT 1",
                           (unidade_id, _iso(desde))):
                self._muitos("INSERT OR IGNORE INTO horarios (id, unidade_id, servico, inicio) VALUES (?, ?, ?, ?)",
                             [(h.id, h.unidade_id, h.servico, _iso(h.inicio))
                              for h in gerar_horarios(unidade_id, self._agora())])
            linhas = self._q("SELECT * FROM horarios WHERE unidade_id = ? AND atendimento_id IS NULL AND inicio > ? "
                             "AND servico IN ('', ?) ORDER BY inicio LIMIT ?",
                             (unidade_id, _iso(desde), servico, quantos))
        return [self._horario(r) for r in linhas]

    @staticmethod
    def _horario(r: sqlite3.Row) -> Horario:
        return Horario(r["id"], r["unidade_id"], datetime.fromisoformat(r["inicio"]), r["servico"])

    @staticmethod
    def url_da_oferta(token: str) -> str:
        """Link público da oferta. BASE_URL ou o domínio do Railway; sem nenhum, caminho relativo."""
        base = os.environ.get("BASE_URL") or os.environ.get("RAILWAY_PUBLIC_DOMAIN") or ""
        if base and not base.startswith("http"):
            base = "https://" + base
        return f"{base.rstrip('/')}/r/{token}"

    def obter_atendimento(self, atendimento_id: str) -> Atendimento | None:
        r = self._q("SELECT * FROM agenda WHERE id = ?", (atendimento_id,))
        if not r:
            return None
        r = r[0]
        return Atendimento(r["id"], r["unidade_id"], r["paciente"], r["tipo"], r["servico"], r["hora"],
                           r["prioridade"], r["microarea"], r["lat"], r["lon"], r["status"])

    def criar_oferta(self, atendimento_id: str, execucao_id: str, horario_ids: list[str],
                     expira_em: datetime, decisao_id: str | None = None) -> dict[str, Any]:
        a = self.obter_atendimento(atendimento_id)
        if a is None:
            raise KeyError(atendimento_id)
        oid, token = _novo_id("of"), secrets.token_urlsafe(12)  # 96 bits, uso único, com validade
        self._x("INSERT INTO ofertas (id, token, atendimento_id, unidade_id, execucao_id, decisao_id, horario_ids, "
                "criada_em, expira_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (oid, token, atendimento_id, a.unidade_id, execucao_id, decisao_id, _dump(list(horario_ids)),
                 self._agora_iso(), _iso(expira_em)))
        return {"oferta_id": oid, "token": token, "url": self.url_da_oferta(token)}

    def _oferta(self, r: sqlite3.Row, com_token: bool = False) -> dict[str, Any]:
        ids = json.loads(r["horario_ids"])
        horarios = {h["id"]: self._horario(h) for h in
                    self._q(f"SELECT * FROM horarios WHERE id IN ({','.join('?' * len(ids))})", ids)} if ids else {}
        expira = datetime.fromisoformat(r["expira_em"])
        status = r["status"]
        if status == "aberta" and expira <= self._agora():
            status = "expirada"
        o = {"id": r["id"], "atendimento_id": r["atendimento_id"], "unidade_id": r["unidade_id"],
             "execucao_id": r["execucao_id"], "decisao_id": r["decisao_id"],
             "horarios": [horarios[i] for i in ids if i in horarios], "status": status, "escolha": r["escolha"],
             "resultado": json.loads(r["resultado"]) if r["resultado"] else None, "expira_em": expira,
             "criada_em": r["criada_em"], "respondida_em": r["respondida_em"], "concluida_em": r["concluida_em"],
             "origem": "sintetico"}
        if com_token:
            o["token"] = r["token"]
        return o

    def obter_oferta(self, oferta_id: str) -> dict[str, Any] | None:
        r = self._q("SELECT * FROM ofertas WHERE id = ?", (oferta_id,))
        return self._oferta(r[0]) if r else None

    def ofertas_do_atendimento(self, atendimento_id: str) -> list[dict[str, Any]]:
        return [self._oferta(r) for r in self._q("SELECT * FROM ofertas WHERE atendimento_id = ? ORDER BY rowid",
                                                 (atendimento_id,))]

    def ofertas_da_decisao(self, decisao_id: str) -> list[dict[str, Any]]:
        return [self._oferta(r, com_token=True)
                for r in self._q("SELECT * FROM ofertas WHERE decisao_id = ? ORDER BY rowid", (decisao_id,))]

    def oferta_por_token(self, token: str) -> dict[str, Any] | None:
        r = self._q("SELECT * FROM ofertas WHERE token = ?", (token,))
        return self._oferta(r[0]) if r else None

    def responder_oferta(self, token: str, escolha: str) -> str | None:
        """Grava a escolha do paciente. Uso único: só vale com a oferta aberta e dentro da validade."""
        with self._trava:
            agora = self._agora_iso()
            cur = self._con.execute(
                "UPDATE ofertas SET status = 'respondida', escolha = ?, respondida_em = ? "
                "WHERE token = ? AND status = 'aberta' AND expira_em > ?", (escolha, agora, token, agora))
            if cur.rowcount != 1:
                return None
            return self._q("SELECT id FROM ofertas WHERE token = ?", (token,))[0]["id"]

    def reservar_horario(self, horario_id: str, atendimento_id: str, execucao_id: str) -> bool:
        with self._trava:
            cur = self._con.execute(
                "UPDATE horarios SET atendimento_id = ?, reservado_em = ? WHERE id = ? AND atendimento_id IS NULL",
                (atendimento_id, self._agora_iso(), horario_id))
            if cur.rowcount != 1:
                return False
            self.remarcar(atendimento_id, execucao_id, f"paciente escolheu o horário {horario_id}")
            return True

    def concluir_oferta(self, oferta_id: str, resultado: dict[str, Any]) -> None:
        self._x("UPDATE ofertas SET status = 'concluida', resultado = ?, concluida_em = ? WHERE id = ?",
                (_dump(resultado), self._agora_iso(), oferta_id))

    # ---------------------------------------------------------------- pausa e retomada
    def criar_pendencia(self, execucao_id: str, unidade_id: str, motivo: str, pergunta: str,
                        tool_use_id: str) -> str:
        pid = _novo_id("pend")
        self._x("INSERT INTO pendencias (id, execucao_id, unidade_id, motivo, pergunta, tool_use_id, criada_em) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (pid, execucao_id, unidade_id, motivo, pergunta, tool_use_id, self._agora_iso()))
        return pid

    def obter_pendencia(self, pendencia_id: str) -> dict[str, Any] | None:
        r = self._q("SELECT * FROM pendencias WHERE id = ?", (pendencia_id,))
        return dict(r[0]) if r else None

    def listar_pendencias(self, abertas: bool = True) -> list[dict[str, Any]]:
        filtro = "WHERE resposta IS NULL" if abertas else ""
        return [dict(r) for r in self._q(f"SELECT * FROM pendencias {filtro} ORDER BY criada_em")]

    def responder_pendencia(self, pendencia_id: str, resposta: str, gerente: str) -> None:
        self._x("UPDATE pendencias SET resposta = ?, gerente = ?, respondida_em = ? WHERE id = ? "
                "AND resposta IS NULL", (resposta, gerente, self._agora_iso(), pendencia_id))

    def salvar_conversa(self, execucao_id: str, conversa: dict[str, Any]) -> None:
        self._x("INSERT INTO conversas VALUES (?, ?, ?) ON CONFLICT(execucao_id) DO UPDATE SET "
                "conversa = excluded.conversa, atualizada_em = excluded.atualizada_em",
                (execucao_id, _dump(conversa), self._agora_iso()))

    def carregar_conversa(self, execucao_id: str) -> dict[str, Any] | None:
        r = self._q("SELECT conversa FROM conversas WHERE execucao_id = ?", (execucao_id,))
        return json.loads(r[0]["conversa"]) if r else None

    # ---------------------------------------------------------------- fase B sem repetição
    def decisao_substituida_por(self, decisao_id: str) -> str | None:
        """A decisão que valia antes desta e foi substituída por ela (ver `_substituir_vigente`)."""
        r = self._q("SELECT decisao_id FROM decisoes_eventos WHERE status = 'substituida' AND motivo = ? "
                    "ORDER BY id DESC LIMIT 1", (f"substituída por {decisao_id}",))
        return r[0]["decisao_id"] if r else None

    def fase_b_concluida_da_decisao(self, decisao_id: str) -> str | None:
        """Id da execução da fase B que chegou a `concluida` para a decisão; se a fase B dela foi
        dispensada (nível mantido), a execução concluída que a dispensa herdou."""
        r = self._q("SELECT id FROM execucoes WHERE status = 'concluida' AND json_extract(gatilho, '$.tipo') = "
                    "'fase_b' AND json_extract(gatilho, '$.decisao_id') = ? ORDER BY rowid DESC LIMIT 1",
                    (decisao_id,))
        if r:
            return r[0]["id"]
        r = self._q("SELECT json_extract(entrada, '$.execucao_fase_b') AS eid FROM passos_agente "
                    "WHERE ferramenta = 'fase_b_dispensada' AND json_extract(entrada, '$.decisao_id') = ? "
                    "ORDER BY id DESC LIMIT 1", (decisao_id,))
        return r[0]["eid"] if r else None

    # ---------------------------------------------------------------- ligação agendada (simulação do Twilio)
    _ALFABETO_CODIGO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sem 0/O e 1/I: fácil de digitar no celular

    @staticmethod
    def _ligacao_agendada(r: sqlite3.Row) -> dict[str, Any]:
        return {"id": r["id"], "codigo": r["codigo"], "atendimento_id": r["atendimento_id"],
                "unidade_id": r["unidade_id"], "hora": datetime.fromisoformat(r["hora"]), "status": r["status"],
                "ligacao_id": r["ligacao_id"], "criada_em": r["criada_em"]}

    def criar_ligacao_agendada(self, atendimento_id: str, unidade_id: str, hora: datetime,
                               ativa_desde: datetime) -> dict[str, Any] | None:
        """Agenda a ligação. None se o atendimento já tem uma 'agendada' com hora depois de `ativa_desde`
        (ainda vai tocar ou está tocando). Checagem e inserção sob a mesma trava."""
        with self._trava:
            if self._q("SELECT 1 FROM ligacoes_agendadas WHERE atendimento_id = ? AND status = 'agendada' "
                       "AND hora > ?", (atendimento_id, _iso(ativa_desde))):
                return None
            lid = _novo_id("lag")
            for _ in range(5):  # 32^8 códigos: colisão é improvável, mas não custa tentar de novo
                codigo = "".join(secrets.choice(self._ALFABETO_CODIGO) for _ in range(8))
                try:
                    self._x("INSERT INTO ligacoes_agendadas (id, codigo, atendimento_id, unidade_id, hora, criada_em) "
                            "VALUES (?, ?, ?, ?, ?, ?)",
                            (lid, codigo, atendimento_id, unidade_id, _iso(hora), self._agora_iso()))
                    break
                except sqlite3.IntegrityError:
                    continue
            else:
                raise RuntimeError("não foi possível gerar um código livre")
            return self._ligacao_agendada(self._q("SELECT * FROM ligacoes_agendadas WHERE id = ?", (lid,))[0])

    def ligacao_agendada(self, codigo: str) -> dict[str, Any] | None:
        r = self._q("SELECT * FROM ligacoes_agendadas WHERE codigo = ?", (codigo,))
        return self._ligacao_agendada(r[0]) if r else None

    def proxima_ligacao_agendada(self, desde: datetime) -> dict[str, Any] | None:
        """A ligação 'agendada' de hora mais cedo depois de `desde` (ainda vai tocar ou está tocando)."""
        r = self._q("SELECT * FROM ligacoes_agendadas WHERE status = 'agendada' AND hora > ? ORDER BY hora, rowid LIMIT 1",
                    (_iso(desde),))
        return self._ligacao_agendada(r[0]) if r else None

    def ligacoes_agendadas_do_atendimento(self, atendimento_id: str) -> list[dict[str, Any]]:
        return [self._ligacao_agendada(r) for r in
                self._q("SELECT * FROM ligacoes_agendadas WHERE atendimento_id = ? ORDER BY rowid", (atendimento_id,))]

    def mudar_ligacao_agendada(self, codigo: str, de: str, para: str, ligacao_id: str | None = None) -> bool:
        """Troca o status só se ele ainda for `de` (dois toques em Atender não abrem duas ligações)."""
        with self._trava:
            cur = self._con.execute(
                "UPDATE ligacoes_agendadas SET status = ?, ligacao_id = COALESCE(?, ligacao_id), atualizada_em = ? "
                "WHERE codigo = ? AND status = ?", (para, ligacao_id, self._agora_iso(), codigo, de))
            return cur.rowcount == 1

    def ligar_execucao_agendada(self, codigo: str, ligacao_id: str) -> None:
        self._x("UPDATE ligacoes_agendadas SET ligacao_id = ? WHERE codigo = ?", (ligacao_id, codigo))
