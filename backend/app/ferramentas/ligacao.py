"""Ferramentas da ligação ao paciente: a unidade fechou e o agente conversa com quem perde o atendimento.

A conversa é livre; o que o agente pode FAZER por ela é fechado e conferido em código: só marca horário
que a agenda devolveu, só encaminha para unidade aberta, que oferece o serviço e sem tiroteio recente
perto, e a ligação só encerra com o caso resolvido ou passado à equipe.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from app.contratos import Plataforma
from app.ferramentas import ErroFerramenta, _ferramenta
from app.ferramentas.fase_b import FerramentasB, link_do_mapa, nome_para_paciente

_UNIDADE = {"type": "string", "description": "id da unidade, como veio em melhor_clinica_e_rota"}

DEFINICOES_L: list[dict[str, Any]] = [
    _ferramenta(
        "horarios_livres",
        "Próximos horários livres na agenda da unidade para o serviço deste paciente (agenda fictícia). "
        "Consulte antes de falar em datas.",
        {"quantos": {"type": "integer", "description": "de 1 a 6"}},
    ),
    _ferramenta(
        "outras_unidades",
        "Unidades abertas agora que oferecem o serviço deste paciente, da mais rápida de chegar para a mais "
        "demorada, com a linha de ônibus quando houver. Já exclui as fechadas e as que têm tiroteio perto.",
        {},
    ),
    _ferramenta(
        "marcar_horario",
        "Grava na agenda o horário que o paciente aceitou. Use só depois de ele confirmar de viva voz.",
        {"horario_id": {"type": "string", "description": "id de um horário devolvido por horarios_livres"}},
    ),
    _ferramenta(
        "encaminhar_para_unidade",
        "Registra que o paciente vai ser atendido hoje em outra unidade. Use só depois de ele aceitar. "
        "O sistema manda por mensagem o nome da unidade e o link do mapa.",
        {"unidade_destino_id": _UNIDADE},
    ),
    _ferramenta(
        "passar_para_equipe",
        "Deixa um recado para a equipe da unidade procurar o paciente. Use quando ele não pode nenhuma das "
        "opções, pede para falar com uma pessoa, relata algo urgente de saúde ou a conversa não avança.",
        {"motivo": {"type": "string", "description": "o que a equipe precisa saber, em uma ou duas frases"}},
    ),
    _ferramenta(
        "encerrar_ligacao",
        "Encerra a ligação. Só depois de o caso estar resolvido (horário marcado, encaminhado ou passado à "
        "equipe) e de você ter se despedido.",
        {"resumo": {"type": "string", "description": "uma frase para o registro: o que ficou combinado"}},
    ),
]
_NOMES = {d["name"] for d in DEFINICOES_L}


_DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]


def _por_extenso(iso: str) -> str:
    """"2026-11-30T09:30-03:00" vira "segunda-feira, 30/11, às 09:30"."""
    d = datetime.fromisoformat(iso)
    return f"{_DIAS[d.weekday()]}, {d:%d/%m}, às {d:%H:%M}"


class FerramentasL(FerramentasB):
    exige_vigente = False
    sem_destino = ("Nenhuma unidade cabe na regra de encaminhamento para este paciente: não ofereça outra "
                   "unidade. Ofereça um horário na própria unidade (horarios_livres e marcar_horario); sem "
                   "horário livre, use passar_para_equipe.")

    def __init__(self, plataforma: Plataforma, execucao_id: str, decisao: dict[str, Any], atendimento_id: str,
                 estado: dict[str, Any] | None = None):
        super().__init__(plataforma, execucao_id, decisao, estado)
        self.atendimento_id = atendimento_id
        e = estado or {}
        self.resultado: str = e.get("resultado", "")   # "", "remarcado", "encaminhado", "equipe"
        self.detalhe: dict[str, Any] = dict(e.get("detalhe", {}))
        self.encerrada: bool = bool(e.get("encerrada", False))
        self.resumo: str = e.get("resumo", "")
        self.horarios: dict[str, str] = dict(e.get("horarios", {}))  # id -> data e hora local

    def exportar_estado(self) -> dict[str, Any]:
        return {**super().exportar_estado(), "resultado": self.resultado, "detalhe": self.detalhe,
                "encerrada": self.encerrada, "resumo": self.resumo, "horarios": self.horarios}

    def executar(self, nome: str, entrada: dict[str, Any]) -> tuple[str, str | None]:
        if nome not in _NOMES:
            raise ErroFerramenta(f"Ferramenta '{nome}' não existe nesta ligação.")
        if self.encerrada:
            raise ErroFerramenta("A ligação já foi encerrada.")
        saida, origem = getattr(self, f"_l_{nome}")(**entrada)
        return json.dumps(saida, ensure_ascii=False), origem

    def _aviso(self, texto: str, destino_id: str | None = None, publico: str = "paciente") -> None:
        self.p.salvar_aviso({
            "execucao_id": self.execucao_id, "decisao_id": self.decisao.get("id"), "unidade_id": self.u.id,
            "publico": publico, "atendimento_id": self.atendimento_id if publico == "paciente" else None,
            "unidade_destino_id": destino_id, "texto": texto, "canal": "ligacao", "criado_em": self.p.agora()})

    def _l_horarios_livres(self, quantos: int):
        saida, origem = self._t_horarios_livres(self.atendimento_id, quantos)
        for h in saida["horarios"]:
            h["quando"] = _por_extenso(h["inicio"])
            self.horarios[h["id"]] = h["quando"]
        saida["como_falar"] = "Diga o dia da semana, a data e a hora por extenso, um horário de cada vez."
        return saida, origem

    def _l_outras_unidades(self):
        saida, origem = self._t_melhor_clinica_e_rota(self.atendimento_id)
        saida["como_falar"] = ("Fale o nome da unidade como em nome_para_o_paciente e o tempo estimado. A rota "
                               "mostra como chegar; ela não diz nada sobre segurança do trajeto.")
        return saida, origem

    def _l_marcar_horario(self, horario_id: str):
        if self.resultado:
            raise ErroFerramenta(f"Este caso já ficou como '{self.resultado}'. Despeça-se e use encerrar_ligacao.")
        if horario_id not in self.horarios:
            raise ErroFerramenta("Esse horário não veio de horarios_livres nesta ligação. Consulte a agenda e "
                                 "ofereça um dos horários devolvidos.")
        if not self.p.reservar_horario(horario_id, self.atendimento_id, self.execucao_id):
            return ({"marcado": False, "motivo": "O horário acabou de ser ocupado.",
                     "proximo_passo": "Peça desculpas, consulte horarios_livres de novo e ofereça outro."}, None)
        quando = self.horarios[horario_id]
        self.resultado, self.detalhe = "remarcado", {"horario_id": horario_id, "quando": quando}
        self._aviso(f"{nome_para_paciente(self.u)}: seu atendimento foi remarcado para {quando}, como combinado "
                    "por telefone.")
        return ({"marcado": True, "quando": quando, "unidade": nome_para_paciente(self.u),
                 "proximo_passo": "Confirme a data e a hora ao paciente, diga que ele vai receber uma mensagem com "
                                  "esses dados, despeça-se e use encerrar_ligacao."}, "sintetico")

    def _l_encaminhar_para_unidade(self, unidade_destino_id: str):
        if self.resultado:
            raise ErroFerramenta(f"Este caso já ficou como '{self.resultado}'. Despeça-se e use encerrar_ligacao.")
        destino = self.p.obter_unidade(unidade_destino_id)
        if destino is None:
            raise ErroFerramenta(f"Unidade '{unidade_destino_id}' não existe. Use um id de outras_unidades.")
        a = self._atendimento(self.atendimento_id)
        motivo = self._motivo_destino(a, destino)
        if motivo:
            raise ErroFerramenta(f"{nome_para_paciente(destino)} não pode receber este paciente: {motivo}. "
                                 "Consulte outras_unidades e ofereça outra; se nenhuma servir, ofereça um "
                                 "horário na própria unidade (horarios_livres e marcar_horario) ou use "
                                 "passar_para_equipe.")
        nome = nome_para_paciente(destino)
        self.resultado, self.detalhe = "encaminhado", {"unidade_destino_id": destino.id, "unidade": nome}
        self._aviso(f"Como combinado por telefone, seu atendimento de hoje ({a.servico}) será em {nome}. "
                    f"Onde fica: {link_do_mapa(destino)}", destino.id)
        return ({"registrado": True, "unidade": nome,
                 "proximo_passo": "Diga que ele vai receber uma mensagem com o nome da unidade e o link do mapa, "
                                  "despeça-se e use encerrar_ligacao."}, None)

    def _l_passar_para_equipe(self, motivo: str):
        if not motivo.strip():
            raise ErroFerramenta("Diga o motivo para a equipe.")
        a = self._atendimento(self.atendimento_id)
        if not self.resultado:
            self.resultado, self.detalhe = "equipe", {"motivo": motivo.strip()}
        self._aviso(f"Ligação para {a.paciente} ({a.servico}, {a.hora}): {motivo.strip()} Procurar o paciente.",
                    publico="equipe")
        return ({"registrado": True,
                 "proximo_passo": "Diga ao paciente que a equipe da unidade vai procurá-lo, despeça-se e use "
                                  "encerrar_ligacao."}, None)

    def _l_encerrar_ligacao(self, resumo: str):
        if not self.resultado:
            raise ErroFerramenta("O caso ainda não foi resolvido. Marque um horário, encaminhe a outra unidade ou "
                                 "use passar_para_equipe antes de encerrar.")
        self.encerrada, self.resumo = True, resumo.strip()
        return ({"encerrada": True,
                 "proximo_passo": "Escreva agora a última fala, dirigida ao paciente e tratando-o por você: o que "
                                  "ficou combinado, que ele vai receber uma mensagem com esses dados, e a "
                                  "despedida. O paciente ouve essa fala; não escreva resumo nem registro."}, None)
