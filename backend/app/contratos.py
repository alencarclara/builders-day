"""Costura entre as duas frentes do backend (PLANO, seção 3.3).

PROPOSTA INICIAL, escrita pela frente do agente. A frente da plataforma revisa e,
depois de combinado, mudanças aqui são avisadas antes.

- A PLATAFORMA implementa o protocolo `Plataforma` (banco, clientes externos, relógio).
- O AGENTE oferece `app.agente.loop.executar` e `app.agente.loop.retomar`,
  e `app.regra.guarda.avaliar`.

Todo datetime é "aware" e em UTC. A conversão para America/Sao_Paulo acontece na saída.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol

Nivel = Literal["baixo", "medio", "alto", "critico"]
ORDEM_NIVEL: dict[str, int] = {"baixo": 0, "medio": 1, "alto": 2, "critico": 3}

# REGRAS, seção 1: todo dado devolvido carrega a origem.
Origem = Literal["ao_vivo", "cache", "historico", "sintetico", "simulado"]

StatusDecisao = Literal[
    "vigente",             # executada: vale agora
    "pendente_aprovacao",  # alto/crítico ou reabertura: espera o gerente
    "revisao_manual",      # o agente falhou; vale o nível da regra até alguém olhar
    "substituida",
    "descartada",
]
StatusExecucao = Literal["rodando", "aguardando_humano", "concluida", "revisao_manual"]


@dataclass
class Unidade:
    id: str
    nome: str
    lat: float
    lon: float
    servicos: list[str] = field(default_factory=list)
    hora_abertura: str = "07:00"  # horário local (America/Sao_Paulo)


@dataclass
class Tiroteio:
    id: str
    quando: datetime
    lat: float
    lon: float
    acao_policial: bool = False
    vitimas: int = 0


@dataclass
class Relato:
    id: str
    unidade_id: str
    texto: str
    quando: datetime
    autor: str = ""


@dataclass
class Atendimento:
    """Item da agenda do dia. Dados FICTÍCIOS: o paciente é só um rótulo ("Paciente 12")."""
    id: str
    unidade_id: str
    paciente: str
    tipo: Literal["visita", "consulta"]  # visita domiciliar ou atendimento na unidade
    servico: str                         # pre-natal, vacina, curativo...
    hora: str                            # horário local, "08:30"
    prioridade: Literal["alta", "normal"] = "normal"
    microarea: str = ""
    lat: float | None = None             # de onde o paciente sai; sem isso, usa a unidade
    lon: float | None = None
    status: Literal["agendado", "remarcado", "encaminhado"] = "agendado"


@dataclass
class Horario:
    """Horário livre na agenda de uma unidade. Dados FICTÍCIOS (origem: sintetico)."""
    id: str
    unidade_id: str
    inicio: datetime
    servico: str = ""  # vazio = serve para qualquer serviço da unidade


# O que o paciente pode responder a uma oferta de remarcação. Lista fechada: a escolha chega ao
# agente como um destes valores, nunca como texto livre.
ESCOLHA_OUTRA_CLINICA = "outra_clinica"
ESCOLHA_NAO_CONSIGO = "nao_consigo"
PREFIXO_HORARIO = "horario:"  # "horario:<id do horário oferecido>"


@dataclass
class Gatilho:
    tipo: Literal["relato", "tiroteio", "reavaliacao", "manual", "fase_b", "resposta_paciente", "ligacao"]
    unidade_id: str
    relato_id: str | None = None
    tiroteio_id: str | None = None
    decisao_id: str | None = None  # fase B: a decisão que passou a valer
    oferta_id: str | None = None   # resposta_paciente: a oferta de remarcação respondida
    observacao: str = ""


@dataclass
class DecisaoVigente:
    id: str
    unidade_id: str
    nivel: Nivel
    status: StatusDecisao


class Plataforma(Protocol):
    """O que a plataforma oferece ao agente.

    Quando chamar o agente:
      - relato novo, pedido do gerente ou tiroteio novo perto de uma unidade (servicos.rodar_tiroteios_novos)
        -> loop.executar(Gatilho(...))
      - chegou a hora marcada por uma decisão (reavaliar_em) ou por agendar_reavaliacao
        -> loop.executar(Gatilho("reavaliacao", unidade_id))
      - uma decisão passou a valer (médio na hora; alto, crítico, reabertura ou nível abaixo da
        regra depois de o gerente aprovar ou mudar) -> loop.executar_fase_b(decisao_id)
      - o paciente respondeu a uma oferta de remarcação pelo link -> loop.executar_resposta(oferta_id)
      - o gerente respondeu a uma pendência -> loop.retomar(pendencia_id, resposta)
      - a pendência passou do prazo sem resposta (servicos.expirar_pendencias_vencidas, PRAZO_PENDENCIA_MIN)
        -> loop.expirar_pendencia(pendencia_id): revisão manual com o nível da regra
    """

    # relógio único (real no ao vivo, simulado na Validação)
    def agora(self) -> datetime: ...

    # leitura
    def obter_unidade(self, unidade_id: str) -> Unidade | None: ...
    def buscar_unidades(self, lat: float, lon: float, raio_m: float) -> list[Unidade]: ...
    def buscar_tiroteios(
        self, lat: float, lon: float, raio_m: float, desde: datetime, ate: datetime
    ) -> tuple[list[Tiroteio], Origem]: ...
    def ler_relatos(self, unidade_id: str, desde: datetime) -> list[Relato]: ...
    def decisao_vigente(self, unidade_id: str) -> DecisaoVigente | None: ...

    # registro (só acréscimo)
    def criar_execucao(self, gatilho: Gatilho) -> str: ...
    def salvar_passo(
        self, execucao_id: str, ordem: int, ferramenta: str, entrada: dict[str, Any],
        saida: str, duracao_ms: int, origem: str | None, erro: bool,
    ) -> None: ...
    def salvar_decisao(self, decisao: dict[str, Any]) -> str: ...
    # metricas: chamadas_modelo, tokens_entrada, tokens_saida, custo_usd (se o provedor informar), duracao_s
    def finalizar_execucao(self, execucao_id: str, status: StatusExecucao, resumo: str,
                           metricas: dict[str, Any] | None = None) -> None: ...
    # Geocodificação do texto de um relato (Google Maps), perto de um ponto. None = não achou ou
    # serviço indisponível. Devolve ao menos: lat, lon, descricao; 'ambiguo': True se houver dúvida.
    def localizar(self, texto: str, perto: tuple[float, float]) -> dict[str, Any] | None: ...

    # ---- fase B: cuidar de quem dependia da unidade ----
    # obter_decisao devolve ao menos: id, unidade_id, status, nivel (o que está valendo: o do
    # gerente, se ele mudou), acoes, justificativa, reavaliar_em.
    def obter_decisao(self, decisao_id: str) -> dict[str, Any] | None: ...
    def tem_pendencia_grave(self, unidade_id: str) -> bool: ...  # alto/crítico esperando aprovação
    def ler_agenda(self, unidade_id: str) -> list[Atendimento]: ...
    def remarcar(self, atendimento_id: str, execucao_id: str, motivo: str) -> None: ...
    # rota de transporte público (Google Maps). None = sem chave ou erro; o agente usa linha reta.
    # Devolve ao menos: duracao_min, resumo (texto curto com linha e ponto), origem.
    def rota(self, origem: tuple[float, float], destino: tuple[float, float]) -> dict[str, Any] | None: ...
    # aviso: execucao_id, decisao_id, unidade_id, publico, atendimento_id, unidade_destino_id, texto.
    # O envio real (e-mail, SMS) é da plataforma, com as travas de custo e destinatário. Duas regras
    # para o envio: (1) só saem avisos de execução `concluida`, porque até a conferência passar o
    # agente ainda pode corrigi-los; (2) por público e por atendimento, vale o aviso mais recente.
    def salvar_aviso(self, aviso: dict[str, Any]) -> str: ...
    def listar_avisos(self, execucao_id: str) -> list[dict[str, Any]]: ...
    def agendar_reavaliacao(self, unidade_id: str, quando: datetime, execucao_id: str) -> None: ...

    # ---- remarcação pelo paciente (docs/REMARCACAO.md) ----
    # Próximos horários livres da unidade a partir de `desde`, do mais próximo ao mais distante.
    def horarios_livres(self, unidade_id: str, servico: str, desde: datetime, quantos: int) -> list[Horario]: ...
    # Cria a oferta e o link de uso único. Devolve: oferta_id, token, url.
    def criar_oferta(self, atendimento_id: str, execucao_id: str, horario_ids: list[str],
                     expira_em: datetime, decisao_id: str | None = None) -> dict[str, Any]: ...
    # Devolve ao menos: id, atendimento_id, unidade_id, decisao_id, horarios (lista de Horario),
    # status ('aberta' | 'respondida' | 'concluida' | 'expirada'), escolha, resultado, expira_em.
    def obter_oferta(self, oferta_id: str) -> dict[str, Any] | None: ...
    def ofertas_do_atendimento(self, atendimento_id: str) -> list[dict[str, Any]]: ...
    # Reserva o horário para o atendimento e marca o atendimento como remarcado. False = já ocupado.
    def reservar_horario(self, horario_id: str, atendimento_id: str, execucao_id: str) -> bool: ...
    # resultado: {"tipo": "remarcado" | "encaminhado" | "equipe" | "nova_oferta", ...}
    def concluir_oferta(self, oferta_id: str, resultado: dict[str, Any]) -> None: ...

    # pausa e retomada (pedir_humano)
    def criar_pendencia(
        self, execucao_id: str, unidade_id: str, motivo: str, pergunta: str, tool_use_id: str
    ) -> str: ...
    def obter_pendencia(self, pendencia_id: str) -> dict[str, Any] | None: ...
    def salvar_conversa(self, execucao_id: str, conversa: dict[str, Any]) -> None: ...
    def carregar_conversa(self, execucao_id: str) -> dict[str, Any] | None: ...
