// URL do backend: definida no build (VITE_API_URL). Vazia = mesmo host.
export const API_URL: string = import.meta.env.VITE_API_URL ?? ''

// Simulação de 24/01/2025 em uso (aba Validação). Com ela, toda chamada leva ?sim=<id> e o backend
// responde pelo banco e pelo relógio daquela simulação; vazia, tudo é ao vivo.
let simulacao = ''

export function usarSimulacao(id: string) {
  simulacao = id
}

export function simulacaoEmUso(): string {
  return simulacao
}

export function apiUrl(path: string): string {
  const url = `${API_URL.replace(/\/$/, '')}${path.startsWith('/') ? path : `/${path}`}`
  if (!simulacao || path.startsWith('/simulacoes')) return url
  return `${url}${url.includes('?') ? '&' : '?'}sim=${encodeURIComponent(simulacao)}`
}
