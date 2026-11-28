/*
 * Camada única entre a tela e o backend (contrato: docs/PLANO.md, seção 2.5).
 *
 * ACORDO COM A PLATAFORMA: campos que o front lê de cada rota.
 * Campo marcado com ? é opcional: a tela funciona sem ele. Os demais são necessários.
 * Datas em ISO 8601 com fuso (o front mostra em America/Sao_Paulo). Todo dado traz `origem`
 * (ao_vivo, cache, historico, sintetico, simulado), como manda a REGRAS seção 1.
 *
 * GET  /saude                      (já existe) {status, versao, relogio: {modo, agora_utc, agora_local}, servicos}
 * GET  /painel?hora_ref=           {agora, origem, unidades: PainelUnidade[], decisoes: Decisao[],
 *                                   pendencias_abertas?: number, tiroteios?: Tiroteio[]}
 *        PainelUnidade: {id, nome, lat, lon, hora_abertura?, servicos?, nivel: Nivel|null,
 *                        status: StatusDecisao|null, decisao_id: string|null, pendente: boolean}
 *          lat/lon são OBRIGATÓRIOS para o mapa (a unidade sem coordenada fica só na lista).
 *          `nivel` é o que vale agora (o do gerente, se ele mudou); `pendente` = há decisão
 *          pendente_aprovacao para a unidade (desenha o anel no mapa).
 *        decisoes: as de hoje que a tela mostra (pendentes, revisão manual, vigentes acima de baixo).
 *        tiroteios: só para a tela do gerente, como evidência. A capa usa só a contagem.
 * GET  /decisoes/{id}              Decisao + {eventos?: Evento[], avisos?: Aviso[], passos?: Passo[]}
 *        Decisao: {id, execucao_id, unidade_id, unidade_nome?, nivel_agente: Nivel|null, nivel_regra,
 *                  regra_id?, nivel: Nivel (o que vale), status, diverge_da_regra, divergencia_da_regra?,
 *                  acoes: string[], justificativa, motivo_pendencia?, ids_tiroteios?: string[],
 *                  ids_relatos?: string[], reavaliar_em?: string|null, criada_em, modelo?, origem_dados?,
 *                  gerente?: string, decidida_em?: string}
 *        Evento: {status, nivel: Nivel|null, gerente, motivo, criado_em}
 * POST /decisoes/{id}/aprovar      {gerente}                    -> {decisao?: Decisao, execucao_id?: string}
 * POST /decisoes/{id}/mudar        {nivel, motivo, gerente}     -> {decisao?: Decisao, execucao_id?: string}
 * POST /decisoes/{id}/descartar    {motivo, gerente}            -> {decisao?: Decisao}
 *        execucao_id = a fase B que começou por causa da aprovação (o front abre a trilha dela).
 *        `gerente` em mudar e descartar é campo extra pedido pelo front (o registro guarda quem decidiu).
 * POST /relatos                    {unidade_id, texto, autor?}  -> {execucao_id}
 * POST /avaliacao/rodar            {unidade_ids?, hora_ref?}    -> {execucao_id}
 * GET  /pendencias                 Pendencia[] (ou {pendencias: Pendencia[]})
 *        Pendencia: {id, execucao_id, unidade_id, unidade_nome?, motivo, pergunta, criada_em,
 *                    resposta?: string|null, gerente?: string|null}
 * POST /pendencias/{id}/responder  {gerente, resposta}          -> {execucao_id?}  (a mesma execução retoma)
 * GET  /avisos                     Aviso[] (ou {avisos: Aviso[]})
 *        Aviso: {id, execucao_id, decisao_id?, unidade_id, unidade_nome?, publico: paciente|equipe|coordenacao,
 *                atendimento_id?, paciente? ("Paciente 12"), servico?, hora?, unidade_destino_id?,
 *                unidade_destino_nome?, rota?: {duracao_min, resumo, origem}, texto,
 *                envio: caixa_de_saida|enviado|nao_enviado, canal?: email|sms, criado_em}
 * GET  /decisoes.csv               arquivo (o front só faz o link)
 * GET  /execucoes/{id}/stream      SSE. Eventos:
 *        event: passo   data: Passo
 *        event: status  data: {status: StatusExecucao, resumo?}
 *        event: fim     data: {status: StatusExecucao, resumo?}   (o front fecha a conexão)
 *        Também aceita mensagens sem nome com {tipo: "passo"|"status"|"fim", ...}.
 *        Passo: {ordem, fase?: "A"|"B", ferramenta, entrada, saida, duracao_ms, origem: string|null,
 *                erro: boolean, modelo?}
 * POST /replay/iniciar             {data: "2025-01-24", velocidade} -> {status, relogio_simulado?}
 * GET  /replay/placar              Placar (abaixo)
 *
 * MODO MOCK: se a rota responde 404/405/501, devolve algo que não é JSON ou a rede falha, a chamada usa o
 * mock em memória (src/mock.ts) e a tela mostra a faixa "dados de exemplo". `?mock=1` força o mock.
 */
