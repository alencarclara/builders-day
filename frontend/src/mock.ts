/*
 * Backend de exemplo em memória, com os formatos de src/api.ts (e de backend/app/contratos.py).
 * Serve enquanto as rotas da seção 2.5 não existem. Tudo aqui é `origem: "sintetico"`:
 * unidades reais do CNES, mas tiroteios, decisões, pacientes e agenda são fictícios.
 */
import type {
  Aviso,
  Decisao,
  DecisaoDetalhe,
  Evento,
  EventoStream,
  LinhaPlacar,
  Nivel,
  Painel,
  PainelUnidade,
  Passo,
  Pendencia,
  Placar,
  Saude,
  StatusExecucao,
  Tiroteio,
} from './api'

interface UnidadeMock {
  id: string
  nome: string
  lat: number
  lon: number
  hora_abertura: string
  servicos: string[]
}

const SERVICOS = ['consulta', 'pre-natal', 'vacina', 'curativo']

// Unidades públicas do CNES (Clínicas da Família e CMS da AP 3.1 e 3.2).
export const UNIDADES_MOCK: UnidadeMock[] = [
  ['9075143', 'CF Klebel de Oliveira Rocha', -22.850621, -43.273369],
  ['6664075', 'CF Felippe Cardoso', -22.84261, -43.27896],
  ['6524486', 'CF Rodrigo Y Aguilar Roig', -22.86042, -43.26795],
  ['9107835', 'CF Valter Felisbino de Souza', -22.85454, -43.264916],
  ['3784975', 'CF Zilda Arns', -22.863626, -43.268535],
  ['9391983', 'CMS José Paranhos Fontenelle', -22.84128, -43.26928],
  ['6664164', 'CMS São Godofredo', -22.836944, -43.277778],
  ['6914152', 'CF Bibi Vogel', -22.865344, -43.291327],
  ['5179726', 'CF Aloysio Augusto Novis', -22.837657, -43.290104],
  ['6926797', 'CMS Rodolpho Rocco', -22.872435, -43.275225],
  ['6919626', 'CF Sérgio Nicolau Amin', -22.877618, -43.27519],
  ['6820018', 'CF Barbara Starfield', -22.877967, -43.268802],
].map(([id, nome, lat, lon]) => ({
  id: id as string,
  nome: nome as string,
  lat: lat as number,
  lon: lon as number,
  hora_abertura: '07:00',
  servicos: SERVICOS,
}))

const GABARITO: Record<string, Nivel> = {
  '6524486': 'alto',
  '9075143': 'alto',
  '5179726': 'alto',
  '6664075': 'alto',
  '9107835': 'medio',
  '3784975': 'medio',
}

const MODELO = 'anthropic/claude-opus-5.5'

interface Execucao {
  id: string
  unidade_id: string
  status: StatusExecucao
  resumo: string
  passos: Passo[]
  ouvintes: Set<(e: EventoStream) => void>
  /** pedir_humano: o que a execução faz quando o gerente responde */
  retomar?: (resposta: string) => void
}

interface DecisaoInterna extends Decisao {
  eventos: Evento[]
}

const espera = (ms: number) => new Promise<void>((r) => setTimeout(r, ms))

export class MockBackend {
  private seq = 0
  private decisoes: DecisaoInterna[] = []
  private avisosLista: Aviso[] = []
  private pendenciasLista: Pendencia[] = []
  private execucoes = new Map<string, Execucao>()
  private tiroteios: Tiroteio[]
  private replay: { status: Placar['status']; inicio: number | null; executado_em: string | null } = {
    status: 'nunca_rodou',
    inicio: null,
    executado_em: null,
  }
  private fim = new Map<string, Promise<void>>()

  /** atraso entre passos do agente (ms); 0 nos testes */
  private atraso: number

