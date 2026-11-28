"""Ferramentas da fase de resposta: o paciente respondeu a uma oferta de remarcação pelo link.

A escolha chega como valor de lista fechada (contratos.ESCOLHA_*, PREFIXO_HORARIO), nunca como
texto livre. Cada escolha tem uma saída, e a execução só encerra com a oferta resolvida.
"""
from __future__ import annotations

from typing import Any

from app.contratos import (ESCOLHA_NAO_CONSIGO, ESCOLHA_OUTRA_CLINICA, PREFIXO_HORARIO, Atendimento,
                           Plataforma)
from app.ferramentas import ErroFerramenta, _ferramenta
from app.ferramentas.fase_b import DEFINICOES_B, FerramentasB

# sem pedir_humano: pelo link ninguém está esperando do outro lado, e uma pergunta ao gerente vence em
# 15 minutos e some. O caso que precisa de gente vira um aviso à equipe, que fica na caixa de saída.
_DA_FASE_B = ("horarios_livres", "oferecer_remarcacao", "melhor_clinica_e_rota", "redigir_aviso")

DEFINICOES_R: list[dict[str, Any]] = [
    _ferramenta(
        "confirmar_remarcacao",
        "Grava na agenda o horário que o paciente escolheu no link. Se o horário foi ocupado nesse "
        "meio-tempo, avisa: consulte horarios_livres e faça nova oferta com oferecer_remarcacao.",
        {},
    ),
    _ferramenta(
        "passar_para_equipe",
        "Deixa um recado para a equipe da unidade procurar o paciente. Use quando ele disse que não consegue "
        "nenhuma das opções ou quando nenhuma unidade pode recebê-lo. O recado fica registrado até alguém "
        "resolver; a execução segue sem esperar resposta.",
        {"motivo": {"type": "string", "description": "o que a equipe precisa saber, em uma ou duas frases"}},
    ),
    *[d for d in DEFINICOES_B if d["name"] in _DA_FASE_B],
]
_NOMES = {d["name"] for d in DEFINICOES_R}


def escolha_valida(oferta: dict[str, Any]) -> bool:
    escolha = oferta.get("escolha") or ""
    if escolha in (ESCOLHA_OUTRA_CLINICA, ESCOLHA_NAO_CONSIGO):
        return True
    ids = {h.id for h in oferta.get("horarios", [])}
    return escolha.startswith(PREFIXO_HORARIO) and escolha[len(PREFIXO_HORARIO):] in ids