import { apiUrl } from './lib/api'
import { MockBackend } from './mock'

export type Nivel = 'baixo' | 'medio' | 'alto' | 'critico'
export type Origem = 'ao_vivo' | 'cache' | 'historico' | 'sintetico' | 'simulado'
export type StatusDecisao = 'vigente' | 'pendente_aprovacao' | 'revisao_manual' | 'substituida' | 'descartada'
export type StatusExecucao = 'rodando' | 'aguardando_humano' | 'concluida' | 'revisao_manual'

export const NIVEIS: Nivel[] = ['baixo', 'medio', 'alto', 'critico']

export interface Saude {
  status: string
  versao: string
  relogio: { modo: string; agora_utc: string; agora_local: string }
  servicos: Record<string, string>
}

export interface Tiroteio {
  id: string
  quando: string
  lat: number
  lon: number
  acao_policial: boolean
  vitimas: number
  origem?: Origem
}

export interface PainelUnidade {
  id: string
  nome: string
  lat?: number
  lon?: number
  hora_abertura?: string
  servicos?: string[]
  nivel: Nivel | null
  status: StatusDecisao | null
  decisao_id: string | null
  pendente: boolean
}

export interface Evento {
  status: StatusDecisao
  nivel: Nivel | null
  gerente: string
  motivo: string
  criado_em: string
}

export interface Passo {
  ordem: number
  fase?: 'A' | 'B'
  ferramenta: string
  entrada: Record<string, unknown>
  saida: string
  duracao_ms: number
  origem: string | null
  erro: boolean
  modelo?: string
}

export interface Rota {
  duracao_min: number
  resumo: string
  origem: string
}

export interface Aviso {
  id: string
  execucao_id: string
  decisao_id?: string | null
  unidade_id: string
  unidade_nome?: string
  publico: 'paciente' | 'equipe' | 'coordenacao'
  atendimento_id?: string | null
  paciente?: string
  servico?: string
  hora?: string
  unidade_destino_id?: string | null
  unidade_destino_nome?: string
  rota?: Rota | null
  texto: string
  envio: string
  canal?: string
  criado_em: string
}

export interface Decisao {
  id: string
  execucao_id: string
  unidade_id: string
  unidade_nome?: string
  nivel_agente: Nivel | null
  nivel_regra: Nivel
  regra_id?: string
  nivel: Nivel
  status: StatusDecisao
  diverge_da_regra: boolean
  divergencia_da_regra?: string
  acoes: string[]
  justificativa: string
  motivo_pendencia?: string
  ids_tiroteios?: string[]
  ids_relatos?: string[]
  reavaliar_em?: string | null
  criada_em: string
  modelo?: string
  origem_dados?: string
  gerente?: string
  decidida_em?: string
}

