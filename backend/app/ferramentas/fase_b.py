"""Ferramentas da fase B: cuidar de quem dependia da unidade. Os freios vivem aqui."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any

from app.contratos import Atendimento, Horario, Plataforma, Unidade
from app.ferramentas import DEFINICOES, ErroFerramenta, _ferramenta, _limitar, no_escopo
from app.regra import encaminhamento, guarda

MAX_CANDIDATAS = 5      # unidades abertas checadas por consulta
RAIO_BUSCA_M = 15_000
VALIDADE_OFERTA_H = 48  # o link de remarcação vale por esse tempo
LIMITE_SMS = 160
RESERVA_LINK = 68       # espaço que o link ocupa no SMS
MAX_TEXTO_OFERTA = LIMITE_SMS - RESERVA_LINK
MARCADOR_LINK = "{link}"
MARCADOR_MAPA = "{mapa}"  # no aviso de encaminhamento: vira o link do Google Maps da unidade de destino


def link_do_mapa(u: Unidade) -> str:
    """Link do Google Maps para o ponto da unidade (URL pública do Maps, sem chave)."""
    return f"https://www.google.com/maps/search/?api=1&query={u.lat:.6f},{u.lon:.6f}"


_SIGLAS = {"CF": "Clínica da Família", "CMS": "Centro Municipal de Saúde"}
_MINUSCULAS = {"De", "Da", "Do", "Dos", "Das", "E", "Y"}


def nome_para_paciente(u: Unidade) -> str:
    """Nome da unidade como se diz a um paciente: sem a sigla da secretaria nem a área de planejamento.
    "SMS CF RODRIGO Y AGUILAR ROIG AP 31" vira "Clínica da Família Rodrigo y Aguilar Roig"."""
    palavras = re.sub(r"\s+AP\s*\d+\s*$", "", u.nome.strip(), flags=re.IGNORECASE).split()
    if palavras and palavras[0].upper() == "SMS":
        palavras = palavras[1:]
    saida = []
    for i, w in enumerate(palavras):
        if i == 0 and w.upper() in _SIGLAS:
            saida.append(_SIGLAS[w.upper()])
        elif w.isupper() or w.islower():
            t = w.capitalize()
            saida.append(t.lower() if t in _MINUSCULAS and i > 0 else t)
        else:
            saida.append(w)
    return " ".join(saida) or u.nome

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
        "horarios_livres",
        "Próximos horários livres na agenda da unidade para o serviço de um atendimento (agenda "
        "fictícia), do mais próximo ao mais distante. Consulte antes de oferecer remarcação.",
        {"atendimento_id": _ATENDIMENTO,
         "quantos": {"type": "integer", "description": "de 1 a 6"}},
    ),
    _ferramenta(
        "oferecer_remarcacao",
        "Oferece remarcação a um paciente: cria um link de uso único com os horários que você "
        "escolheu e grava o aviso (SMS e e-mail) na caixa de saída. Na página do link o paciente "
        "escolhe um dos horários, pede outra clínica próxima ou diz que não consegue; a resposta "
        "volta para você. Use para o que não precisa acontecer hoje.",
        {"atendimento_id": _ATENDIMENTO,
         "horario_ids": {"type": "array", "items": {"type": "string"},
                         "description": "de 1 a 4 ids devolvidos por horarios_livres, os mais próximos primeiro"},
         "texto_aviso": {"type": "string",
                         "description": f"SMS de até {MAX_TEXTO_OFERTA} caracteres, com o marcador {MARCADOR_LINK} "
                                        "onde o link entra. Diga o que aconteceu em uma frase e peça para abrir o link."}},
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
        "'paciente'. Aviso a paciente refere-se a um atendimento. Quando você o encaminha a outra "
        "unidade, informe unidade_destino_id e escreva no texto o marcador {mapa} uma vez: o sistema "
        "troca pelo link do Google Maps da unidade de destino.",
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
        self.horarios_vistos: set[str] = set(e.get("horarios_vistos", []))

    # o que fazer quando nenhuma unidade cabe na regra de encaminhamento
    sem_destino = ("Nenhuma unidade cabe na regra de encaminhamento para este paciente: não o encaminhe a "
                   "outra unidade. Ofereça remarcação na própria unidade (horarios_livres e "
                   "oferecer_remarcacao); sem horário livre, use pedir_humano.")
    exige_vigente = True     # a fase de resposta do paciente (resposta.py) não depende da decisão
    excluir_propria = False  # na fase de resposta, 'outra clínica' nunca é a própria unidade

    def exportar_estado(self) -> dict[str, Any]:
        return {"reavaliar_em": self.reavaliar_em, "conferido": self.conferido,
                "conferencias": self.conferencias, "pendencias_abertas": self.pendencias_abertas,
                "horarios_vistos": sorted(self.horarios_vistos)}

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

    def _origem_de(self, a: Atendimento) -> tuple[tuple[float, float], tuple[float, float] | None]:
        """(ponto de partida da rota, ponto de saída do paciente). Sem coordenada, a rota parte da
        unidade, e a saída do paciente não é conhecida (não entra na checagem de tiroteio)."""
        if a.lat is not None and a.lon is not None:
            return (a.lat, a.lon), (a.lat, a.lon)
        return (self.u.lat, self.u.lon), None

    def _tiroteios_recentes(self) -> list:
        return encaminhamento.tiroteios_recentes(self.p.buscar_tiroteios, self.p.agora())

    def _rota(self, origem: tuple[float, float], destino: Unidade) -> dict[str, Any] | None:
        try:
            return self.p.rota(origem, (destino.lat, destino.lon))
        except Exception:  # serviço de rotas fora do ar não derruba a execução
            return None

    def _escolha(self, a: Atendimento, v: Unidade, tiros: list | None = None,
                 rota: dict[str, Any] | None = None, com_rota: bool = False) -> encaminhamento.Escolha:
        """Regra de encaminhamento (regra/encaminhamento.py) para levar `a` até `v`."""
        partida, saida = self._origem_de(a)
        if not com_rota:
            rota = self._rota(partida, v)
        return encaminhamento.escolher(rota, self._tiroteios_recentes() if tiros is None else tiros,
                                       self.p.agora(), encaminhamento.limite_para(a.servico, a.prioridade),
                                       saida, (v.lat, v.lon))

    def _motivo_destino(self, a: Atendimento, v: Unidade) -> str | None:
        """None se `v` pode receber `a` agora; senão, o motivo (unidade fechada ou regra de encaminhamento)."""
        motivo = self._aberta(v, a.servico)
        if motivo:
            return motivo
        e = self._escolha(a, v)
        return None if e.permitida else e.motivo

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
        if nome not in ("conferir_resultado", "agenda_do_dia", "unidades_abertas", "melhor_clinica_e_rota",
                        "horarios_livres"):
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
        origem_pt, _ = self._origem_de(a)
        limite = encaminhamento.limite_para(a.servico, a.prioridade)
        tiros = self._tiroteios_recentes()  # uma busca por chamada, na cidade inteira
        opcoes, descartadas, com_rota, origens = [], [], False, set()
        for v in self._abertas(a.servico, perto=origem_pt, limite=MAX_CANDIDATAS + 1):
            if v.id == self.u.id and (self.excluir_propria or self.nivel in ("alto", "critico")):
                continue
            dist = round(guarda.distancia_m(origem_pt[0], origem_pt[1], v.lat, v.lon))
            escolha = self._escolha(a, v, tiros, self._rota(origem_pt, v), com_rota=True)
            descartadas += [{"unidade_id": v.id, "nome": v.nome, "motivo": m} for m in escolha.descartadas]
            if not escolha.permitida:
                if not escolha.descartadas:
                    descartadas.append({"unidade_id": v.id, "nome": v.nome, "motivo": escolha.motivo})
                continue
            rota = escolha.opcao
            item: dict[str, Any] = {"unidade_id": v.id, "nome": v.nome,
                                    "nome_para_o_paciente": nome_para_paciente(v), "distancia_m": dist}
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
        saida: dict[str, Any] = {
            "atendimento_id": a.id, "servico": a.servico, "opcoes": opcoes[:3], "rota_disponivel": com_rota,
            "nota": nota, "descartadas": descartadas,
            "limite_do_paciente": {"perfil": limite.perfil, "max_min": limite.max_min,
                                   "max_caminhada_m": limite.max_caminhada_m,
                                   "so_com_rota_de_onibus": limite.exige_rota},
        }
        if descartadas:
            saida["nota_descartadas"] = ("Os motivos das descartadas são para o gerente (resumo e pedir_humano). "
                                         "O aviso ao paciente não fala do caminho além de como chegar.")
        if not opcoes:
            saida["proximo_passo"] = self.sem_destino
        return (saida, origem_dado)

    def _horario(self, h: Horario) -> dict[str, Any]:
        return {"id": h.id, "inicio": self._local(h.inicio)}

    def _t_horarios_livres(self, atendimento_id: str, quantos: int):
        a = self._atendimento(atendimento_id)
        _limitar(quantos, 1, 6, "quantos")
        livres = self.p.horarios_livres(self.u.id, a.servico, self.p.agora(), quantos)
        self.horarios_vistos |= {h.id for h in livres}
        return ({"atendimento_id": a.id, "servico": a.servico, "unidade": self.u.nome, "origem": "sintetico",
                 "horarios": [self._horario(h) for h in livres],
                 "nota": "Agenda fictícia. Lista vazia: não há horário livre nos próximos dias; "
                         "encaminhe a outra unidade ou use pedir_humano."}, "sintetico")

    def _validar_texto(self, texto: str) -> None:
        if _CAMINHO_SEGURO.search(texto):
            raise ErroFerramenta("O aviso não pode afirmar que o caminho é seguro ou sem risco. "
                                 "Informe a unidade e como chegar, sem garantir segurança.")
        if _NUMERO_LONGO.search(texto):
            raise ErroFerramenta("O aviso não leva telefone, documento nem outro dado pessoal.")

    def _pode_ofertar(self, a: Atendimento) -> None:
        """Freio: só com decisão valendo, de nível médio para cima, e para quem o nível afeta."""
        if self.decisao.get("status") != "vigente":
            raise ErroFerramenta("A decisão desta unidade ainda não está valendo; nada pode ser remarcado.")
        if self.nivel == "baixo":
            raise ErroFerramenta("Em nível baixo a unidade funciona normalmente; não há o que remarcar.")
        if a.id not in {x.id for x in self._afetados()}:
            raise ErroFerramenta(
                f"O atendimento '{a.id}' ({a.tipo}) não é afetado pelo nível {self.nivel}: "
                "em nível médio a unidade atende e só as visitas domiciliares param.")

    def _t_oferecer_remarcacao(self, atendimento_id: str, horario_ids: list[str], texto_aviso: str):
        a = self._atendimento(atendimento_id)
        self._pode_ofertar(a)
        if not 1 <= len(horario_ids) <= 4 or len(set(horario_ids)) != len(horario_ids):
            raise ErroFerramenta("Ofereça de 1 a 4 horários diferentes.")
        # Freio: só horário que a agenda devolveu nesta execução.
        fora = [h for h in horario_ids if h not in self.horarios_vistos]
        if fora:
            raise ErroFerramenta(f"Estes horários não vieram de horarios_livres nesta execução: {fora}. "
                                 "Consulte horarios_livres e use os ids devolvidos.")
        # Freio: uma oferta aberta por atendimento.
        if any(o["status"] in ("aberta", "respondida") and o["id"] != self._oferta_em_troca()
               for o in self.p.ofertas_do_atendimento(a.id)):
            raise ErroFerramenta(f"O atendimento '{a.id}' já tem uma oferta de remarcação esperando resposta.")
        texto = texto_aviso.strip()
        if texto.count(MARCADOR_LINK) != 1:
            raise ErroFerramenta(f"O texto precisa conter o marcador {MARCADOR_LINK} uma vez, onde o link entra.")
        sem_link = texto.replace(MARCADOR_LINK, "").strip()
        if len(sem_link) < 20:
            raise ErroFerramenta("Texto curto demais: diga o que aconteceu e peça para abrir o link.")
        if len(sem_link) > MAX_TEXTO_OFERTA:
            raise ErroFerramenta(
                f"O texto tem {len(sem_link)} caracteres sem o link; o limite é {MAX_TEXTO_OFERTA}, para o SMS "
                f"caber em {LIMITE_SMS} com o link. Encurte (por exemplo, 'CF' em vez de 'Clínica da Família').")
        self._validar_texto(texto)
        oferta = self.p.criar_oferta(a.id, self.execucao_id, list(horario_ids),
                                     self.p.agora() + timedelta(hours=VALIDADE_OFERTA_H),
                                     decisao_id=self.decisao.get("id"))
        aviso_id = self.p.salvar_aviso({
            "execucao_id": self.execucao_id, "decisao_id": self.decisao.get("id"), "unidade_id": self.u.id,
            "publico": "paciente", "atendimento_id": a.id, "unidade_destino_id": None,
            "texto": texto.replace(MARCADOR_LINK, oferta["url"]),
            "oferta_id": oferta["oferta_id"], "link": oferta["url"], "criado_em": self.p.agora(),
        })
        self._ao_ofertar(oferta["oferta_id"])
        return ({"oferta_id": oferta["oferta_id"], "aviso_id": aviso_id, "situacao": "na caixa de saída",
                 "validade_h": VALIDADE_OFERTA_H,
                 "nota": "A resposta do paciente chega depois, numa nova execução. Não espere por ela."}, None)

    def _oferta_em_troca(self) -> str | None:
        """Na fase de resposta: a oferta respondida que uma nova oferta pode substituir."""
        return None

    def _ao_ofertar(self, oferta_id: str) -> None:
        """Gancho para a fase de resposta."""

    def _t_agendar_reavaliacao(self, em_minutos: int):
        _limitar(em_minutos, 15, 720, "em_minutos")
        quando = self.p.agora() + timedelta(minutes=em_minutos)
        self.p.agendar_reavaliacao(self.u.id, quando, self.execucao_id)
        self.reavaliar_em = quando.isoformat()
        return ({"reavaliar_em": self._local(quando)}, None)

    def _t_redigir_aviso(self, publico: str, atendimento_id: str, unidade_destino_id: str, texto: str):
        if self.exige_vigente and self.decisao.get("status") != "vigente":
            raise ErroFerramenta("A decisão ainda não está valendo; nenhum aviso pode ser gravado.")
        if publico not in ("equipe", "coordenacao", "paciente"):
            raise ErroFerramenta("publico deve ser 'equipe', 'coordenacao' ou 'paciente'.")
        if len(texto.strip()) < 20:
            raise ErroFerramenta("Texto curto demais para um aviso.")
        self._validar_texto(texto)
        if publico == "paciente":
            a = self._atendimento(atendimento_id)
            if unidade_destino_id:
                destino = self.p.obter_unidade(unidade_destino_id)
                if destino is None:
                    raise ErroFerramenta(f"Unidade de destino '{unidade_destino_id}' não existe.")
                motivo = self._motivo_destino(a, destino)
                if motivo:
                    raise ErroFerramenta(f"{destino.nome} não pode receber este paciente: {motivo}. "
                                         "Escolha outra com melhor_clinica_e_rota; se nenhuma servir, "
                                         + self.sem_destino.split(": ", 1)[1])
                if texto.count(MARCADOR_MAPA) != 1:
                    raise ErroFerramenta(
                        f"Aviso de encaminhamento leva o marcador {MARCADOR_MAPA} uma vez, onde entra o link do "
                        f"Google Maps da unidade de destino ({nome_para_paciente(destino)}).")
                texto = texto.replace(MARCADOR_MAPA, link_do_mapa(destino))
            elif MARCADOR_MAPA in texto:
                raise ErroFerramenta(f"O marcador {MARCADOR_MAPA} só vale quando há unidade_destino_id.")
        else:
            if atendimento_id or unidade_destino_id:
                raise ErroFerramenta("Aviso à equipe ou à coordenação não leva atendimento nem unidade de destino.")
            if MARCADOR_MAPA in texto:
                raise ErroFerramenta(f"O marcador {MARCADOR_MAPA} só vale no aviso de encaminhamento ao paciente.")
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
            if a.id in avisados or self.p.ofertas_do_atendimento(a.id):
                continue  # encaminhado com aviso, ou com oferta de remarcação (desta execução ou de outra)
            falhas.append(f"Atendimento {a.id} ({a.servico}, {a.hora}, prioridade {a.prioridade}) "
                          "está afetado e não recebeu oferta de remarcação nem aviso de encaminhamento.")
        for aid, av in avisados.items():
            destino_id = av.get("unidade_destino_id")
            if destino_id and aid in agenda:
                destino = self.p.obter_unidade(destino_id)
                motivo = self._motivo_destino(agenda[aid], destino) if destino else "não existe"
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
