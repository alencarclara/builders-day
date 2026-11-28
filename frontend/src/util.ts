import type { Nivel } from './api'

export const NIVEL_ROTULO: Record<Nivel, string> = {
  baixo: 'Baixo',
  medio: 'Médio',
  alto: 'Alto',
  critico: 'Crítico',
}

// Efeito de cada nível no Programa Acesso (os 4 níveis são os oficiais da SMS).
export const NIVEL_EFEITO: Record<Nivel, string> = {
  baixo: 'Funcionamento normal',
  medio: 'Atividades externas suspensas',
  alto: 'Adiamento da abertura ou fechamento temporário',
  critico: 'Fechamento da unidade',
}

export const COR_NIVEL: Record<Nivel, string> = {
  baixo: '#46705e',
  medio: '#8f630a',
  alto: '#b04a12',
  critico: '#9e2018',
}

export const ROTULO_ORIGEM: Record<string, string> = {
  ao_vivo: 'ao vivo',
  cache: 'cache',
  historico: 'dado histórico',
  sintetico: 'dado de exemplo',
  simulado: 'simulado',
}

/** "08:30" no fuso de Brasília a partir de um ISO com fuso. */
export function hora(iso: string | null | undefined): string {
  if (!iso) return '--:--'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso.slice(11, 16) || '--:--'
  return d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit', timeZone: 'America/Sao_Paulo' })
}

/** Hora local sem conversão de fuso (para relógio simulado "2025-01-24T06:12:00-03:00"). */
export function horaLiteral(iso: string | null | undefined): string {
  return iso?.match(/T(\d\d:\d\d)/)?.[1] ?? '--:--'
}

export function distanciaM(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const r = (x: number) => (x * Math.PI) / 180
  const dlat = r(b.lat - a.lat)
  const dlon = r(b.lon - a.lon)
  const h = Math.sin(dlat / 2) ** 2 + Math.cos(r(a.lat)) * Math.cos(r(b.lat)) * Math.sin(dlon / 2) ** 2
  return 2 * 6371000 * Math.asin(Math.sqrt(h))
}

export function temCoordenada<T extends { lat?: number; lon?: number }>(u: T): u is T & { lat: number; lon: number } {
  return typeof u.lat === 'number' && typeof u.lon === 'number'
}

/** "SMS CF ZILDA ARNS AP 31" -> "CF Zilda Arns" */
export function nomeCurto(nome: string): string {
  const curto =
    nome !== nome.toUpperCase()
      ? nome.replace(/^SMS /, '').replace(/ AP \d+$/, '')
      : nome
          .replace(/^SMS /, '')
          .replace(/ AP \d+$/, '')
          .toLowerCase()
          .replace(/(^|\s)\S/g, (c) => c.toUpperCase())
          .replace(/^(Cf|Cms|Upa) /, (m) => m.toUpperCase())
          .replace(/ (De|Da|Do|Dos|Das|E|Y) /g, (m) => m.toLowerCase())
  // "CF" por extenso: quem lê é a gerente e o paciente, não o cadastro
  return curto.replace(/^CF /, 'Clínica da Família ')
}

const CHAVE_GERENTE = 'gerente'
export function lerGerente(): string {
  try {
    return localStorage.getItem(CHAVE_GERENTE) ?? ''
  } catch {
    return ''
  }
}
export function gravarGerente(v: string) {
  try {
    localStorage.setItem(CHAVE_GERENTE, v)
  } catch {
    /* navegação privada: segue sem lembrar */
  }
}

/* navegação por hash: funciona com o front servido como arquivos estáticos */
export type Rota = 'capa' | 'sala' | 'validacao' | 'manifesto'

const ROTAS: Rota[] = ['capa', 'sala', 'validacao', 'manifesto'] // #/comando (antigo) cai na página inicial

/** A tela inicial é o mission control; as outras têm rota própria. */
export function lerRota(hash: string = globalThis.location?.hash ?? ''): Rota {
  const h = hash.replace(/^#\/?/, '') as Rota
  return ROTAS.includes(h) ? h : 'manifesto'
}

export function ir(r: Rota) {
  globalThis.location.hash = r === 'manifesto' ? '/' : `/${r}`
}

/** Só os itens da clínica escolhida em "Gerente de"; sem clínica escolhida, todos. */
export function filtrarPorClinica<T extends { unidade_id: string }>(itens: T[], clinicaId: string): T[] {
  return clinicaId ? itens.filter((i) => i.unidade_id === clinicaId) : itens
}