/** Remarcação oferecida ao paciente por link de uso único (backend: api/remarcacao.py). */
export interface Oferta {
  id: string
  atendimento_id: string
  paciente: string
  servico: string
  status: string // aberta, respondida, concluida, expirada...
  escolha: string | null
  resultado: string | null
  link: string
  horarios: { id: string; inicio: string }[]
  expira_em: string | null
  respondida_em: string | null
  concluida_em: string | null
}

export interface DecisaoDetalhe extends Decisao {
  ofertas?: Oferta[]
  eventos?: Evento[]
  avisos?: Aviso[]
  passos?: Passo[]
}

export interface Painel {
  agora: string
  origem: Origem
  unidades: PainelUnidade[]
  decisoes: Decisao[]
  pendencias_abertas?: number
  tiroteios?: Tiroteio[]
}

export interface Pendencia {
  id: string
  execucao_id: string
  unidade_id: string
  unidade_nome?: string
  motivo: string
  pergunta: string
  criada_em: string
  resposta?: string | null
  gerente?: string | null
}

export interface LinhaPlacar {
  unidade_id: string
  nome: string
  esperado: Nivel
  regra: Nivel
  agente: Nivel | null
  controle: boolean
  acertou_regra: boolean
  acertou_agente: boolean | null
}

export interface Placar {
  status: 'nunca_rodou' | 'rodando' | 'concluido'
  executado_em: string | null
  relogio_simulado: string | null
  data: string
  origem: Origem
  fonte_gabarito: string
  resumo: {
    citadas: number
    regra_acertos: number
    agente_acertos: number
    controle: number
    controle_regra_baixo: number
    controle_agente_baixo: number
  }
  unidades: LinhaPlacar[]
  erros: { unidade_id: string; nome: string; quem: 'regra' | 'agente'; esperado: Nivel; obtido: Nivel | null; comentario?: string }[]
}

/** GET /unidades/{id}/agenda: agenda do dia da clínica, com a remarcação de cada paciente. */
export interface AgendaUnidade {
  unidade_id: string
  nome: string
  nivel?: Nivel
  atendimentos: {
    id: string
    paciente: string
    tipo: string
    servico: string
    hora: string
    prioridade: string
    microarea?: string | null
    situacao: string
    /** perde o atendimento com o nível que vale (médio: visitas; alto e crítico: todos) */
    afetado?: boolean
    /** encaminhado hoje a outra unidade (nome) */
    encaminhado_para?: string | null
    /** o paciente não pôde nenhum horário: o caso foi para a equipe da unidade */
    com_a_equipe?: boolean
    remarcacao: {
      oferta_id: string
      estado: string
      escolha: string | null
      resultado: string | null
      novo_horario: string | null
      link: string | null
    } | null
  }[]
}

/** Uma linha do placar de 24/01/2025 (regra ou agente). */
export interface LinhaReplay {
  unidade_id: string
  nome: string
  controle: boolean
  acao_observada: string
  nivel_esperado: Nivel
  nivel_regra: Nivel
  nivel_agente?: Nivel | null
  acertou: boolean
  erro_niveis: number
  tiroteio_mais_perto_m: number | null
  justificativa?: string
  divergiu_da_regra?: boolean
  motivo_da_divergencia?: string
}

export interface PlacarLado {
  dia: string
  fonte_gabarito: string
  executado_em: string
  citadas_acerto_exato: number
  citadas_ate_um_nivel: number
  citadas_total: number
  controle_em_baixo: number
  controle_total: number
  erros_para_baixo?: number
  sem_resposta?: number
  execucoes?: number
  modelo?: string
  provedor?: string
  prompt_versao?: string
  versao_regra?: string
  limite?: string
  regra_nas_mesmas_unidades?: { citadas_acerto_exato: number; controle_em_baixo: number; erros_para_baixo: number }
  unidades: LinhaReplay[]
}

export interface PlacarReplay {
  rotulo: string
  regra: PlacarLado
  agente: PlacarLado | null
  backtest: { rodando: boolean; iniciado_em: string | null; erro: string }
}