  constructor(atraso = 650) {
    this.atraso = atraso
    const hoje = new Date()
    const em = (h: number, m: number) => {
      const d = new Date(hoje)
      d.setHours(h, m, 0, 0)
      return d.toISOString()
    }
    this.tiroteios = [
      { id: 'tir-1', quando: em(5, 40), lat: -22.8571, lon: -43.2702, acao_policial: true, vitimas: 0, origem: 'sintetico' },
      { id: 'tir-2', quando: em(6, 5), lat: -22.8492, lon: -43.2768, acao_policial: false, vitimas: 0, origem: 'sintetico' },
      { id: 'tir-3', quando: em(6, 20), lat: -22.8409, lon: -43.2821, acao_policial: true, vitimas: 1, origem: 'sintetico' },
    ]
    this.semear(em)
  }

  private id(prefixo: string) {
    this.seq += 1
    return `mock-${prefixo}-${this.seq}`
  }

  private unidade(id: string) {
    return UNIDADES_MOCK.find((u) => u.id === id)
  }

  /* -------------------------------------------------------- estado inicial */

  private semear(em: (h: number, m: number) => string) {
    // uma decisão alta esperando o gerente, uma média vigente e uma pergunta do agente
    const exA = this.novaExecucao('6524486', 'concluida')
    this.decisoes.push(
      this.montarDecisao(exA.id, '6524486', 'alto', 'alto', 'pendente_aprovacao', {
        justificativa:
          'Tiroteio com ação policial a 410 m às 05:40 e outro a 680 m às 06:05, antes da abertura das 07:00. A equipe ainda não relatou nada.',
        acoes: ['Adiar a abertura para as 10:00', 'Suspender as visitas domiciliares da manhã'],
        motivo_pendencia: 'nível alto ou crítico',
        ids_tiroteios: ['tir-1', 'tir-2'],
        criada_em: em(6, 22),
      }),
    )
    exA.passos = this.roteiroA('6524486', 'alto', 'pendente_aprovacao').map((p, i) => ({ ...p, ordem: i + 1 }))

    const exM = this.novaExecucao('9107835', 'concluida')
    const dm = this.montarDecisao(exM.id, '9107835', 'medio', 'medio', 'vigente', {
      justificativa: 'Tiroteio a 820 m nas últimas 6 horas. Atendimento na unidade segue; visitas da microárea 3 suspensas.',
      acoes: ['Suspender visitas domiciliares na microárea 3', 'Reavaliar às 09:00'],
      ids_tiroteios: ['tir-1'],
      criada_em: em(6, 25),
    })
    dm.eventos.push({ status: 'vigente', nivel: null, gerente: '', motivo: 'médio: o agente executa sozinho', criado_em: em(6, 25) })
    this.decisoes.push(dm)
    this.avisosLista.push(
      this.montarAviso(exM.id, dm, 'equipe', {
        texto: 'Equipe: visitas da microárea 3 suspensas hoje pela manhã. Atendimento na unidade normal. Nova avaliação às 09:00.',
        criado_em: em(6, 27),
      }),
      this.montarAviso(exM.id, dm, 'paciente', {
        paciente: 'Paciente 12',
        servico: 'curativo',
        hora: '08:30',
        atendimento_id: 'mock-at-12',
        unidade_destino_id: '9107835',
        texto:
          'Olá. A visita de hoje às 08:30 foi trocada por atendimento na CF Valter Felisbino de Souza, que está aberta. Se puder, venha até as 11:00. Em caso de dúvida, fale com a sua equipe.',
        rota: { duracao_min: 18, resumo: 'A pé até o ponto, linha 292 por 4 paradas, desça em frente à unidade.', origem: 'sintetico' },
        criado_em: em(6, 28),
      }),
    )

    const exP = this.novaExecucao('3784975', 'aguardando_humano')
    this.pendenciasLista.push({
      id: this.id('pend'),
      execucao_id: exP.id,
      unidade_id: '3784975',
      unidade_nome: 'CF Zilda Arns',
      motivo: 'local do relato ambíguo',
      pergunta:
        'O relato diz "barulho de tiro perto da escola". Há duas escolas a menos de 600 m da unidade. É a que fica na mesma rua da clínica?',
      criada_em: em(6, 30),
      resposta: null,
      gerente: null,
    })
    exP.retomar = (resposta) => void this.rodarFaseA(exP, /sim|mesma/i.test(resposta) ? 'alto' : 'medio', 0)
  }

