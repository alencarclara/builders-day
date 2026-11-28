import { apiUrl } from './lib/api'

/**
 * Simulação de 24/01/2025 (rotas /simulacoes do backend). Ao simular, o backend abre um banco e um
 * relógio só desta simulação e o agente começa a investigar de verdade; a aba Validação mostra a
 * Sala da gerente real sobre ela.
 */

export interface SimulacaoAberta {
  id: string
  unidadeId: string
  execucaoId?: string
}

interface Estado {
  id: string
  unidade: { id: string }
  execucoes: { id: string }[]
}

async function pedir<T>(metodo: 'GET' | 'POST', caminho: string, corpo?: unknown): Promise<T> {
  const r = await fetch(
    apiUrl(caminho),
    metodo === 'GET' ? { method: 'GET' } : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo ?? {}) },
  )
  if (!r.ok) {
    let detalhe = ''
    try {
      detalhe = String(((await r.json()) as { detail?: unknown }).detail ?? '')
    } catch {
      /* resposta sem JSON */
    }
    throw new Error(detalhe || `O servidor respondeu ${r.status}`)
  }
  return (await r.json()) as T
}

const aberta = (e: Estado): SimulacaoAberta => ({ id: e.id, unidadeId: e.unidade.id, execucaoId: e.execucoes[0]?.id })

/** A simulação guardada nesta aba do navegador ainda existe no servidor? */
export function retomarSimulacao(id: string): Promise<SimulacaoAberta> {
  return pedir<Estado>('GET', `/simulacoes/${encodeURIComponent(id)}`).then(aberta)
}

/**
 * Abre a simulação. Vale para as clínicas citadas na imprensa em 24/01/2025: se a clínica escolhida
 * em "Gerente de" for uma delas, a simulação é nela; senão, na clínica padrão do backend.
 */
export async function abrirSimulacao(clinicaEscolhida: string): Promise<SimulacaoAberta> {
  const c = await pedir<{ clinicas: { id: string }[]; padrao: string }>('GET', '/simulacoes/clinicas')
  const unidade_id = c.clinicas.some((x) => x.id === clinicaEscolhida) ? clinicaEscolhida : c.padrao
  return aberta(await pedir<Estado>('POST', '/simulacoes', { unidade_id }))
}