export type EventoStream =
  | { tipo: 'passo'; passo: Passo }
  | { tipo: 'status' | 'fim'; status: StatusExecucao; resumo?: string }

/* ------------------------------------------------------------ mock */

export const mock = new MockBackend()

const rotasEmMock = new Set<string>()
const ouvintes = new Set<(rotas: string[]) => void>()

function forcado(): boolean {
  try {
    return new URLSearchParams(globalThis.location?.search ?? '').get('mock') === '1'
  } catch {
    return false
  }
}

/** Rotas que estão respondendo pelo mock (a tela mostra a faixa "dados de exemplo"). */
export function rotasMock(): string[] {
  return forcado() ? ['todas (?mock=1)'] : [...rotasEmMock]
}

export function aoMudarMock(fn: (rotas: string[]) => void): () => void {
  ouvintes.add(fn)
  return () => ouvintes.delete(fn)
}

function marcarMock(rota: string) {
  if (rotasEmMock.has(rota)) return
  rotasEmMock.add(rota)
  ouvintes.forEach((f) => f(rotasMock()))
}

/** Rota ausente no backend: 404/405, resposta que não é JSON ou rede fora. */
export class RotaAusente extends Error {}

async function chamar<T>(metodo: 'GET' | 'POST', path: string, body?: unknown): Promise<T> {
  let r: Response
  try {
    r = await fetch(
      apiUrl(path),
      metodo === 'GET'
        ? { method: 'GET' }
        : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}) },
    )
  } catch {
    throw new Error(`Sem conexão com o servidor em ${path}`)
  }
  if (r.status === 404 || r.status === 405 || r.status === 501) throw new RotaAusente(path)
  const tipo = r.headers.get('content-type') ?? ''
  if (!r.ok) throw new Error(`${r.status} em ${path}: ${(await r.text()).slice(0, 200)}`)
  if (!tipo.includes('json')) throw new RotaAusente(path)
  return (await r.json()) as T
}

/** Chama a rota real; se ela não existe, responde pelo mock e marca a rota. */
async function comMock<T>(rota: string, metodo: 'GET' | 'POST', path: string, body: unknown, viaMock: () => T | Promise<T>): Promise<T> {
  if (forcado()) return viaMock()
  try {
    return await chamar<T>(metodo, path, body)
  } catch (e) {
    // Uma ação (POST) que falhou nunca vira sucesso de mentira: o erro sobe para a tela.
    if (!(e instanceof RotaAusente) || metodo === 'POST') throw e
    marcarMock(rota)
    return viaMock()
  }
}

function lista<T>(v: unknown, chave: string): T[] {
  if (Array.isArray(v)) return v as T[]
  const dentro = (v as Record<string, unknown> | null)?.[chave]
  return Array.isArray(dentro) ? (dentro as T[]) : []
}

/** Formato do /painel no backend atual: uma linha por unidade, sem a lista de decisões. */
interface PainelLinha {
  unidade_id: string
  nome: string
  nivel: Nivel | null
  decisao_vigente_id: string | null
  aguardando_gerente: { decisao_id: string; nivel: Nivel; status: StatusDecisao } | null
}

/**
 * Aceita os dois formatos do /painel: o do contrato (PLANO 2.5, com `decisoes`) e o atual do backend,
 * que traz só uma linha por unidade. No segundo, busca cada decisão aberta ou vigente em /decisoes/{id}.
 */
