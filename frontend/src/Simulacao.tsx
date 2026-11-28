import { useCallback, useEffect, useState } from 'react'
import type { Decisao, Nivel, Oferta, Passo, Pendencia } from './api'
import { fraseDeEspera, frasePasso } from './frases'
import { apiUrl } from './lib/api'
import { horaLiteral, NIVEL_ROTULO, nomeCurto } from './util'
import './simulacao.css'

/**
 * Simulação de 24/01/2025 (rotas /simulacoes do backend). O agente roda de verdade sobre os
 * tiroteios reais daquele dia, num banco e num relógio só desta simulação; quem usa a tela faz o
 * papel do gerente. Nada aqui é pré-gravado, e a faixa do topo diz que o relógio é simulado.
 */

interface Clinica {
  id: string
  nome: string
  acao_observada: string
  fonte: string
}
interface Execucao {
  id: string
  fase: string
  unidade_id?: string | null
  status: string
  resumo?: string | null
  passos: Passo[]
}
interface AvisoSim {
  id: string
  unidade_id?: string
  publico: string
  texto: string
  atendimento_id?: string | null
  unidade_destino_id?: string | null
}
interface Estado {
  id: string
  relogio: { modo: string; agora: string; parado: boolean }
  unidade: { id: string; nome: string; hora_abertura: string }
  tiroteios: { id: string; quando: string; distancia_m: number; acao_policial: boolean; vitimas: number }[]
  execucoes: Execucao[]
  rodando: boolean
  decisoes: (Decisao & { ofertas?: Oferta[] })[]
  pendencias: Pendencia[]
  avisos: AvisoSim[]
  agenda: { id: string; paciente: string; servico: string; hora: string; prioridade: string; status: string }[]
  o_que_aconteceu_de_fato: Clinica | null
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

const CHAVE = 'lepv-simulacao'
function lerGuardada(): string {
  try {
    return sessionStorage.getItem(CHAVE) ?? ''
  } catch {
    return ''
  }
}
function guardar(id: string) {
  try {
    if (id) sessionStorage.setItem(CHAVE, id)
    else sessionStorage.removeItem(CHAVE)
  } catch {
    /* sem armazenamento: a simulação só não sobrevive ao recarregar */
  }
}

const PUBLICO: Record<string, string> = { equipe: 'Equipe da unidade', coordenacao: 'Coordenação', paciente: 'Paciente' }
const FASE: Record<string, string> = {
  tiroteio: 'O agente investiga',
  fase_b: 'O agente cuida de quem tinha atendimento',
  resposta_paciente: 'O agente resolve a resposta do paciente',
}
const STATUS_AGENDA: Record<string, string> = { remarcado: 'remarcado', encaminhado: 'encaminhado' }
const NIVEIS: Nivel[] = ['baixo', 'medio', 'alto', 'critico']

export function Simulacao() {
  const [clinicas, setClinicas] = useState<Clinica[]>([])
  const [escolhida, setEscolhida] = useState('')
  const [sim, setSim] = useState<Estado | null>(null)
  const [erro, setErro] = useState<string | null>(null)
  const [ocupado, setOcupado] = useState(false)
  const [resposta, setResposta] = useState('')

  useEffect(() => {
    pedir<{ clinicas: Clinica[]; padrao: string }>('GET', '/simulacoes/clinicas')
      .then((c) => {
        setClinicas(c.clinicas)
        setEscolhida(c.padrao)
      })
      .catch((e: Error) => setErro(e.message))
    // recarregar a página não perde a simulação em andamento
    const guardada = lerGuardada()
    if (guardada)
      pedir<Estado>('GET', `/simulacoes/${guardada}`)
        .then(setSim)
        .catch(() => guardar(''))
  }, [])

  const id = sim?.id
  useEffect(() => {
    if (id) guardar(id)
  }, [id])
  const ler = useCallback(() => {
    if (!id) return
    pedir<Estado>('GET', `/simulacoes/${id}`)
      .then(setSim)
      .catch((e: Error) => setErro(e.message))
  }, [id])
  useEffect(() => {
    if (!id) return
    const t = setInterval(ler, 2000)
    return () => clearInterval(t)
  }, [id, ler])

  const agir = async (fazer: () => Promise<Estado>) => {
    setOcupado(true)
    setErro(null)
    try {
      setSim(await fazer())
    } catch (e) {
      setErro((e as Error).message)
    } finally {
      setOcupado(false)
    }
  }

  if (!sim) {
    return (
      <section className="sim sim-abre">
        <span className="meta">SIMULAÇÃO DE UM DIA REAL · 24/01/2025</span>
        <h1>Viva a manhã de 24/01/2025 no lugar do gerente</h1>
        <p>
          Não há tiroteio perto de uma Clínica da Família agora, e esperar por um não é opção. Por isso esta página volta a
          24/01/2025, quando uma operação policial no Complexo da Penha e do Alemão fez quatro Clínicas da Família adiarem a abertura
          (CNN Brasil).
        </p>
        <p>
          Ao clicar em Simular, o relógio desta simulação marca 06:40 daquele dia e os tiroteios são os registros reais do Fogo
          Cruzado até essa hora. O agente não sabe o que aconteceu depois: ele investiga e decide agora, com o modelo de verdade.
          Os pacientes e a agenda são fictícios.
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
          <button
            className="sl-btn primario"
            disabled={ocupado || !escolhida}
            onClick={() => void agir(() => pedir<Estado>('POST', '/simulacoes', { unidade_id: escolhida }))}
          >
            {ocupado ? 'Abrindo a simulação' : 'Simular'}
          </button>
          <span className="meta">A investigação leva de 1 a 2 minutos</span>
        </div>
        {erro && <p className="vl-erro">{erro}</p>}
      </section>
    )
  }

  const pendente = sim.decisoes.find((d) => d.unidade_id === sim.unidade.id && (d.status === 'pendente_aprovacao' || d.status === 'revisao_manual'))
  const vigente = sim.decisoes.find((d) => d.unidade_id === sim.unidade.id && d.status === 'vigente')
  const outras = sim.decisoes.filter((d) => d.unidade_id !== sim.unidade.id)
  // o gerente vê o que é da clínica dele; o que o agente fez nas vizinhas fica recolhido
  const ofertas = sim.decisoes.filter((d) => d.unidade_id === sim.unidade.id).flatMap((d) => d.ofertas ?? [])
  const avisos = sim.avisos.filter((a) => !a.unidade_id || a.unidade_id === sim.unidade.id)
  const minhas = sim.execucoes.filter((e) => !e.unidade_id || e.unidade_id === sim.unidade.id)
  const dasVizinhas = sim.execucoes.filter((e) => e.unidade_id && e.unidade_id !== sim.unidade.id)
  const pergunta = sim.pendencias[0]
  const paciente = (aid?: string | null) => sim.agenda.find((a) => a.id === aid)
  const nomeUnidade = (uid: string) => (uid === sim.unidade.id ? sim.unidade.nome : sim.decisoes.find((d) => d.unidade_id === uid)?.unidade_nome)
  const situacao = (a: Estado['agenda'][number]) => {
    if (a.status !== 'agendado') return STATUS_AGENDA[a.status] ?? a.status
    if (avisos.some((v) => v.atendimento_id === a.id && v.unidade_destino_id)) return 'encaminhado hoje a outra unidade'
    if (ofertas.some((o) => o.atendimento_id === a.id)) return 'remarcação oferecida, esperando o paciente'
    return 'mantido'
  }
  const decidir = (d: Decisao, acao: string, corpo: Record<string, unknown> = {}) =>
    void agir(() => pedir<Estado>('POST', `/simulacoes/${sim.id}/decisoes/${d.id}/${acao}`, corpo))

  return (
    <section className="sim">
      <div className="sim-faixa" role="status">
        <b>SIMULAÇÃO</b> · sexta, 24/01/2025 · {horaLiteral(sim.relogio.agora)} · relógio simulado e parado · tiroteios: dado histórico do
        Fogo Cruzado · pacientes fictícios · o agente roda agora
        <button
          className="sl-link"
          onClick={() => {
            guardar('')
            setSim(null)
            setErro(null)
          }}
        >
          recomeçar
        </button>
      </div>
      <h1>
        Você é gerente da {nomeCurto(sim.unidade.nome)}. A unidade abre às {sim.unidade.hora_abertura}.
      </h1>
      {erro && <p className="vl-erro">{erro}</p>}

      <div className="sim-bloco">
        <h2>O que o Fogo Cruzado registrou até agora, a até 2 km da unidade</h2>
        {sim.tiroteios.length === 0 && <p className="sl-ajuda">Nenhum registro</p>}
        <ul className="sim-linha">
          {sim.tiroteios.map((t) => (
            <li key={t.id}>
              <span className="hora">{horaLiteral(t.quando)}</span>
              tiroteio a {t.distancia_m} m{t.acao_policial ? ' · ação policial' : ''}
              {t.vitimas ? ` · ${t.vitimas} ${t.vitimas === 1 ? 'vítima' : 'vítimas'}` : ''}
            </li>
          ))}
        </ul>
      </div>

      {minhas.map((ex) => (
        <div className="sim-bloco" key={ex.id}>
          <h2>
            {FASE[ex.fase] ?? ex.fase}
            <span className={`sim-estado ${ex.status}`}>{ROTULO_STATUS[ex.status] ?? ex.status}</span>
          </h2>
          <ol className="sim-passos">
            {[...ex.passos]
              .sort((a, b) => a.ordem - b.ordem)
              .map((p) => {
                const f = frasePasso(p, nomeUnidade)
                const alvo = typeof p.entrada?.unidade_id === 'string' && p.entrada.unidade_id !== sim.unidade.id ? nomeUnidade(p.entrada.unidade_id) : undefined
                return (
                  <li key={p.ordem} className={p.erro ? 'erro' : ''}>
                    <span className="icone" aria-hidden="true">
                      {f.icone}
                    </span>
                    <div>
                      <div className="frase">
                        {alvo && p.ferramenta !== 'registrar_decisao' && <span className="alvo">vizinha {nomeCurto(alvo)} · </span>}
                        {f.texto}
                      </div>
                      {f.detalhe && <div className="detalhe">{f.detalhe}</div>}
                    </div>
                  </li>
                )
              })}
            {fraseDeEspera(ex.status, ex.passos.length) && (
              <li className="espera">
                <span className="icone" aria-hidden="true">
                  …
                </span>
                <div className="frase">{fraseDeEspera(ex.status, ex.passos.length)}</div>
              </li>
            )}
          </ol>
          {ex.resumo && ex.status !== 'rodando' && <p className="sim-resumo">{ex.resumo.replaceAll('**', '')}</p>}
        </div>
      ))}

      {pergunta && (
        <div className="sim-bloco sim-alerta">
          <h2>O agente parou e pergunta a você</h2>
          <p>{pergunta.pergunta}</p>
          <p className="sl-ajuda">{pergunta.motivo}</p>
          <form
            className="sl-botoes"
            onSubmit={(e) => {
              e.preventDefault()
              if (!resposta.trim()) return
              void agir(() => pedir<Estado>('POST', `/simulacoes/${sim.id}/pendencias/${pergunta.id}/responder`, { resposta: resposta.trim() }))
              setResposta('')
            }}
          >
            <input value={resposta} onChange={(e) => setResposta(e.target.value)} placeholder="Sua resposta" aria-label="Sua resposta ao agente" />
            <button className="sl-btn primario" disabled={ocupado || !resposta.trim()}>
              Responder
            </button>
          </form>
        </div>
      )}

      {pendente && (
        <div className="sim-bloco sim-alerta">
          <span className="meta">ALERTA · ESPERANDO VOCÊ</span>
          <h2>
            O agente propõe nível <span className={`sl-nivel ${pendente.nivel}`}>{NIVEL_ROTULO[pendente.nivel]}</span>
          </h2>
          <p>{pendente.justificativa}</p>
          {pendente.acoes?.length > 0 && <p className="sl-ajuda">Se você aprovar: {pendente.acoes.join(' · ')}</p>}
          <p className="sl-ajuda">
            A regra do time indica {NIVEL_ROTULO[pendente.nivel_regra]}
            {pendente.motivo_pendencia ? ` · ${pendente.motivo_pendencia}` : ''}. Nada sai para a equipe ou para os pacientes antes da sua decisão.
          </p>
          <div className="sl-botoes">
            <button className="sl-btn primario" disabled={ocupado} onClick={() => decidir(pendente, 'aprovar')}>
              Aprovar {NIVEL_ROTULO[pendente.nivel].toLowerCase()}
            </button>
            {NIVEIS.filter((n) => n !== pendente.nivel).map((n) => (
              <button key={n} className="sl-btn" disabled={ocupado} onClick={() => decidir(pendente, 'mudar', { nivel: n, motivo: 'decisão do gerente na simulação' })}>
                Mudar para {NIVEL_ROTULO[n].toLowerCase()}
              </button>
            ))}
            <button className="sl-btn quieto" disabled={ocupado} onClick={() => decidir(pendente, 'descartar', { motivo: 'descartada na simulação' })}>
              Descartar
            </button>
          </div>
        </div>
      )}

      {vigente && (
        <div className="sim-bloco">
          <h2>
            Vale nível <span className={`sl-nivel ${vigente.nivel}`}>{NIVEL_ROTULO[vigente.nivel]}</span> na unidade
          </h2>
          <p className="sl-ajuda">{vigente.acoes?.join(' · ')}</p>
        </div>
      )}

      {outras.length > 0 && (
        <div className="sim-bloco">
          <h2>Vizinhas que o agente avaliou na mesma investigação</h2>
          <ul className="sim-linha">
            {outras.map((d) => (
              <li key={d.id}>
                {nomeCurto(d.unidade_nome ?? d.unidade_id)}: <span className={`sl-nivel ${d.nivel}`}>{NIVEL_ROTULO[d.nivel]}</span>
                {d.status === 'pendente_aprovacao' ? ' · espera o gerente de lá' : ''}
                {d.status === 'vigente' && d.nivel === 'medio' ? ' · no médio o agente age sozinho' : ''}
              </li>
            ))}
          </ul>
          {dasVizinhas.length > 0 && (
            <p className="sl-ajuda">
              O agente também cuidou dos pacientes dessas vizinhas em {dasVizinhas.length}{' '}
              {dasVizinhas.length === 1 ? 'execução' : 'execuções'} ({dasVizinhas.filter((e) => e.status === 'rodando').length} em andamento).
            </p>
          )}
        </div>
      )}

      {(ofertas.length > 0 || avisos.length > 0) && (
        <div className="sim-bloco">
          <h2>O que saiu para quem dependia da unidade</h2>
          {ofertas.length > 0 && (
            <>
              <h3>Remarcações oferecidas</h3>
              <ul className="sim-cartoes">
                {ofertas.map((o) => (
                  <li key={o.id}>
                    <b>
                      {o.paciente} · {o.servico}
                    </b>
                    <span>
                      {o.horarios.length} {o.horarios.length === 1 ? 'horário oferecido' : 'horários oferecidos'} · {ROTULO_OFERTA[o.status] ?? o.status}
                    </span>
                    {o.status === 'aberta' && (
                      <a className="sl-btn" href={o.link} target="_blank" rel="noreferrer">
                        Abrir como {o.paciente}
                      </a>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}
          {avisos.length > 0 && (
            <>
              <h3>Avisos redigidos pelo agente</h3>
              <ul className="sim-cartoes">
                {avisos.map((a) => (
                  <li key={a.id}>
                    <b>
                      {PUBLICO[a.publico] ?? a.publico}
                      {paciente(a.atendimento_id) ? ` · ${paciente(a.atendimento_id)?.paciente} (${paciente(a.atendimento_id)?.servico})` : ''}
                    </b>
                    <span className="texto">{a.texto}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
          <h3>Agenda fictícia do dia</h3>
          <ul className="sim-linha">
            {sim.agenda.map((a) => (
              <li key={a.id}>
                <span className="hora">{a.hora}</span>
                {a.paciente} · {a.servico} · {situacao(a)}
              </li>
            ))}
          </ul>
        </div>
      )}

      {sim.o_que_aconteceu_de_fato && (vigente || sim.decisoes.some((d) => d.status === 'descartada')) && (
        <div className="sim-bloco sim-fato">
          <h2>O que aconteceu de fato naquele dia</h2>
          <p>
            A {nomeCurto(sim.o_que_aconteceu_de_fato.nome)} {sim.o_que_aconteceu_de_fato.acao_observada}.
          </p>
          <p className="sl-ajuda">Fonte: {sim.o_que_aconteceu_de_fato.fonte}</p>
        </div>
      )}
    </section>
  )
}

const ROTULO_STATUS: Record<string, string> = {
  rodando: 'em andamento',
  aguardando_humano: 'esperando a sua resposta',
  concluida: 'concluída',
  revisao_manual: 'caiu em revisão manual',
}
const ROTULO_OFERTA: Record<string, string> = {
  aberta: 'esperando o paciente',
  respondida: 'paciente respondeu, agente resolvendo',
  concluida: 'resolvida',
  expirada: 'expirou',
}
