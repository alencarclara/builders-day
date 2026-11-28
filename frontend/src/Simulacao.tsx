import { useEffect, useState } from 'react'
import { apiUrl } from './lib/api'
import { nomeCurto } from './util'
import './simulacao.css'

/**
 * Entrada da simulação de 24/01/2025 (rotas /simulacoes do backend). Ao clicar em Simular, o backend
 * abre um banco e um relógio só desta simulação e o agente começa a investigar de verdade; a aba
 * Validação passa então a mostrar a Sala da gerente real sobre essa simulação.
 */

export interface SimulacaoAberta {
  id: string
  unidadeId: string
  execucaoId?: string
}

interface Clinica {
  id: string
  nome: string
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

export function InicioDaSimulacao({ aoAbrir }: { aoAbrir: (s: SimulacaoAberta) => void }) {
  const [clinicas, setClinicas] = useState<Clinica[]>([])
  const [escolhida, setEscolhida] = useState('')
  const [erro, setErro] = useState<string | null>(null)
  const [ocupado, setOcupado] = useState(false)

  useEffect(() => {
    pedir<{ clinicas: Clinica[]; padrao: string }>('GET', '/simulacoes/clinicas')
      .then((c) => {
        setClinicas(c.clinicas)
        setEscolhida(c.padrao)
      })
      .catch((e: Error) => setErro(e.message))
  }, [])

  const simular = async () => {
    setOcupado(true)
    setErro(null)
    try {
      aoAbrir(aberta(await pedir<Estado>('POST', '/simulacoes', { unidade_id: escolhida })))
    } catch (e) {
      setErro((e as Error).message)
      setOcupado(false)
    }
  }

  return (
    <section className="sim sim-abre">
      <span className="meta">SIMULAÇÃO DE UM DIA REAL · 24/01/2025</span>
      <h1>Viva a manhã de 24/01/2025 no lugar do gerente</h1>
      <p>
        Não há tiroteio perto de uma Clínica da Família agora, e esperar por um não é opção. Por isso esta página volta a 24/01/2025,
        quando uma operação policial no Complexo da Penha e do Alemão fez quatro Clínicas da Família adiarem a abertura (CNN Brasil).
      </p>
      <p>
        Ao clicar em Simular, abre a Sala da gerente com o relógio em 06:40 daquele dia e os tiroteios que o Fogo Cruzado tinha
        registrado até essa hora. O agente não sabe o que aconteceu depois: ele investiga e decide agora, com o modelo de verdade. Os
        pacientes e a agenda são fictícios.
      </p>
      <p>Você é o gerente da clínica. Receba o alerta, decida e veja o que o agente faz por quem tinha atendimento marcado.</p>
      <div className="sl-botoes sim-inicio">
        <label>
          <span className="meta">Clínica</span>
          <select value={escolhida} onChange={(e) => setEscolhida(e.target.value)}>
            {clinicas.map((c) => (
              <option key={c.id} value={c.id}>
                {nomeCurto(c.nome)}
              </option>
            ))}
          </select>
        </label>
        <button className="sl-btn primario" disabled={ocupado || !escolhida} onClick={() => void simular()}>
          {ocupado ? 'Abrindo a simulação' : 'Simular'}
        </button>
        <span className="meta">A investigação leva de 1 a 2 minutos</span>
      </div>
      {erro && <p className="vl-erro">{erro}</p>}
    </section>
  )
}