async function normalizarPainel(bruto: unknown): Promise<Painel> {
  const b = bruto as Partial<Painel> & { unidades?: unknown[]; relogio?: string; pendencias?: number }
  if (Array.isArray(b.decisoes)) return b as Painel
  const linhas = (b.unidades ?? []) as PainelLinha[]
  const unidades: PainelUnidade[] = linhas.map((u) => ({
    id: u.unidade_id,
    nome: u.nome,
    nivel: u.aguardando_gerente?.nivel ?? u.nivel,
    status: u.aguardando_gerente?.status ?? (u.decisao_vigente_id ? 'vigente' : null),
    decisao_id: u.aguardando_gerente?.decisao_id ?? u.decisao_vigente_id,
    pendente: !!u.aguardando_gerente,
  }))
  const ids = [...new Set(linhas.flatMap((u) => [u.aguardando_gerente?.decisao_id, u.decisao_vigente_id]).filter((x): x is string => !!x))]
  const decisoes = (await Promise.all(ids.map((id) => api.decisao(id).catch(() => null)))).filter((d): d is DecisaoDetalhe => !!d)
  decisoes.sort((x, y) => Number(ehAberta(y)) - Number(ehAberta(x)) || y.criada_em.localeCompare(x.criada_em))
  return { agora: b.agora ?? new Date().toISOString(), origem: (b.origem ?? 'ao_vivo') as Origem, unidades, decisoes, tiroteios: [] }
}

const ehAberta = (d: Decisao) => d.status === 'pendente_aprovacao' || d.status === 'revisao_manual'

/** A trilha que importa depois de aprovar ou mudar é a da fase B. */
function comFaseB<T extends { execucao_id?: string; execucao_fase_b?: string | null }>(r: T): T {
  return { ...r, execucao_id: r.execucao_id ?? r.execucao_fase_b ?? undefined }
}

/** Execuções criadas pelo mock têm prefixo próprio: a trilha delas também vem do mock. */
export const ehExecucaoMock = (id: string) => id.startsWith('mock-')

/* ------------------------------------------------------------ rotas */

export const api = {
  saude: () => comMock<Saude>('/saude', 'GET', '/saude', undefined, () => mock.saude()),

  painel: async (hora_ref?: string): Promise<Painel> => {
    const bruto = await comMock<unknown>('/painel', 'GET', `/painel${hora_ref ? `?hora_ref=${encodeURIComponent(hora_ref)}` : ''}`, undefined, () =>
      mock.painel(),
    )
    return normalizarPainel(bruto)
  },

  decisao: async (id: string): Promise<DecisaoDetalhe> => {
    const d = await comMock<DecisaoDetalhe & { historico?: Evento[] }>('/decisoes/{id}', 'GET', `/decisoes/${encodeURIComponent(id)}`, undefined, () =>
      mock.decisao(id),
    )
    // o backend chama o registro de `historico`; o contrato, de `eventos`
    return { ...d, eventos: d.eventos ?? d.historico ?? [] }
  },

  aprovar: async (id: string, gerente: string) =>
    comFaseB(
      await comMock<{ decisao?: Decisao; execucao_id?: string; execucao_fase_b?: string | null }>(
        '/decisoes/{id}/aprovar',
        'POST',
        `/decisoes/${encodeURIComponent(id)}/aprovar`,
        { gerente },
        () => mock.aprovar(id, gerente),
      ),
    ),

  mudar: async (id: string, nivel: Nivel, motivo: string, gerente: string) =>
    comFaseB(
      await comMock<{ decisao?: Decisao; execucao_id?: string; execucao_fase_b?: string | null }>(
        '/decisoes/{id}/mudar',
        'POST',
        `/decisoes/${encodeURIComponent(id)}/mudar`,
        { nivel, motivo, gerente },
        () => mock.mudar(id, nivel, motivo, gerente),
      ),
    ),

  descartar: (id: string, motivo: string, gerente: string) =>
    comMock<{ decisao?: Decisao; execucao_id?: string }>('/decisoes/{id}/descartar', 'POST', `/decisoes/${encodeURIComponent(id)}/descartar`, { motivo, gerente }, () =>
      mock.descartar(id, motivo, gerente),
    ),

  relato: (unidade_id: string, texto: string, autor?: string) =>
    comMock<{ execucao_id: string }>('/relatos', 'POST', '/relatos', { unidade_id, texto, autor }, () => mock.relato(unidade_id, texto, autor)),

  /** Pedido da gerente: o agente avalia a unidade agora (gatilho "manual"). */
  avaliar: (unidade_id: string, gerente: string, observacao = '') =>
    comMock<{ execucao_id: string }>('/avaliacao/rodar', 'POST', '/avaliacao/rodar', { unidade_id, gerente, observacao }, () =>
      mock.avaliar([unidade_id]),
    ),

  agendaUnidade: (unidade_id: string) => chamar<AgendaUnidade>('GET', `/unidades/${encodeURIComponent(unidade_id)}/agenda`),

  pendencias: async () =>
    lista<Pendencia>(await comMock<unknown>('/pendencias', 'GET', '/pendencias', undefined, () => mock.pendencias()), 'pendencias'),

  responder: (id: string, gerente: string, resposta: string) =>
    comMock<{ execucao_id?: string }>('/pendencias/{id}/responder', 'POST', `/pendencias/${encodeURIComponent(id)}/responder`, { gerente, resposta }, () =>
      mock.responder(id, gerente, resposta),
    ),

  avisos: async () => lista<Aviso>(await comMock<unknown>('/avisos', 'GET', '/avisos', undefined, () => mock.avisos()), 'avisos'),

  /** Placar de 24/01/2025: a regra, o último backtest do agente e o estado do backtest. */
  placarReplay: () => chamar<PlacarReplay>('GET', '/replay/placar'),

  /** Roda o agente de verdade em 24/01/2025 (leva minutos). Acompanhe por placarReplay. */
  rodarBacktest: () => chamar<{ status: string }>('POST', '/replay/backtest'),

  decisoesCsv: () => apiUrl('/decisoes.csv'),
}