  private novaExecucao(unidade_id: string, status: StatusExecucao): Execucao {
    const ex: Execucao = { id: this.id('exec'), unidade_id, status, resumo: '', passos: [], ouvintes: new Set() }
    this.execucoes.set(ex.id, ex)
    return ex
  }

  private montarDecisao(
    execucao_id: string,
    unidade_id: string,
    nivel_agente: Nivel,
    nivel_regra: Nivel,
    status: Decisao['status'],
    extra: Partial<Decisao>,
  ): DecisaoInterna {
    return {
      id: this.id('dec'),
      execucao_id,
      unidade_id,
      unidade_nome: this.unidade(unidade_id)?.nome,
      nivel_agente,
      nivel_regra,
      regra_id: `R-${nivel_regra}`,
      nivel: nivel_agente,
      status,
      diverge_da_regra: nivel_agente !== nivel_regra,
      divergencia_da_regra: '',
      acoes: [],
      justificativa: '',
      ids_tiroteios: [],
      ids_relatos: [],
      reavaliar_em: null,
      criada_em: new Date().toISOString(),
      modelo: MODELO,
      origem_dados: 'sintetico',
      eventos: [],
      ...extra,
    }
  }

  private montarAviso(execucao_id: string, d: Decisao, publico: Aviso['publico'], extra: Partial<Aviso>): Aviso {
    const destino = extra.unidade_destino_id ? this.unidade(extra.unidade_destino_id) : undefined
    return {
      id: this.id('av'),
      execucao_id,
      decisao_id: d.id,
      unidade_id: d.unidade_id,
      unidade_nome: this.unidade(d.unidade_id)?.nome,
      publico,
      unidade_destino_nome: destino?.nome,
      texto: '',
      envio: 'caixa_de_saida',
      criado_em: new Date().toISOString(),
      ...extra,
    }
  }

  /* -------------------------------------------------------- roteiro do agente */

  private passo(fase: 'A' | 'B', ferramenta: string, entrada: Record<string, unknown>, saida: string, origem: string | null = null, erro = false): Passo {
    return { ordem: 0, fase, ferramenta, entrada, saida, duracao_ms: 200 + ((this.seq * 137) % 900), origem, erro, modelo: MODELO }
  }

  private roteiroA(uid: string, nivel: Nivel, status: string): Passo[] {
    return [
      this.passo('A', 'ler_relatos', { unidade_id: uid, desde: 'hoje 00:00' }, '1 relato da equipe', 'sintetico'),
      this.passo('A', 'localizar', { texto: 'rua de trás da unidade' }, 'ponto a 150 m da unidade', 'simulado'),
      this.passo('A', 'buscar_tiroteios', { raio_m: 1500, desde: '-6h' }, '2 tiroteios, o mais perto a 410 m', 'sintetico'),
      this.passo('A', 'buscar_unidades', { raio_m: 1500 }, '4 unidades no raio', 'sintetico'),
      this.passo('A', 'checar_regra', { unidade_id: uid, nivel_proposto: nivel }, `regra indica ${nivel}; concorda`, null),
      this.passo('A', 'registrar_decisao', { unidade_id: uid, nivel }, `decisão ${status}`, null),
    ]
  }

  private roteiroB(uid: string, nivel: Nivel): Passo[] {
    return [
      this.passo('B', 'agenda_do_dia', { unidade_id: uid }, '6 atendimentos, 2 prioritários (fictícios)', 'sintetico'),
      ...(nivel === 'medio' ? [this.passo('B', 'remarcar_visitas', { unidade_id: uid, ids: ['at-3', 'at-4'] }, '2 visitas remarcadas', null)] : []),
      this.passo('B', 'melhor_clinica_e_rota', { servico: 'pre-natal' }, 'CF Klebel de Oliveira Rocha, 22 min de ônibus', 'simulado'),
      this.passo('B', 'redigir_aviso', { publico: 'paciente' }, 'rascunho salvo', null),
      this.passo('B', 'agendar_reavaliacao', { quando: '+2h' }, 'reavaliação agendada', null),
      this.passo('B', 'redigir_aviso', { publico: 'equipe' }, 'rascunho salvo', null),
      this.passo('B', 'redigir_aviso', { publico: 'coordenacao' }, 'rascunho salvo', null),
      this.passo('B', 'conferir_resultado', { }, 'sem falhas', null),
    ]
  }

