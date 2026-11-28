/**
 * Traduz cada passo do agente (ferramenta, entrada e saída em JSON) numa frase que o gerente lê.
 * Nada aqui inventa dado: a frase sai da entrada e da saída do próprio passo. Quando a saída não
 * pode ser lida, a frase diz só o que foi feito.
 */
import type { Passo } from './api'
import { horaLiteral, NIVEL_ROTULO, nomeCurto } from './util'

export interface Frase {
  /** O que o agente fez e o que encontrou. */
  texto: string
  /** Complemento: a fonte, um trecho, o próximo efeito. */
  detalhe?: string
  /** Símbolo da linha. */
  icone: string
}

type J = Record<string, unknown>

function ler(saida: string): J | null {
  try {
    const d = JSON.parse(saida) as unknown
    return d && typeof d === 'object' ? (d as J) : null
  } catch {
    return null
  }
}

const lista = (v: unknown): J[] => (Array.isArray(v) ? (v as J[]) : [])
const txt = (v: unknown): string => (typeof v === 'string' ? v : typeof v === 'number' ? String(v) : '')
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const plural = (n: number, um: string, varios: string) => `${n} ${n === 1 ? um : varios}`
const nivel = (v: unknown) => (NIVEL_ROTULO as Record<string, string>)[txt(v)]?.toLowerCase() ?? txt(v)

function distancia(m: number | null): string {
  if (m === null) return ''
  return m >= 1000 ? `${(m / 1000).toFixed(1).replace('.', ',')} km` : `${Math.round(m)} m`
}

function horas(h: unknown): string {
  const n = num(h)
  return n === null ? '' : n === 1 ? ' na última hora' : ` nas últimas ${n} horas`
}

const PUBLICO: Record<string, string> = { equipe: 'a equipe', coordenacao: 'a coordenação', paciente: 'o paciente' }