/**
 * Trilha do agente ao vivo. Execução do mock: eventos do mock. Real: EventSource em
 * /execucoes/{id}/stream. Devolve a função que fecha a conexão.
 */
export function acompanhar(execucao_id: string, onEvento: (e: EventoStream) => void, onFalha?: (msg: string) => void): () => void {
  if (ehExecucaoMock(execucao_id)) return mock.acompanhar(execucao_id, onEvento)
  const es = new EventSource(apiUrl(`/execucoes/${encodeURIComponent(execucao_id)}/stream`))
  let recebeu = false
  const tratar = (nome: string | null) => (msg: MessageEvent<string>) => {
    recebeu = true
    const ev = interpretarEvento(nome, msg.data)
    if (!ev) return
    onEvento(ev)
    if (ev.tipo === 'fim') es.close()
  }
  es.addEventListener('passo', tratar('passo'))
  es.addEventListener('status', tratar('status'))
  es.addEventListener('fim', tratar('fim'))
  es.onmessage = tratar(null)
  es.onerror = () => {
    if (!recebeu) onFalha?.('A trilha ao vivo não respondeu (rota /execucoes/{id}/stream).')
    if (es.readyState === EventSource.CLOSED || !recebeu) es.close()
  }
  return () => es.close()
}

/** Converte uma mensagem SSE (nomeada ou com campo `tipo`) no evento da tela. */
export function interpretarEvento(nome: string | null, data: string): EventoStream | null {
  let d: Record<string, unknown>
  try {
    d = JSON.parse(data) as Record<string, unknown>
  } catch {
    return null
  }
  const tipo = nome ?? (typeof d.tipo === 'string' ? d.tipo : d.ferramenta ? 'passo' : null)
  if (tipo === 'passo') {
    const p = (d.passo as Passo | undefined) ?? (d as unknown as Passo)
    return { tipo: 'passo', passo: p }
  }
  if (tipo === 'status' || tipo === 'fim') {
    return { tipo, status: d.status as StatusExecucao, resumo: d.resumo as string | undefined }
  }
  return null
}

/* ------------------------------------------------------------ ligação agendada (simulada) */

