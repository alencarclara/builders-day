// Dados do mission control: rotas só de leitura de backend/app/api/dados.py.
// Toda resposta traz `origem` (historico, sintetico, simulado, ao_vivo, cache).

export type Nivel = 'baixo' | 'medio' | 'alto' | 'critico'

export interface UnidadeMapa {
  id: string
  nome: string
  tipo: string
  lat: number
  lon: number
  hora_abertura: string
  servicos: string[]
  gabarito: string | null
}

export interface TiroteioMapa {
  id: string
  quando: string // ISO em UTC
  lat: number
  lon: number
  acao_policial: boolean
  vitimas: number
}

export interface Atendimento {
  id: string
  unidade_id: string
  paciente: string
  tipo: 'visita' | 'consulta'
  servico: string
  hora: string // HH:MM, hora do Rio
  prioridade: 'alta' | 'normal'
  lat: number
  lon: number
}

export interface RiscoUnidade {
  unidade_id: string
  nivel: Nivel
  regra_id: string
  descricao: string
  evidencias: { tipo: string; id: string; distancia_m?: number; quando: string }[]
}

export interface RotaMapa {
  origem_unidade: { id: string; nome: string; lat: number; lon: number }
  destino_unidade: { id: string; nome: string; lat: number; lon: number }
  duracao_min: number
  resumo: string
  linha: string | null
  nome_linha?: string
  geometria?: [number, number][]
  origem: string
}

/** GET /api/encaminhar: o backend escolhe o destino (mesmo critério da fase B do agente). */
export interface Encaminhamento extends Omit<RotaMapa, 'destino_unidade'> {
  destino_unidade: RotaMapa['destino_unidade'] | null
  motivo?: string
  nivel_destino?: Nivel
  distancia_m?: number
  candidatas?: { id: string; nome: string; nivel: Nivel; distancia_m: number; duracao_min: number | null; linha: string | null }[]
  descartadas?: { id: string; nome: string; motivo: string }[]
  criterio?: string
}

/** Só a rota que tem destino vira RotaMapa; sem destino, a tela mostra o motivo. */
export function comoRota(e: Encaminhamento | null): RotaMapa | null {
  return e && e.destino_unidade ? (e as RotaMapa) : null
}

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${r.status} em ${path}`)
  return (await r.json()) as T
}

export const DIA = '2025-01-24'

export const dados = {
  unidades: () => get<{ origem: string; unidades: UnidadeMapa[] }>('/api/unidades'),
  tiroteios: (dia = DIA) =>
    get<{ dia: string; origem: string; tiroteios: TiroteioMapa[] }>(`/api/tiroteios?dia=${dia}`),
  agenda: (dia = DIA) => get<{ origem: string; aviso: string; agenda: Atendimento[] }>(`/api/agenda?dia=${dia}`),
  risco: (hora: string, dia = DIA) =>
    get<{ hora: string; origem: string; regra_versao: string; unidades: RiscoUnidade[] }>(
      `/api/risco?dia=${dia}&hora=${hora}`,
    ),
  rota: (origem: string, destino: string, hora = '08:00', dia = DIA) =>
    get<RotaMapa>(`/api/rota?origem=${origem}&destino=${destino}&dia=${dia}&hora=${hora}`),
  encaminhar: (origem: string, hora = '07:00', dia = DIA, servico = '') =>
    get<Encaminhamento>(
      `/api/encaminhar?origem=${encodeURIComponent(origem)}&dia=${dia}&hora=${hora}${servico ? `&servico=${encodeURIComponent(servico)}` : ''}`,
    ),
}

/** Minutos desde a meia-noite, na hora do Rio (UTC-3, sem horário de verão desde 2019). */
export function minutoRio(isoUtc: string): number {
  const d = new Date(isoUtc)
  const m = (d.getUTCHours() - 3 + 24) % 24
  return m * 60 + d.getUTCMinutes()
}

export function hhmm(min: number): string {
  const h = Math.floor(min / 60)
  const m = Math.floor(min % 60)
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`
}

export function minutos(h: string): number {
  const [a, b] = h.split(':').map(Number)
  return a * 60 + b
}

export function distanciaM(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const r = (x: number) => (x * Math.PI) / 180
  const dlat = r(b.lat - a.lat)
  const dlon = r(b.lon - a.lon)
  const h = Math.sin(dlat / 2) ** 2 + Math.cos(r(a.lat)) * Math.cos(r(b.lat)) * Math.sin(dlon / 2) ** 2
  return 2 * 6371000 * Math.asin(Math.sqrt(h))
}

export function nomeCurto(nome: string): string {
  return nome
    .replace(/^SMS /, '')
    .replace(/ AP \d+$/, '')
    .toLowerCase()
    .replace(/(^|\s)\S/g, (c) => c.toUpperCase())
    .replace(/^Cf /, 'Clínica da Família ')
    .replace(/^Cms /, 'CMS ')
    .replace(/^Upa /, 'UPA ')
}

export function categoria(tipo: string): 'clinica' | 'upa' | 'hospital' | 'outro' {
  if (/Clínica|Centro de saúde|Posto/i.test(tipo)) return 'clinica'
  if (/UPA|Pronto/i.test(tipo)) return 'upa'
  if (/Hospital|Policlínica/i.test(tipo)) return 'hospital'
  return 'outro'
}