  private emitir(ex: Execucao, e: EventoStream) {
    if (e.tipo === 'passo') ex.passos.push(e.passo)
    else {
      ex.status = e.status
      ex.resumo = e.resumo ?? ex.resumo
    }
    ex.ouvintes.forEach((f) => f(e))
  }

  private async tocar(ex: Execucao, passos: Passo[]) {
    for (const p of passos) {
      await espera(this.atraso)
      this.emitir(ex, { tipo: 'passo', passo: { ...p, ordem: ex.passos.length + 1 } })
    }
  }

  private async rodarFaseA(ex: Execucao, nivel: Nivel, inicio = 0) {
    this.emitir(ex, { tipo: 'status', status: 'rodando' })
    const status = nivel === 'alto' || nivel === 'critico' ? 'pendente_aprovacao' : 'vigente'
    await this.tocar(ex, this.roteiroA(ex.unidade_id, nivel, status).slice(inicio))
    const d = this.montarDecisao(ex.id, ex.unidade_id, nivel, nivel, status, {
      justificativa:
        nivel === 'baixo'
          ? 'Nenhum tiroteio no raio e relato sem sinal de risco. Funcionamento normal.'
          : `Relato da equipe confirmado por tiroteio a 410 m nas últimas horas. Proposta: nível ${nivel}.`,
      acoes:
        nivel === 'alto' || nivel === 'critico'
          ? ['Adiar a abertura em 2 horas', 'Suspender as visitas domiciliares']
          : nivel === 'medio'
            ? ['Suspender as visitas domiciliares da manhã']
            : [],
      motivo_pendencia: status === 'pendente_aprovacao' ? 'nível alto ou crítico' : '',
      ids_tiroteios: nivel === 'baixo' ? [] : ['tir-1'],
    })
    this.substituirVigente(d)
    this.decisoes.push(d)
    if (status === 'vigente') {
      d.eventos.push({ status: 'vigente', nivel: null, gerente: '', motivo: 'médio: o agente executa sozinho', criado_em: new Date().toISOString() })
      if (nivel !== 'baixo') await this.rodarFaseB(ex, d)
    }
    this.emitir(ex, {
      tipo: 'fim',
      status: 'concluida',
      resumo: status === 'pendente_aprovacao' ? 'Decisão pendente: o gerente precisa aprovar.' : 'Decisão vigente.',
    })
  }

  private async rodarFaseB(ex: Execucao, d: DecisaoInterna) {
    await this.tocar(ex, this.roteiroB(d.unidade_id, d.nivel))
    const destino = UNIDADES_MOCK.find((u) => u.id !== d.unidade_id && !this.decisoes.some((x) => x.unidade_id === u.id && x.status === 'vigente' && x.nivel !== 'baixo'))
    const reav = new Date(Date.now() + 2 * 3600_000)
    const hh = `${String(reav.getHours()).padStart(2, '0')}:${String(reav.getMinutes()).padStart(2, '0')}`
    d.reavaliar_em = reav.toISOString()
    const nome = this.unidade(d.unidade_id)?.nome ?? d.unidade_id
    this.avisosLista.push(
      this.montarAviso(ex.id, d, 'paciente', {
        paciente: `Paciente ${7 + (this.seq % 20)}`,
        servico: 'pre-natal',
        hora: '09:00',
        atendimento_id: this.id('at'),
        unidade_destino_id: destino?.id,
        unidade_destino_nome: destino?.nome,
        texto: `Olá. Sua consulta de pré-natal das 09:00 na ${nome} foi transferida para a ${destino?.nome ?? 'unidade aberta mais próxima'}, que está funcionando hoje. Leve seu cartão. Em caso de dúvida, fale com a sua equipe.`,
        rota: { duracao_min: 22, resumo: 'A pé 300 m até o ponto, linha 634 por 5 paradas, desça a 150 m da unidade.', origem: 'simulado' },
      }),
      this.montarAviso(ex.id, d, 'equipe', {
        texto: `Equipe da ${nome}: nível ${d.nivel} em vigor. ${d.acoes.join('. ')}. Próxima avaliação às ${hh}.`,
      }),
      this.montarAviso(ex.id, d, 'coordenacao', {
        texto: `Coordenação: ${nome} em nível ${d.nivel}. Pacientes da manhã encaminhados. Próxima avaliação às ${hh}.`,
      }),
    )
  }