class FerramentasR(FerramentasB):
    exige_vigente = False     # a resposta pode chegar depois de a unidade reabrir
    excluir_propria = True    # "outra clínica" nunca devolve a própria unidade

    def __init__(self, plataforma: Plataforma, execucao_id: str, oferta: dict[str, Any],
                 estado: dict[str, Any] | None = None):
        decisao = (plataforma.obter_decisao(oferta["decisao_id"]) if oferta.get("decisao_id") else None) or {
            "id": oferta.get("decisao_id"), "unidade_id": oferta["unidade_id"], "nivel": "alto", "status": "vigente"}
        super().__init__(plataforma, execucao_id, decisao, estado)
        self.oferta_id: str = oferta["id"]
        self.atendimento_id: str = oferta["atendimento_id"]
        self.escolha: str = oferta["escolha"]
        self.horarios_oferta = {h.id: h for h in oferta.get("horarios", [])}
        e = estado or {}
        self.resolvida: str = e.get("resolvida", "")  # "", "remarcado", "encaminhado", "nova_oferta", "equipe"
        self.avisou: bool = bool(e.get("avisou", False))

    def exportar_estado(self) -> dict[str, Any]:
        return {**super().exportar_estado(), "resolvida": self.resolvida, "avisou": self.avisou}

    def bloqueio_para_encerrar(self) -> str | None:
        if self.pendencias_abertas:
            return None
        if not self.resolvida:
            return ("A escolha do paciente ainda não foi resolvida. Use confirmar_remarcacao, encaminhe com "
                    "melhor_clinica_e_rota e redigir_aviso, ou deixe o caso com a equipe usando passar_para_equipe.")
        if self.resolvida == "remarcado" and not self.avisou:
            return "Falta confirmar ao paciente: redija o aviso com a data e a hora do novo atendimento."
        return None

    def _resolver(self, tipo: str, **dados: Any) -> None:
        self.p.concluir_oferta(self.oferta_id, {"tipo": tipo, "execucao_id": self.execucao_id, **dados})
        self.resolvida = tipo

    # ganchos da fase B
    def _pode_ofertar(self, a: Atendimento) -> None:
        if a.id != self.atendimento_id:
            raise ErroFerramenta(f"Nesta execução você só trata o atendimento '{self.atendimento_id}'.")

    def _oferta_em_troca(self) -> str | None:
        return self.oferta_id

    def _ao_ofertar(self, oferta_id: str) -> None:
        self._resolver("nova_oferta", nova_oferta_id=oferta_id)

    def _t_passar_para_equipe(self, motivo: str):
        if not motivo.strip():
            raise ErroFerramenta("Diga o motivo para a equipe.")
        if self.resolvida:
            raise ErroFerramenta(f"Esta oferta já foi resolvida como '{self.resolvida}'.")
        a = self._atendimento(self.atendimento_id)
        aviso_id = self.p.salvar_aviso({
            "execucao_id": self.execucao_id, "decisao_id": self.decisao.get("id"), "unidade_id": self.u.id,
            "publico": "equipe", "atendimento_id": None, "unidade_destino_id": None, "canal": "link",
            "texto": f"Resposta pelo link de {a.paciente} ({a.servico}, {a.hora}): {motivo.strip()} "
                     "Procurar o paciente.",
            "criado_em": self.p.agora()})
        self._resolver("equipe", aviso_id=aviso_id, atendimento_id=self.atendimento_id)
        return ({"registrado": True, "aviso_id": aviso_id,
                 "proximo_passo": "Avise o paciente, com redigir_aviso, que a equipe da unidade vai procurá-lo. "
                                  "Não prometa data nem horário."}, None)

    # ferramentas
    def executar(self, nome: str, entrada: dict[str, Any]) -> tuple[str, str | None]:
        if nome not in _NOMES:
            raise ErroFerramenta(f"Ferramenta '{nome}' não existe nesta fase.")
        return super().executar(nome, entrada)

    def _t_confirmar_remarcacao(self):
        if not self.escolha.startswith(PREFIXO_HORARIO):
            raise ErroFerramenta("O paciente não escolheu um horário; não há o que confirmar.")
        if self.resolvida:
            raise ErroFerramenta("Esta oferta já foi resolvida.")
        horario = self.horarios_oferta[self.escolha[len(PREFIXO_HORARIO):]]
        if not self.p.reservar_horario(horario.id, self.atendimento_id, self.execucao_id):
            return ({"confirmado": False,
                     "motivo": "O horário escolhido foi ocupado antes da confirmação.",
                     "proximo_passo": "Consulte horarios_livres e faça nova oferta com oferecer_remarcacao, "
                                      "explicando no aviso que o horário não está mais disponível."}, None)
        self._resolver("remarcado", horario_id=horario.id, inicio=horario.inicio.isoformat())
        return ({"confirmado": True, "novo_horario": self._local(horario.inicio), "unidade": self.u.nome,
                 "proximo_passo": "Redija o aviso de confirmação ao paciente com a data e a hora."}, "sintetico")

    def _t_redigir_aviso(self, publico: str, atendimento_id: str, unidade_destino_id: str, texto: str):
        if publico != "paciente" or atendimento_id != self.atendimento_id:
            raise ErroFerramenta(f"Nesta execução o aviso vai só ao paciente do atendimento '{self.atendimento_id}'.")
        if unidade_destino_id and self.escolha != ESCOLHA_OUTRA_CLINICA:
            raise ErroFerramenta("O paciente não pediu outra clínica; não informe unidade de destino.")
        saida = super()._t_redigir_aviso(publico, atendimento_id, unidade_destino_id, texto)
        self.avisou = True
        if unidade_destino_id and not self.resolvida:
            self._resolver("encaminhado", unidade_destino_id=unidade_destino_id)
        return saida