/** A frase de um passo. `nomeDe` resolve o id de uma unidade no nome que a tela mostra. */
export function frasePasso(p: Pick<Passo, 'ferramenta' | 'entrada' | 'saida' | 'erro'>, nomeDe: (id: string) => string | undefined = () => undefined): Frase {
  const e = p.entrada ?? {}
  const s = ler(p.saida)
  const unidade = (id: unknown) => {
    const nome = nomeDe(txt(id))
    return nome ? nomeCurto(nome) : ''
  }
  if (p.erro) {
    return {
      icone: '!',
      texto: `O sistema recusou um passo do agente (${ROTULO_FERRAMENTA[p.ferramenta] ?? p.ferramenta}).`,
      detalhe: txt(s?.erro) || p.saida.slice(0, 220),
    }
  }
  switch (p.ferramenta) {
    case 'buscar_tiroteios': {
      const raio = distancia(num(e.raio_m))
      const onde = `${raio ? ` a até ${raio}` : ''}${horas(e.horas_atras)}`
      const itens = lista(s?.tiroteios)
      if (!s) return { icone: '◎', texto: `Procurei tiroteios${onde}.` }
      if (itens.length === 0) return { icone: '◎', texto: `Procurei tiroteios${onde}: nenhum registrado.` }
      const perto = itens.map((t) => num(t.distancia_m)).filter((d): d is number => d !== null).sort((a, b) => a - b)[0]
      const ultimo = itens.map((t) => txt(t.quando)).sort().at(-1)
      return {
        icone: '◎',
        texto: `Procurei tiroteios${onde}: ${plural(itens.length, 'registro', 'registros')}.`,
        detalhe: [perto !== undefined ? `O mais próximo a ${distancia(perto)} da unidade` : '', ultimo ? `o mais recente às ${horaLiteral(ultimo)}` : '']
          .filter(Boolean)
          .join(', '),
      }
    }
    case 'buscar_unidades': {
      const itens = lista(s?.unidades)
      const raio = distancia(num(e.raio_m))
      if (!s) return { icone: '⌂', texto: 'Olhei as unidades vizinhas.' }
      const escopo = itens.filter((u) => u.no_escopo !== false).length
      return {
        icone: '⌂',
        texto: `Olhei as unidades vizinhas${raio ? ` a até ${raio}` : ''}: ${plural(itens.length, 'unidade', 'unidades')}.`,
        detalhe: escopo < itens.length ? `${escopo} de atenção primária entram na avaliação` : undefined,
      }
    }
    case 'ler_relatos': {
      const itens = lista(s?.relatos)
      if (!s) return { icone: '✎', texto: 'Li os relatos da equipe.' }
      if (itens.length === 0) return { icone: '✎', texto: `Li os relatos da equipe${horas(e.horas_atras)}: nenhum.` }
      const r = itens[itens.length - 1]
      const trecho = txt(r.texto)
      return {
        icone: '✎',
        texto: `Li os relatos da equipe${horas(e.horas_atras)}: ${plural(itens.length, 'relato', 'relatos')}.`,
        detalhe: `“${trecho.length > 110 ? trecho.slice(0, 110) + '…' : trecho}”${txt(r.quando) ? ` · ${horaLiteral(txt(r.quando))}` : ''}`,
      }
    }
    case 'localizar': {
      const lugar = txt(e.descricao_do_lugar)
      if (!s) return { icone: '⌖', texto: `Procurei no mapa o lugar citado${lugar ? `: “${lugar}”` : ''}.` }
      if (s.encontrado === false) return { icone: '⌖', texto: `Procurei no mapa “${lugar}” e não encontrei.`, detalhe: 'Vou precisar perguntar onde foi' }
      return {
        icone: '⌖',
        texto: `Localizei “${lugar}” a ${distancia(num(s.distancia_da_unidade_m))} da unidade.`,
        detalhe: s.ambiguo ? 'Há mais de um lugar com esse nome; confirmo com você' : undefined,
      }
    }
    case 'checar_regra': {
      if (!s) return { icone: '§', texto: `Conferi o nível ${nivel(e.nivel_proposto)} com a regra.` }
      const concorda = s.concorda === true
      return {
        icone: '§',
        texto: concorda
          ? `Conferi com a regra: ela também indica nível ${nivel(s.nivel_regra)}.`
          : `Conferi com a regra: ela indica ${nivel(s.nivel_regra)} e eu ia propor ${nivel(s.nivel_proposto)}.`,
        detalhe: txt(s.regra) || undefined,
      }
    }
    case 'registrar_decisao': {
      const quem = unidade(e.unidade_id)
      const pendente = txt(s?.status) === 'pendente_aprovacao'
      return {
        icone: '✓',
        texto: `Propus nível ${nivel(e.nivel)}${quem ? ` para ${quem}` : ''}${pendente ? ' e espero a sua aprovação.' : s ? ', valendo a partir de agora.' : '.'}`,
        detalhe: txt(e.justificativa).slice(0, 200) || undefined,
      }
    }
    case 'pedir_humano':
      return { icone: '?', texto: `Preciso da sua resposta: ${txt(e.pergunta)}`, detalhe: txt(e.motivo) || undefined }
    case 'agenda_do_dia': {
      const itens = lista(s?.atendimentos)
      if (!s) return { icone: '☰', texto: 'Abri a agenda do dia da unidade.' }
      const afetados = itens.filter((a) => a.afetado_pelo_nivel_atual === true).length
      return {
        icone: '☰',
        texto: `Abri a agenda do dia: ${plural(itens.length, 'atendimento', 'atendimentos')}, ${afetados} ${afetados === 1 ? 'afetado' : 'afetados'} pelo nível atual.`,
        detalhe: txt(s.origem) === 'sintetico' ? 'Agenda fictícia' : undefined,
      }
    }
    case 'unidades_abertas': {
      const itens = lista(s?.unidades ?? s?.abertas)
      const servico = txt(e.servico)
      return { icone: '⌂', texto: `Vi quais unidades abertas fazem ${servico || 'o serviço'}${s ? `: ${itens.length}.` : '.'}` }
    }
    case 'melhor_clinica_e_rota': {
      const o = lista(s?.opcoes)[0]
      if (!s) return { icone: '→', texto: `Busquei outra unidade para o atendimento ${txt(e.atendimento_id)}.` }
      if (!o) return { icone: '→', texto: `Busquei outra unidade para ${txt(s.servico) || 'o atendimento'}: nenhuma aberta com esse serviço.` }
      const min = num(o.duracao_min)
      return {
        icone: '→',
        texto: `Melhor unidade para ${txt(s.servico) || 'o atendimento'}: ${nomeCurto(txt(o.nome_para_o_paciente) || txt(o.nome))}${min !== null ? `, a cerca de ${min} min` : ''}.`,
        detalhe: [txt(o.rota), 'tempo estimado pelo horário programado das linhas'].filter(Boolean).join(' · '),
      }
    }
    case 'horarios_livres': {
      const itens = lista(s?.horarios)
      if (!s) return { icone: '◷', texto: 'Consultei os horários livres para remarcar.' }
      if (itens.length === 0) return { icone: '◷', texto: 'Consultei a agenda para remarcar: sem horário livre nos próximos dias.' }
      const primeiro = txt(itens[0].inicio)
      return {
        icone: '◷',
        texto: `Consultei a agenda para remarcar${txt(s.servico) ? ` ${txt(s.servico)}` : ''}: ${plural(itens.length, 'horário livre', 'horários livres')}.`,
        detalhe: primeiro ? `O primeiro é ${primeiro.slice(8, 10)}/${primeiro.slice(5, 7)} às ${horaLiteral(primeiro)}` : undefined,
      }
    }
    case 'oferecer_remarcacao': {
      const n = Array.isArray(e.horario_ids) ? e.horario_ids.length : 0
      return {
        icone: '✉',
        texto: `Preparei a oferta de remarcação do atendimento ${txt(e.atendimento_id)}${n ? `, com ${plural(n, 'horário', 'horários')} para o paciente escolher` : ''}.`,
        detalhe: txt(e.texto_aviso).slice(0, 200) || undefined,
      }
    }
    case 'agendar_reavaliacao': {
      const min = num(e.em_minutos)
      return { icone: '↻', texto: `Marquei para reavaliar a unidade${min !== null ? ` daqui a ${min} minutos` : ''}.` }
    }
    case 'redigir_aviso': {
      const destino = unidade(e.unidade_destino_id)
      return {
        icone: '✉',
        texto: `Escrevi o aviso para ${PUBLICO[txt(e.publico)] ?? txt(e.publico)}${destino ? `, encaminhando a ${destino}` : ''}.`,
        detalhe: txt(e.texto).slice(0, 200) || undefined,
      }
    }
    case 'conferir_resultado': {
      if (!s) return { icone: '✓', texto: 'Conferi se ninguém ficou sem resposta.' }
      const falhas = lista(s.falhas).length || (Array.isArray(s.falhas) ? s.falhas.length : 0)
      return s.ok === true
        ? { icone: '✓', texto: 'Conferi o resultado: todos os afetados têm oferta ou encaminhamento e os avisos estão prontos.' }
        : {
            icone: '!',
            texto: `Conferi o resultado e ainda ${falhas === 1 ? 'falta 1 item' : `faltam ${falhas} itens`}. Vou resolver antes de terminar.`,
            detalhe: Array.isArray(s.falhas) ? txt(s.falhas[0]) : undefined,
          }
    }
    case 'confirmar_remarcacao':
      return { icone: '✓', texto: 'Confirmei a remarcação que o paciente escolheu.' }
    default:
      return { icone: '·', texto: `${ROTULO_FERRAMENTA[p.ferramenta] ?? p.ferramenta.replaceAll('_', ' ')}.` }
  }
}

const ROTULO_FERRAMENTA: Record<string, string> = {
  buscar_tiroteios: 'buscar tiroteios',
  buscar_unidades: 'olhar unidades vizinhas',
  ler_relatos: 'ler relatos',
  localizar: 'localizar no mapa',
  checar_regra: 'conferir a regra',
  registrar_decisao: 'registrar a decisão',
  pedir_humano: 'perguntar ao gerente',
  agenda_do_dia: 'abrir a agenda',
  unidades_abertas: 'ver unidades abertas',
  melhor_clinica_e_rota: 'buscar outra unidade',
  horarios_livres: 'consultar horários',
  oferecer_remarcacao: 'oferecer remarcação',
  agendar_reavaliacao: 'agendar reavaliação',
  redigir_aviso: 'escrever aviso',
  conferir_resultado: 'conferir o resultado',
}

/** O que o agente está fazendo agora, enquanto o próximo passo não chega. */
export function fraseDeEspera(status: string, nPassos: number): string {
  if (status === 'aguardando_humano') return 'Parei e espero a sua resposta para continuar.'
  if (status === 'rodando') return nPassos === 0 ? 'Começando: lendo o que chegou…' : 'Pensando no próximo passo…'
  return ''
}