  private substituirVigente(nova: Decisao) {
    for (const d of this.decisoes)
      if (d.unidade_id === nova.unidade_id && d.status === 'vigente' && d.id !== nova.id && nova.status === 'vigente') d.status = 'substituida'
  }

  private iniciar(unidade_id: string, nivel: Nivel, ambigua: boolean): { execucao_id: string } {
    const ex = this.novaExecucao(unidade_id, 'rodando')
    const corrida = (async () => {
      if (ambigua) {
        await this.tocar(ex, this.roteiroA(unidade_id, nivel, '').slice(0, 2))
        await espera(this.atraso)
        this.emitir(ex, { tipo: 'passo', passo: { ...this.passo('A', 'pedir_humano', { motivo: 'local ambíguo' }, 'pergunta enviada ao gerente'), ordem: ex.passos.length + 1 } })
        this.pendenciasLista.push({
          id: this.id('pend'),
          execucao_id: ex.id,
          unidade_id,
          unidade_nome: this.unidade(unidade_id)?.nome,
          motivo: 'local do relato ambíguo',
          pergunta: 'O relato não diz onde foi. Foi perto da entrada da unidade ou no caminho das visitas?',
          criada_em: new Date().toISOString(),
          resposta: null,
          gerente: null,
        })
        ex.retomar = (resposta) => {
          const corrida2 = this.rodarFaseA(ex, /entrada|unidade|perto/i.test(resposta) ? 'alto' : 'medio', 2)
          this.fim.set(ex.id, corrida2)
        }
        this.emitir(ex, { tipo: 'status', status: 'aguardando_humano', resumo: 'Esperando a resposta do gerente.' })
        return
      }
      await this.rodarFaseA(ex, nivel)
    })()
    this.fim.set(ex.id, corrida)
    return { execucao_id: ex.id }
  }

  /* -------------------------------------------------------- rotas */

  saude(): Saude {
    const agora = new Date()
    return {
      status: 'ok',
      versao: 'mock',
      relogio: { modo: 'real', agora_utc: agora.toISOString(), agora_local: agora.toISOString() },
      servicos: { fogo_cruzado: 'sem_chave', modelo_agente: 'sem_chave' },
    }
  }

  painel(): Painel {
    const unidades: PainelUnidade[] = UNIDADES_MOCK.map((u) => {
      const minhas = this.decisoes.filter((d) => d.unidade_id === u.id)
      const vig = minhas.filter((d) => d.status === 'vigente').at(-1)
      const pend = minhas.filter((d) => d.status === 'pendente_aprovacao').at(-1)
      return {
        ...u,
        nivel: vig?.nivel ?? null,
        status: (pend ?? vig)?.status ?? null,
        decisao_id: (pend ?? vig)?.id ?? null,
        pendente: Boolean(pend),
      }
    })
    const ordem: Record<string, number> = { pendente_aprovacao: 0, revisao_manual: 1, vigente: 2, descartada: 3, substituida: 4 }
    return {
      agora: new Date().toISOString(),
      origem: 'sintetico',
      unidades,
      decisoes: this.decisoes
        .filter((d) => d.status !== 'substituida')
        .sort((a, b) => ordem[a.status] - ordem[b.status] || b.criada_em.localeCompare(a.criada_em))
        .map(({ eventos, ...d }) => ({ ...d, ...ultimoGerente(eventos) })),
      pendencias_abertas: this.pendenciasLista.filter((p) => !p.resposta).length,
      tiroteios: this.tiroteios,
    }
  }

