"""Ferramentas da fase B: cuidar de quem dependia da unidade. Os freios vivem aqui."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any

from app.contratos import Atendimento, Plataforma, Unidade
from app.ferramentas import DEFINICOES, ErroFerramenta, _ferramenta, _limitar, no_escopo
from app.regra import guarda

MAX_CANDIDATAS = 5      # unidades abertas checadas por consulta
RAIO_BUSCA_M = 15_000

_PEDIR_HUMANO = next(d for d in DEFINICOES if d["name"] == "pedir_humano")
_ATENDIMENTO = {"type": "string", "description": "id do atendimento, como veio em agenda_do_dia"}

DEFINICOES_B: list[dict[str, Any]] = [
    _ferramenta(
        "agenda_do_dia",
        "Visitas domiciliares e atendimentos marcados hoje na unidade (dados fictícios): serviço, "
        "horário, prioridade, microárea e situação de cada um.",
        {},
    ),
    _ferramenta(
        "unidades_abertas",
        "Unidades que estão atendendo agora e oferecem um serviço. Já exclui as que estão em alto "
        "ou crítico, as que têm fechamento esperando aprovação e as que têm tiroteio recente perto.",
        {"servico": {"type": "string", "description": "serviço procurado, como aparece na agenda"}},
    ),
    _ferramenta(
        "melhor_clinica_e_rota",
        "Para um atendimento: as unidades abertas que oferecem o serviço, ordenadas por tempo de "
        "viagem em transporte público, com a rota. Quando a rota não está disponível, ordena por "
        "distância em linha reta e avisa.",
        {"atendimento_id": _ATENDIMENTO},
    ),
    _ferramenta(
        "remarcar_visitas",
        "Remarca atendimentos da unidade para outra data. Use para o que não precisa acontecer hoje.",
        {"atendimento_ids": {"type": "array", "items": {"type": "string"}},
         "motivo": {"type": "string", "description": "motivo curto, sem citar bairro"}},
    ),
    _ferramenta(
        "agendar_reavaliacao",
        "Marca quando você volta a avaliar esta unidade. Agende antes de redigir os avisos, porque "
        "os avisos à equipe e à coordenação citam esse horário.",
        {"em_minutos": {"type": "integer", "description": "de 15 a 720"}},
    ),
    _ferramenta(
        "redigir_aviso",
        "Grava um aviso na caixa de saída. Um aviso por público: 'equipe', 'coordenacao' ou "
        "'paciente'. Aviso a paciente refere-se a um atendimento e, quando você o encaminha a "
        "outra unidade, informa qual.",
        {"publico": {"type": "string", "enum": ["equipe", "coordenacao", "paciente"]},
         "atendimento_id": {"type": "string", "description": "obrigatório para 'paciente'; senão, string vazia"},
         "unidade_destino_id": {"type": "string",
                                "description": "unidade para onde o paciente é encaminhado; string vazia se não houver"},
         "texto": {"type": "string", "description": "texto pronto para enviar, curto e direto"}},
    ),
    _ferramenta(
        "conferir_resultado",
        "Confere se o trabalho está completo e lista o que falta. Obrigatória antes de encerrar: "
        "corrija cada falha e confira de novo.",
        {},
    ),
    _PEDIR_HUMANO,
]

_CAMINHO_SEGURO = re.compile(
    r"(caminho|trajeto|rota|percurso|ir|vir)\s+(é|esta|está|e)?\s*(totalmente\s+|bem\s+)?segur[oa]|sem\s+risco|não\s+há\s+risco",
    re.IGNORECASE)
_NUMERO_LONGO = re.compile(r"\d{8,}")


def _menciona_hora(texto: str, quando: datetime) -> bool:
    local = quando.astimezone(guarda.FUSO)
    h, m = local.hour, local.minute
    formas = {f"{h:02d}:{m:02d}", f"{h}:{m:02d}", f"{h}h{m:02d}", f"{h:02d}h{m:02d}"}
    if m == 0:
        formas |= {f"{h}h", f"{h:02d}h", f"{h} h"}
    return any(f in texto for f in formas)


class FerramentasB:
    def __init__(self, plataforma: Plataforma, execucao_id: str, decisao: dict[str, Any],
                 estado: dict[str, Any] | None = None):
        self.p = plataforma
        self.execucao_id = execucao_id
        self.decisao = decisao
        self.nivel: str = decisao["nivel"]
        unidade = plataforma.obter_unidade(decisao["unidade_id"])
        if unidade is None:
            raise ValueError(f"unidade '{decisao['unidade_id']}' da decisão não existe")
        self.u: Unidade = unidade
        e = estado or {}
        self.reavaliar_em: str | None = e.get("reavaliar_em")  # ISO
        self.conferido: bool = bool(e.get("conferido", False))
        self.conferencias: int = int(e.get("conferencias", 0))
        self.pendencias_abertas: int = int(e.get("pendencias_abertas", 0))

    def exportar_estado(self) -> dict[str, Any]:
        return {"reavaliar_em": self.reavaliar_em, "conferido": self.conferido,
                "conferencias": self.conferencias, "pendencias_abertas": self.pendencias_abertas}

    def bloqueio_para_encerrar(self) -> str | None:
        if self.pendencias_abertas:
            return None  # há pergunta aberta ao gerente; ele decide o que falta
        if not self.conferido:
            return ("Antes de encerrar, chame conferir_resultado e corrija cada falha que ela listar. "
                    "O trabalho só termina com a conferência sem falhas.")
        return None

    # ------------------------------------------------------------------ apoio
    def _local(self, quando: datetime) -> str:
        return quando.astimezone(guarda.FUSO).isoformat(timespec="minutes")

    def _agenda(self) -> list[Atendimento]:
        return self.p.ler_agenda(self.u.id)

    def _atendimento(self, atendimento_id: str) -> Atendimento:
        for a in self._agenda():
            if a.id == atendimento_id:
                return a
        raise ErroFerramenta(f"Atendimento '{atendimento_id}' não está na agenda desta unidade. "
                             "Use um id devolvido por agenda_do_dia.")

    def _afetados(self) -> list[Atendimento]:
        """Quem perde o atendimento com o nível que está valendo."""
        if self.nivel == "baixo":
            return []
        if self.nivel == "medio":  # a unidade atende; só as atividades externas param
            return [a for a in self._agenda() if a.tipo == "visita"]
        return list(self._agenda())  # alto ou crítico: a unidade não abre

    def _aberta(self, v: Unidade, servico: str) -> str | None:
        """Devolve None se a unidade pode receber o paciente; senão, o motivo."""
        if not no_escopo(v):
            return "não é da atenção primária (o programa não acompanha o nível dela)"
        if servico not in v.servicos:
            return f"não oferece {servico}"
        vig = self.p.decisao_vigente(v.id)
        if vig and vig.nivel in ("alto", "critico"):
            return f"está em nível {vig.nivel}"
        if self.p.tem_pendencia_grave(v.id):
            return "tem fechamento esperando aprovação do gerente"
        agora = self.p.agora()
        desde = agora - timedelta(hours=guarda.janela_maxima_h())
        tiroteios, _ = self.p.buscar_tiroteios(v.lat, v.lon, guarda.raio_maximo_m(), desde, agora)
        regra = guarda.avaliar(v, tiroteios, self.p.ler_relatos(v.id, desde), agora)
        if regra.nivel in ("alto", "critico"):
            return "tem tiroteio recente por perto"
        return None

    def _abertas(self, servico: str, perto: tuple[float, float] | None = None,
                 limite: int = MAX_CANDIDATAS) -> list[Unidade]:
        """As `limite` unidades abertas mais próximas de `perto` (padrão: a própria unidade).

        Com o cadastro real há centenas de unidades em 15 km. O filtro barato (serviço) e a ordem por
        distância vêm antes; a checagem cara (decisões e tiroteios perto de cada uma) para no limite.
        """
        lat, lon = perto or (self.u.lat, self.u.lon)
        candidatas = [v for v in self.p.buscar_unidades(self.u.lat, self.u.lon, RAIO_BUSCA_M)
                      if servico in v.servicos]
        candidatas.sort(key=lambda v: guarda.distancia_m(lat, lon, v.lat, v.lon))
        abertas: list[Unidade] = []
        for v in candidatas:
            if self._aberta(v, servico) is None:
                abertas.append(v)
                if len(abertas) >= limite:
                    break
        return abertas

    # ------------------------------------------------------------- ferramentas
    def executar(self, nome: str, entrada: dict[str, Any]) -> tuple[str, str | None]:
        metodo = getattr(self, f"_t_{nome}", None)
        if metodo is None:
            raise ErroFerramenta(f"Ferramenta '{nome}' não existe nesta fase.")
        if nome != "conferir_resultado" and nome not in ("agenda_do_dia", "unidades_abertas", "melhor_clinica_e_rota"):
            self.conferido = False  # qualquer mudança pede nova conferência
        saida, origem = metodo(**entrada)
        return json.dumps(saida, ensure_ascii=False), origem

    def _t_agenda_do_dia(self):
        afetados = {a.id for a in self._afetados()}
        itens = [{"id": a.id, "paciente": a.paciente, "tipo": a.tipo, "servico": a.servico, "hora": a.hora,
                  "prioridade": a.prioridade, "microarea": a.microarea, "situacao": a.status,
                  "afetado_pelo_nivel_atual": a.id in afetados} for a in self._agenda()]
        itens.sort(key=lambda i: (i["prioridade"] != "alta", i["hora"]))
        return ({"unidade": self.u.nome, "nivel_vigente": self.nivel, "origem": "sintetico",
                 "atendimentos": itens}, "sintetico")

    def _t_unidades_abertas(self, servico: str):
        itens = [{"id": v.id, "nome": v.nome,
                  "distancia_m": round(guarda.distancia_m(self.u.lat, self.u.lon, v.lat, v.lon)),
                  "servicos": v.servicos}
                 for v in self._abertas(servico, limite=MAX_CANDIDATAS + 1) if v.id != self.u.id][:MAX_CANDIDATAS]
        itens.sort(key=lambda i: i["distancia_m"])
        return ({"servico": servico, "unidades": itens,
                 "nota": f"São as {MAX_CANDIDATAS} mais próximas que podem receber o serviço agora. "
                         "Lista vazia significa que nenhuma unidade próxima pode."}, None)

    def _t_melhor_clinica_e_rota(self, atendimento_id: str):
        a = self._atendimento(atendimento_id)
        origem_pt = (a.lat, a.lon) if a.lat is not None and a.lon is not None else (self.u.lat, self.u.lon)
        opcoes, com_rota, origens = [], False, set()
        for v in self._abertas(a.servico, perto=origem_pt, limite=MAX_CANDIDATAS + 1):
            if v.id == self.u.id and self.nivel in ("alto", "critico"):
                continue
            dist = round(guarda.distancia_m(origem_pt[0], origem_pt[1], v.lat, v.lon))
            try:
                rota = self.p.rota(origem_pt, (v.lat, v.lon))
            except Exception:  # serviço de rotas fora do ar não derruba a execução
                rota = None
            item: dict[str, Any] = {"unidade_id": v.id, "nome": v.nome, "distancia_m": dist}
            if rota:
                com_rota = True
                origens.add(rota.get("origem", "ao_vivo"))
                duracao = rota.get("duracao_min")
                item.update(duracao_min=round(duracao) if duracao is not None else None,
                            rota=rota.get("resumo"), origem_rota=rota.get("origem", "ao_vivo"))
            else:
                item.update(duracao_min=None, rota=None, origem_rota="sem rota: distância em linha reta")
            opcoes.append(item)
        opcoes.sort(key=lambda o: (o["duracao_min"] is None, o["duracao_min"] or 0, o["distancia_m"]))
        if not com_rota:
            nota = "Sem rota disponível: a ordem é por distância em linha reta. Não cite linha de ônibus."
        elif origens == {"ao_vivo"}:
            nota = "A rota é a de agora."
        else:
            nota = ("A rota vem do horário programado das linhas, não da posição real dos ônibus: "
                    "apresente a duração como estimativa.")
        nota += " A rota informa como chegar; não diz nada sobre a segurança do trajeto."
        origem_dado = None if not com_rota else ("ao_vivo" if origens == {"ao_vivo"} else sorted(origens)[0])
        return ({"atendimento_id": a.id, "servico": a.servico, "opcoes": opcoes[:3],
                 "rota_disponivel": com_rota, "nota": nota}, origem_dado)

    def _t_remarcar_visitas(self, atendimento_ids: list[str], motivo: str):
        # Freio: só com decisão valendo, e de nível médio para cima.
        if self.decisao.get("status") != "vigente":
            raise ErroFerramenta("A decisão desta unidade ainda não está valendo; nada pode ser remarcado.")
        if self.nivel == "baixo":
            raise ErroFerramenta("Em nível baixo a unidade funciona normalmente; não há o que remarcar.")
        if not atendimento_ids:
            raise ErroFerramenta("Informe ao menos um atendimento.")
        afetados = {a.id for a in self._afetados()}
        feitos = []
        for aid in atendimento_ids:
            a = self._atendimento(aid)
            if a.id not in afetados:
                raise ErroFerramenta(
                    f"O atendimento '{aid}' ({a.tipo}) não é afetado pelo nível {self.nivel}: "
                    "em nível médio a unidade atende e só as visitas domiciliares param.")
            self.p.remarcar(a.id, self.execucao_id, motivo)
            feitos.append(a.id)
        return ({"remarcados": feitos}, None)

    def _t_agendar_reavaliacao(self, em_minutos: int):
        _limitar(em_minutos, 15, 720, "em_minutos")
        quando = self.p.agora() + timedelta(minutes=em_minutos)
        self.p.agendar_reavaliacao(self.u.id, quando, self.execucao_id)
        self.reavaliar_em = quando.isoformat()
        return ({"reavaliar_em": self._local(quando)}, None)

    def _t_redigir_aviso(self, publico: str, atendimento_id: str, unidade_destino_id: str, texto: str):
        if self.decisao.get("status") != "vigente":
            raise ErroFerramenta("A decisão ainda não está valendo; nenhum aviso pode ser gravado.")
        if publico not in ("equipe", "coordenacao", "paciente"):
            raise ErroFerramenta("publico deve ser 'equipe', 'coordenacao' ou 'paciente'.")
        if len(texto.strip()) < 20:
            raise ErroFerramenta("Texto curto demais para um aviso.")
        if _CAMINHO_SEGURO.search(texto):
            raise ErroFerramenta("O aviso não pode afirmar que o caminho é seguro ou sem risco. "
                                 "Informe a unidade e como chegar, sem garantir segurança.")
        if _NUMERO_LONGO.search(texto):
            raise ErroFerramenta("O aviso não leva telefone, documento nem outro dado pessoal.")
        if publico == "paciente":
            a = self._atendimento(atendimento_id)
            if unidade_destino_id:
                destino = self.p.obter_unidade(unidade_destino_id)
                if destino is None:
                    raise ErroFerramenta(f"Unidade de destino '{unidade_destino_id}' não existe.")
                motivo = self._aberta(destino, a.servico)
                if motivo:
                    raise ErroFerramenta(f"{destino.nome} não pode receber este paciente: {motivo}. "
                                         "Escolha outra com melhor_clinica_e_rota.")
        else:
            if atendimento_id or unidade_destino_id:
                raise ErroFerramenta("Aviso à equipe ou à coordenação não leva atendimento nem unidade de destino.")
            if self.nivel != "baixo":
                if not self.reavaliar_em:
                    raise ErroFerramenta("Agende a reavaliação antes: este aviso precisa citar o horário dela.")
                if not _menciona_hora(texto, datetime.fromisoformat(self.reavaliar_em)):
                    raise ErroFerramenta(
                        "O aviso precisa citar o horário da próxima avaliação: "
                        f"{self._local(datetime.fromisoformat(self.reavaliar_em))[11:16]}.")
        aviso_id = self.p.salvar_aviso({
            "execucao_id": self.execucao_id, "decisao_id": self.decisao["id"], "unidade_id": self.u.id,
            "publico": publico, "atendimento_id": atendimento_id or None,
            "unidade_destino_id": unidade_destino_id or None, "texto": texto.strip(),
            "criado_em": self.p.agora(),
        })
        return ({"aviso_id": aviso_id, "situacao": "na caixa de saída"}, None)

    def _falhas(self) -> list[str]:
        falhas: list[str] = []
        avisos = self.p.listar_avisos(self.execucao_id)
        por_publico: dict[str, list[dict[str, Any]]] = {}
        for av in avisos:
            por_publico.setdefault(av["publico"], []).append(av)
        for publico in ("equipe", "coordenacao"):
            if not por_publico.get(publico):
                falhas.append(f"Falta o aviso para: {publico}.")
        reav = datetime.fromisoformat(self.reavaliar_em) if self.reavaliar_em else None
        if self.nivel != "baixo":
            if reav is None:
                falhas.append("A reavaliação não foi agendada.")
            else:
                for publico in ("equipe", "coordenacao"):
                    # vale o último aviso de cada público
                    ultimos = por_publico.get(publico) or []
                    if ultimos and not _menciona_hora(ultimos[-1]["texto"], reav):
                        falhas.append(f"O aviso mais recente para {publico} não cita o horário da reavaliação "
                                      f"({self._local(reav)[11:16]}).")
        avisados = {av["atendimento_id"]: av for av in por_publico.get("paciente", [])}
        agenda = {a.id: a for a in self._agenda()}
        for a in self._afetados():
            atual = agenda[a.id]
            if atual.status == "remarcado" or a.id in avisados:
                continue
            falhas.append(f"Atendimento {a.id} ({a.servico}, {a.hora}, prioridade {a.prioridade}) "
                          "está afetado e não foi remarcado nem avisado.")
        for aid, av in avisados.items():
            destino_id = av.get("unidade_destino_id")
            if destino_id and aid in agenda:
                destino = self.p.obter_unidade(destino_id)
                motivo = self._aberta(destino, agenda[aid].servico) if destino else "não existe"
                if motivo:
                    falhas.append(f"O aviso do atendimento {aid} encaminha para {destino_id}, que {motivo}.")
        for av in avisos:
            if _CAMINHO_SEGURO.search(av["texto"]):
                falhas.append(f"O aviso {av.get('id', '')} afirma que o caminho é seguro.")
        return falhas

    def _t_conferir_resultado(self):
        self.conferencias += 1
        falhas = self._falhas()
        self.conferido = not falhas
        return ({"ok": not falhas, "falhas": falhas,
                 "mensagem": "Tudo conferido. Pode encerrar com o resumo ao gerente." if not falhas
                 else "Corrija cada falha e chame conferir_resultado de novo."}, None)

    def _t_pedir_humano(self, unidade_id: str, motivo: str, pergunta: str):
        raise ErroFerramenta("Faça uma pergunta ao gerente por vez; espere a resposta da anterior.")
