"""Plataforma em memória para testar o agente sem banco nem rede. Dados SINTÉTICOS."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.contratos import DecisaoVigente, Gatilho, Relato, Tiroteio, Unidade
from app.regra.guarda import distancia_m

# 24/01/2025 06:40 em Brasília
AGORA = datetime(2025, 1, 24, 9, 40, tzinfo=timezone.utc)


def norte(lat: float, metros: float) -> float:
    return lat + metros / 111_320.0


class PlataformaMemoria:
    def __init__(self, agora: datetime = AGORA):
        self._agora = agora
        self.unidades: dict[str, Unidade] = {}
        self.tiroteios: list[Tiroteio] = []
        self.relatos: list[Relato] = []
        self.vigentes: dict[str, DecisaoVigente] = {}
        self.execucoes: dict[str, dict[str, Any]] = {}
        self.passos: list[dict[str, Any]] = []
        self.decisoes: list[dict[str, Any]] = []
        self.pendencias: dict[str, dict[str, Any]] = {}
        self.conversas: dict[str, dict[str, Any]] = {}
        self.origem = "sintetico"

    def agora(self): return self._agora
    def obter_unidade(self, unidade_id): return self.unidades.get(unidade_id)

    def buscar_unidades(self, lat, lon, raio_m):
        return [u for u in self.unidades.values() if distancia_m(lat, lon, u.lat, u.lon) <= raio_m]

    def buscar_tiroteios(self, lat, lon, raio_m, desde, ate):
        return ([t for t in self.tiroteios
                 if t.lat is None or (desde <= t.quando <= ate and distancia_m(lat, lon, t.lat, t.lon) <= raio_m)],
                self.origem)

    def ler_relatos(self, unidade_id, desde):
        return [r for r in self.relatos if r.unidade_id == unidade_id and r.quando >= desde]

    def decisao_vigente(self, unidade_id): return self.vigentes.get(unidade_id)

    def criar_execucao(self, gatilho: Gatilho):
        eid = f"exec-{len(self.execucoes) + 1}"
        self.execucoes[eid] = {"gatilho": gatilho, "status": "rodando", "resumo": ""}
        return eid

    def salvar_passo(self, execucao_id, ordem, ferramenta, entrada, saida, duracao_ms, origem, erro):
        self.passos.append(dict(execucao_id=execucao_id, ordem=ordem, ferramenta=ferramenta,
                                entrada=entrada, saida=saida, duracao_ms=duracao_ms, origem=origem, erro=erro))

    def salvar_decisao(self, decisao):
        did = f"dec-{len(self.decisoes) + 1}"
        self.decisoes.append({"id": did, **decisao})
        if decisao["status"] == "vigente":
            self.vigentes[decisao["unidade_id"]] = DecisaoVigente(did, decisao["unidade_id"],
                                                                 decisao["nivel_agente"], "vigente")
        return did

    def finalizar_execucao(self, execucao_id, status, resumo):
        self.execucoes[execucao_id].update(status=status, resumo=resumo)

    def criar_pendencia(self, execucao_id, unidade_id, motivo, pergunta, tool_use_id):
        pid = f"pend-{len(self.pendencias) + 1}"
        self.pendencias[pid] = dict(id=pid, execucao_id=execucao_id, unidade_id=unidade_id,
                                    motivo=motivo, pergunta=pergunta, tool_use_id=tool_use_id)
        return pid

    def obter_pendencia(self, pendencia_id): return self.pendencias.get(pendencia_id)
    def salvar_conversa(self, execucao_id, conversa): self.conversas[execucao_id] = conversa
    def carregar_conversa(self, execucao_id): return self.conversas.get(execucao_id)


def cenario() -> PlataformaMemoria:
    """CF A com tiroteios próximos, CF B a 800 m, CF C longe e calma."""
    p = PlataformaMemoria()
    lat, lon = -22.85, -43.25
    p.unidades = {
        "cf-a": Unidade("cf-a", "Clínica da Família A (fictícia)", lat, lon, ["pre-natal", "vacina", "curativo"]),
        "cf-b": Unidade("cf-b", "Clínica da Família B (fictícia)", norte(lat, 800), lon, ["pre-natal", "vacina"]),
        "cf-c": Unidade("cf-c", "Clínica da Família C (fictícia)", norte(lat, 4000), lon, ["vacina", "curativo"]),
    }
    p.tiroteios = [
        Tiroteio("t1", AGORA - timedelta(minutes=90), norte(lat, 400), lon, acao_policial=False),
        Tiroteio("t2", AGORA - timedelta(minutes=25), norte(lat, 450), lon, acao_policial=True),
    ]
    p.relatos = [Relato("r1", "cf-a", "barulho de tiro perto da escola, microárea 4",
                        AGORA - timedelta(minutes=18), "ACS microárea 4")]
    return p