  decisao(id: string): DecisaoDetalhe {
    const d = this.decisoes.find((x) => x.id === id)
    if (!d) throw new Error(`decisão ${id} não existe`)
    return {
      ...d,
      ...ultimoGerente(d.eventos),
      avisos: this.avisosLista.filter((a) => a.decisao_id === id),
      passos: this.execucoes.get(d.execucao_id)?.passos ?? [],
    }
  }

  private achar(id: string) {
    const d = this.decisoes.find((x) => x.id === id)
    if (!d) throw new Error(`decisão ${id} não existe`)
    if (d.status !== 'pendente_aprovacao' && d.status !== 'revisao_manual') throw new Error('Esta decisão já foi resolvida.')
    return d
  }

  private faseB(d: DecisaoInterna): string {
    const ex = this.novaExecucao(d.unidade_id, 'rodando')
    const corrida = (async () => {
      this.emitir(ex, { tipo: 'status', status: 'rodando' })
      await this.rodarFaseB(ex, d)
      this.emitir(ex, { tipo: 'fim', status: 'concluida', resumo: 'Avisos prontos na caixa de saída.' })
    })()
    this.fim.set(ex.id, corrida)
    return ex.id
  }

  aprovar(id: string, gerente: string) {
    const d = this.achar(id)
    d.status = 'vigente'
    d.eventos.push({ status: 'vigente', nivel: null, gerente, motivo: '', criado_em: new Date().toISOString() })
    this.substituirVigente(d)
    return { decisao: { ...d, ...ultimoGerente(d.eventos) }, execucao_id: d.nivel === 'baixo' ? undefined : this.faseB(d) }
  }

  mudar(id: string, nivel: Nivel, motivo: string, gerente: string) {
    if (!motivo.trim()) throw new Error('Mudar o nível exige um motivo.')
    const d = this.achar(id)
    d.status = 'vigente'
    d.nivel = nivel
    d.eventos.push({ status: 'vigente', nivel, gerente, motivo, criado_em: new Date().toISOString() })
    this.substituirVigente(d)
    return { decisao: { ...d, ...ultimoGerente(d.eventos) }, execucao_id: nivel === 'baixo' ? undefined : this.faseB(d) }
  }

  descartar(id: string, motivo: string, gerente: string) {
    const d = this.achar(id)
    d.status = 'descartada'
    d.eventos.push({ status: 'descartada', nivel: null, gerente, motivo, criado_em: new Date().toISOString() })
    return { decisao: { ...d, ...ultimoGerente(d.eventos) } }
  }

  relato(unidade_id: string, texto: string, _autor?: string) {
    if (!this.unidade(unidade_id)) throw new Error(`unidade ${unidade_id} não existe`)
    const t = texto.toLowerCase()
    const ambigua = t.trim().length < 25 && !/rua|esquina|entrada|frente|pra[çc]a/.test(t)
    const grave = /tiro|disparo|confronto|opera[cç][aã]o|baleado/.test(t)
    return this.iniciar(unidade_id, grave ? 'alto' : /barulho|movimenta|tens/.test(t) ? 'medio' : 'baixo', ambigua)
  }

  avaliar(unidade_ids?: string[]) {
    const uid = unidade_ids?.[0] ?? '9075143'
    return this.iniciar(uid, 'medio', false)
  }

  pendencias(): Pendencia[] {
    return this.pendenciasLista.filter((p) => !p.resposta)
  }

  responder(id: string, gerente: string, resposta: string) {
    const p = this.pendenciasLista.find((x) => x.id === id)
    if (!p) throw new Error(`pendência ${id} não existe`)
    if (p.resposta) throw new Error('Esta pergunta já foi respondida.')
    p.resposta = resposta
    p.gerente = gerente
    this.execucoes.get(p.execucao_id)?.retomar?.(resposta)
    return { execucao_id: p.execucao_id }
  }

  avisos(): Aviso[] {
    return [...this.avisosLista].reverse()
  }

