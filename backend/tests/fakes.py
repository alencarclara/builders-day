"""Plataforma em memória para testar o agente sem banco nem rede. Dados SINTÉTICOS."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.contratos import Atendimento, DecisaoVigente, Gatilho, Relato, Tiroteio, Unidade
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
        self.agenda: list[Atendimento] = []
        self.avisos: list[dict[str, Any]] = []
        self.reavaliacoes: list[dict[str, Any]] = []
        self.rotas_disponiveis = True
        self.lugares: dict[str, dict[str, Any]] = {}
        self.origem = "sintetico"

    # ---- fase A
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

    def finalizar_execucao(self, execucao_id, status, resumo, metricas=None):
        self.execucoes[execucao_id].update(status=status, resumo=resumo, metricas=metricas)

    def localizar(self, texto, perto):
        achado = self.lugares.get(texto.strip().lower())
        return dict(achado) if achado else None

    def criar_pendencia(self, execucao_id, unidade_id, motivo, pergunta, tool_use_id):
        pid = f"pend-{len(self.pendencias) + 1}"
        self.pendencias[pid] = dict(id=pid, execucao_id=execucao_id, unidade_id=unidade_id,
                                    motivo=motivo, pergunta=pergunta, tool_use_id=tool_use_id)
        return pid

    def obter_pendencia(self, pendencia_id): return self.pendencias.get(pendencia_id)
    def salvar_conversa(self, execucao_id, conversa): self.conversas[execucao_id] = conversa
    def carregar_conversa(self, execucao_id): return self.conversas.get(execucao_id)

    # ---- fase B
    def obter_decisao(self, decisao_id):
        for d in self.decisoes:
            if d["id"] == decisao_id:
                return {**d, "nivel": d.get("nivel_final") or d["nivel_agente"]}
        return None

    def tem_pendencia_grave(self, unidade_id):
        return any(d["unidade_id"] == unidade_id and d["status"] == "pendente_aprovacao"
                   and d["nivel_agente"] in ("alto", "critico") for d in self.decisoes)

    def ler_agenda(self, unidade_id): return [a for a in self.agenda if a.unidade_id == unidade_id]

    def remarcar(self, atendimento_id, execucao_id, motivo):
        for a in self.agenda:
            if a.id == atendimento_id:
                a.status = "remarcado"

    def rota(self, origem, destino):
        if not self.rotas_disponiveis:
            return None
        d = distancia_m(origem[0], origem[1], destino[0], destino[1])
        return {"duracao_min": round(8 + d / 250), "resumo": "linha 000, ponto da Rua Exemplo (fictício)",
                "origem": "sintetico"}

    def salvar_aviso(self, aviso):
        aid = f"av-{len(self.avisos) + 1}"
        self.avisos.append({"id": aid, **aviso})
        return aid

    def listar_avisos(self, execucao_id): return [a for a in self.avisos if a["execucao_id"] == execucao_id]

    def agendar_reavaliacao(self, unidade_id, quando, execucao_id):
        self.reavaliacoes.append(dict(unidade_id=unidade_id, quando=quando, execucao_id=execucao_id))

    # ---- o que o gerente faria pela tela
    def aprovar(self, decisao_id, nivel=None):
        for d in self.decisoes:
            if d["id"] == decisao_id:
                d["status"] = "vigente"
                d["nivel_final"] = nivel or d["nivel_agente"]
                self.vigentes[d["unidade_id"]] = DecisaoVigente(decisao_id, d["unidade_id"], d["nivel_final"], "vigente")


def cenario() -> PlataformaMemoria:
    """CF A com tiroteios próximos, CF B a 800 m (também afetada), CF C a 4 km e calma."""
    p = PlataformaMemoria()
    lat, lon = -22.85, -43.25
    p.unidades = {
        "cf-a": Unidade("cf-a", "Clínica da Família A (fictícia)", lat, lon, ["pre-natal", "vacina", "curativo"]),
        "cf-b": Unidade("cf-b", "Clínica da Família B (fictícia)", norte(lat, 800), lon, ["pre-natal", "vacina"]),
        "cf-c": Unidade("cf-c", "Clínica da Família C (fictícia)", norte(lat, 4000), lon,
                        ["pre-natal", "vacina", "curativo"]),
    }
    p.tiroteios = [
        Tiroteio("t1", AGORA - timedelta(minutes=90), norte(lat, 400), lon, acao_policial=False),
        Tiroteio("t2", AGORA - timedelta(minutes=25), norte(lat, 450), lon, acao_policial=True),
    ]
    p.relatos = [Relato("r1", "cf-a", "barulho de tiro perto da escola, microárea 4",
                        AGORA - timedelta(minutes=18), "ACS microárea 4")]
    p.agenda = [
        Atendimento("a1", "cf-a", "Paciente 1", "consulta", "pre-natal", "08:00", "alta"),
        Atendimento("a2", "cf-a", "Paciente 2", "consulta", "curativo", "08:30", "alta"),
        Atendimento("a3", "cf-a", "Paciente 3", "consulta", "vacina", "09:00", "normal"),
        Atendimento("a4", "cf-a", "Paciente 4", "visita", "curativo", "09:30", "alta", microarea="4"),
        Atendimento("a5", "cf-a", "Paciente 5", "visita", "pre-natal", "10:00", "normal", microarea="2"),
    ]
    return p


def decisao_vigente(p: PlataformaMemoria, unidade_id: str, nivel: str, minutos: int = 60) -> str:
    """Cria uma decisão já valendo, como se a fase A e a aprovação tivessem acontecido."""
    did = p.salvar_decisao({
        "execucao_id": "exec-0", "unidade_id": unidade_id, "nivel_agente": nivel, "nivel_regra": nivel,
        "regra_id": "G2", "regra_versao": "v0", "diverge_da_regra": False, "divergencia_da_regra": "",
        "acoes": ["adiar a abertura"], "justificativa": "tiroteios a menos de 500 m",
        "ids_tiroteios": ["t1", "t2"], "ids_relatos": [], "status": "pendente_aprovacao",
        "reabertura": False, "abaixo_da_regra": False, "motivo_pendencia": "", "nivel_anterior": None,
        "reavaliar_em": AGORA + timedelta(minutes=minutos), "origem_dados": "sintetico", "criada_em": AGORA,
    })
    p.aprovar(did, nivel)
    return did
