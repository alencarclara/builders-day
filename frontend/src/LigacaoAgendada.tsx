import { useCallback, useEffect, useState } from 'react'
import {
  horaPadraoLigacao,
  ligacaoAtiva,
  ligacoes,
  ROTULO_LIGACAO,
  semEsquema,
  type AgendaUnidade,
  type AtendimentoComLigacao,
  type Nivel,
} from './api'
import { horaLiteral } from './util'

export { nivelVigente } from './api'

const POLL_MS = 10_000

/**
 * Recarga da agenda puxada pelas ligações: `recarregar` depois de agendar ou cancelar, e um
 * tique a cada 10 s enquanto alguma ligação estiver agendada ou tocando.
 */
export function useRecargaLigacao(agenda: AgendaUnidade | null): [number, () => void] {
  const [tique, setTique] = useState(0)
  const ativa = !!agenda?.atendimentos.some((a) => ligacaoAtiva((a as AtendimentoComLigacao).ligacao_agendada?.status))
  useEffect(() => {
    if (!ativa) return
    const t = setInterval(() => setTique((n) => n + 1), POLL_MS)
    return () => clearInterval(t)
  }, [ativa])
  const recarregar = useCallback(() => setTique((n) => n + 1), [])
  return [tique, recarregar]
}

async function copiar(texto: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(texto)
      return true
    }
  } catch {
    // cai no método antigo
  }
  try {
    const t = document.createElement('textarea')
    t.value = texto
    t.setAttribute('readonly', '')
    t.style.position = 'fixed'
    t.style.opacity = '0'
    document.body.appendChild(t)
    t.select()
    const ok = document.execCommand('copy')
    t.remove()
    return ok
  } catch {
    return false
  }
}

/** Ligação simulada para o paciente de uma unidade em alto ou crítico (uma linha da agenda). */
export function LigacaoAgendada({ atendimento, nivel, onMudou }: { atendimento: AtendimentoComLigacao; nivel: Nivel | null; onMudou: () => void }) {
  const lig = atendimento.ligacao_agendada ?? null
  const ativa = ligacaoAtiva(lig?.status)
  const [hora, setHora] = useState(horaPadraoLigacao)
  const [ocupado, setOcupado] = useState(false)
  const [erro, setErro] = useState<string | null>(null)
  const [copiado, setCopiado] = useState<string | null>(null)

  if (!ligacoes.disponivel()) return null
  const podeAgendar = (nivel === 'alto' || nivel === 'critico') && !ativa
  if (!lig && !podeAgendar) return null

  const agir = async (fazer: () => Promise<unknown>) => {
    setOcupado(true)
    setErro(null)
    try {
      await fazer()
      onMudou()
    } catch (e) {
      setErro((e as Error).message)
    } finally {
      setOcupado(false)
    }
  }

  return (
    <div className="sl-lig">
      {lig && (
        <div className="sl-lig-info">
          <p>
            Ligação às {horaLiteral(lig.hora)} · {ROTULO_LIGACAO[lig.status] ?? lig.status}
          </p>
          <p className="sl-lig-url">{semEsquema(lig.pagina)}</p>
          <div className="sl-lig-acoes">
            <button
              type="button"
              className="sl-btn"
              onClick={async () => setCopiado((await copiar(lig.pagina)) ? 'Link copiado' : 'Não deu para copiar; digite o endereço acima')}
            >
              Copiar link
            </button>
            {ativa && (
              <button type="button" className="sl-btn quieto" disabled={ocupado} onClick={() => void agir(() => ligacoes.cancelar(lig.codigo))}>
                Cancelar
              </button>
            )}
            {copiado && <span className="sl-lig-dica">{copiado}</span>}
          </div>
          {ativa && <p className="sl-lig-dica">Abra o link no celular e toque em Ativar; na hora, ele chama.</p>}
        </div>
      )}
      {podeAgendar && (
        <form
          className="sl-lig-form"
          onSubmit={(e) => {
            e.preventDefault()
            if (hora) void agir(() => ligacoes.agendar(atendimento.id, hora))
          }}
        >
          <label>
            <span>Agendar ligação</span>
            <input type="time" required value={hora} onChange={(e) => setHora(e.target.value)} disabled={ocupado} />
          </label>
          <button type="submit" className="sl-btn" disabled={ocupado || !hora}>
            {ocupado ? 'Agendando' : 'Agendar'}
          </button>
        </form>
      )}
      {erro && <p className="sl-erro">{erro}</p>}
    </div>
  )
}