  acompanhar(execucao_id: string, onEvento: (e: EventoStream) => void): () => void {
    const ex = this.execucoes.get(execucao_id)
    if (!ex) return () => {}
    // primeiro o que já aconteceu, depois ao vivo
    ex.passos.forEach((p) => onEvento({ tipo: 'passo', passo: p }))
    onEvento({ tipo: ex.status === 'concluida' || ex.status === 'revisao_manual' ? 'fim' : 'status', status: ex.status, resumo: ex.resumo })
    ex.ouvintes.add(onEvento)
    return () => ex.ouvintes.delete(onEvento)
  }

  /** testes: espera a execução terminar ou pausar */
  aguardar(execucao_id: string): Promise<void> {
    return this.fim.get(execucao_id) ?? Promise.resolve()
  }

  /* -------------------------------------------------------- validação */

  replayIniciar() {
    this.replay = { status: 'rodando', inicio: Date.now(), executado_em: null }
    return { status: 'rodando', relogio_simulado: '2025-01-24T05:00:00-03:00' }
  }

  placar(): Placar {
    const r = this.replay
    // relógio simulado: 05:00 a 07:00 de 24/01/2025 em ~6 s
    let minutos = 7 * 60
    if (r.status === 'rodando' && r.inicio !== null) {
      const duracao = this.atraso * 9
      const dec = duracao <= 0 ? 120 : Math.min(120, Math.round(((Date.now() - r.inicio) / duracao) * 120))
      minutos = 5 * 60 + dec
      if (dec >= 120) {
        r.status = 'concluido'
        r.executado_em = new Date().toISOString()
      }
    }
    const relogio = `2025-01-24T${String(Math.floor(minutos / 60)).padStart(2, '0')}:${String(minutos % 60).padStart(2, '0')}:00-03:00`
    const regra: Record<string, Nivel> = { ...GABARITO, '6664075': 'medio', '3784975': 'alto' }
    const agente: Record<string, Nivel> = { ...GABARITO, '3784975': 'alto' }
    const linhas: LinhaPlacar[] = UNIDADES_MOCK.map((u) => {
      const esperado = GABARITO[u.id] ?? 'baixo'
      const rg = regra[u.id] ?? (u.id === '6664164' ? 'medio' : 'baixo')
      const ag = agente[u.id] ?? 'baixo'
      return {
        unidade_id: u.id,
        nome: u.nome,
        esperado,
        regra: rg,
        agente: r.status === 'nunca_rodou' ? null : ag,
        controle: !(u.id in GABARITO),
        acertou_regra: rg === esperado,
        acertou_agente: r.status === 'nunca_rodou' ? null : ag === esperado,
      }
    })
    const citadas = linhas.filter((l) => !l.controle)
    const controle = linhas.filter((l) => l.controle)
    return {
      status: r.status,
      executado_em: r.executado_em,
      relogio_simulado: r.status === 'nunca_rodou' ? null : relogio,
      data: '2025-01-24',
      origem: 'historico',
      fonte_gabarito: 'CNN Brasil, 24/01/2025: quatro Clínicas da Família adiaram a abertura e duas suspenderam visitas.',
      resumo: {
        citadas: citadas.length,
        regra_acertos: citadas.filter((l) => l.acertou_regra).length,
        agente_acertos: citadas.filter((l) => l.acertou_agente).length,
        controle: controle.length,
        controle_regra_baixo: controle.filter((l) => l.regra === 'baixo').length,
        controle_agente_baixo: controle.filter((l) => l.agente === 'baixo').length,
      },
      unidades: linhas,
      erros: linhas.flatMap((l) => [
        ...(!l.acertou_regra ? [{ unidade_id: l.unidade_id, nome: l.nome, quem: 'regra' as const, esperado: l.esperado, obtido: l.regra }] : []),
        ...(l.acertou_agente === false
          ? [{ unidade_id: l.unidade_id, nome: l.nome, quem: 'agente' as const, esperado: l.esperado, obtido: l.agente, comentario: 'O agente pesou o relato da equipe acima do gabarito.' }]
          : []),
      ]),
    }
  }
}

function ultimoGerente(eventos: Evento[]): { gerente?: string; decidida_em?: string } {
  const e = [...eventos].reverse().find((x) => x.gerente)
  return e ? { gerente: e.gerente, decidida_em: e.criado_em } : {}
}