/**
 * POST /atendimentos/{id}/ligacao-agendada  {hora: "HH:MM"} (Brasília, hoje)
 *        -> 201 {id, codigo, hora: ISO local, status: "agendada", pagina: URL absoluta /l/{codigo}}
 *        Erros: 404, 409 (unidade fora de alto/crítico ou ligação ativa), 422 (hora inválida ou passada), 429.
 * POST /l/{codigo}/cancelar
 * GET  /unidades/{id}/agenda: cada atendimento traz `ligacao_agendada: null | LigacaoAgendada`.
 * Sem Twilio: a página aberta no celular do gerente toca na hora e o agente fala por voz.
 */
export type StatusLigacao = 'agendada' | 'tocando' | 'perdida' | 'atendida' | 'cancelada'

export interface LigacaoAgendada {
  codigo: string
  hora: string
  status: StatusLigacao
  pagina: string
}

export type AtendimentoComLigacao = AgendaUnidade['atendimentos'][number] & { ligacao_agendada?: LigacaoAgendada | null }

export const ROTULO_LIGACAO: Record<StatusLigacao, string> = {
  agendada: 'agendada',
  tocando: 'chamando agora',
  atendida: 'atendida',
  perdida: 'perdida',
  cancelada: 'cancelada',
}

export const ligacaoAtiva = (s: string | null | undefined) => s === 'agendada' || s === 'tocando'

/** O nível vigente (aprovado) da unidade: só alto e crítico liberam a ligação. */
export function nivelVigente(
  unidade_id: string | undefined,
  decisoes: Pick<Decisao, 'unidade_id' | 'status' | 'nivel'>[],
  unidade?: Pick<PainelUnidade, 'nivel' | 'pendente'>,
): Nivel | null {
  if (!unidade_id) return null
  const vigente = decisoes.find((d) => d.unidade_id === unidade_id && d.status === 'vigente')
  if (vigente) return vigente.nivel
  return unidade && !unidade.pendente ? unidade.nivel : null
}

/** Hora padrão do formulário: agora + 2 minutos, no relógio de Brasília. */
export function horaPadraoLigacao(agora: Date = new Date()): string {
  const d = new Date(agora.getTime() + 2 * 60_000)
  const partes = new Intl.DateTimeFormat('en-GB', { timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(d)
  const v = (t: string) => partes.find((p) => p.type === t)?.value ?? '00'
  return `${v('hour')}:${v('minute')}`
}

/** URL sem `https://`, para digitar no celular. */
export const semEsquema = (url: string) => url.replace(/^https?:\/\//i, '').replace(/\/$/, '')

/** O `detail` do FastAPI vem como texto ou como lista de erros de validação. */
export function detalheDoErro(corpo: unknown, status: number): string {
  const d = (corpo as { detail?: unknown } | null)?.detail
  if (typeof d === 'string' && d.trim()) return d
  if (Array.isArray(d)) {
    const msgs = d.map((e) => (typeof e === 'string' ? e : (e as { msg?: unknown })?.msg)).filter((m): m is string => typeof m === 'string' && !!m)
    if (msgs.length) return msgs.join('; ')
  }
  if (status === 429) return 'Muitos pedidos seguidos. Espere um minuto e tente de novo.'
  if (status === 404) return 'Atendimento ou ligação não encontrado.'
  return `Erro ${status} ao falar com o servidor.`
}

async function postarLigacao<T>(path: string, body?: unknown): Promise<T> {
  let r: Response
  try {
    r = await fetch(apiUrl(path), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}) })
  } catch {
    throw new Error('Sem conexão com o servidor.')
  }
  const corpo: unknown = await r.json().catch(() => null)
  if (!r.ok) throw new Error(detalheDoErro(corpo, r.status))
  return corpo as T
}

export const ligacoes = {
  /** No modo exemplo forçado (?mock=1) não há backend: o controle some. */
  disponivel: () => !forcado(),
  agendar: (atendimento_id: string, hora: string) =>
    postarLigacao<LigacaoAgendada & { id: string }>(`/atendimentos/${encodeURIComponent(atendimento_id)}/ligacao-agendada`, { hora }),
  cancelar: (codigo: string) => postarLigacao<unknown>(`/l/${encodeURIComponent(codigo)}/cancelar`),
}
