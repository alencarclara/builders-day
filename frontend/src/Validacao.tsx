import { Fragment, useCallback, useEffect, useState } from 'react'
import { api, type LinhaReplay, type Nivel, type PlacarLado, type PlacarReplay } from './api'
import { MapaComando } from './comando/Comando'
import { dados, type UnidadeMapa } from './comando/dados'
import { useTema } from './comando/tema'
import { hora, ir, lerGerente, NIVEL_ROTULO, nomeCurto } from './util'
import { usarSimulacao } from './lib/api'
import { Sala } from './Sala'
import { abrirSimulacao, retomarSimulacao, type SimulacaoAberta } from './Simulacao'
import './sala.css'

/**
 * Validação: o que a regra-guarda e o agente teriam decidido às 07:00 de 24/01/2025, contra o que
 * as unidades fizeram de fato (gabarito da CNN). Contrato: GET /replay/placar e POST /replay/backtest.
 */
const CHAVE_SIM = 'lepv-simulacao'
function guardarSim(id: string) {
  try {
    if (id) sessionStorage.setItem(CHAVE_SIM, id)
    else sessionStorage.removeItem(CHAVE_SIM)
  } catch {
    /* sem armazenamento: a simulação só não sobrevive ao recarregar */
  }
}

/** Com uma simulação aberta, a aba é a Sala da gerente real sobre ela; sem simulação, a entrada e o placar. */
export function Validacao() {
  const [sim, setSim] = useState<SimulacaoAberta | null>(null)
  const [verPlacar, setVerPlacar] = useState(false)
  const [ocupado, setOcupado] = useState(false)
  const [erroSim, setErroSim] = useState<string | null>(null)
  useEffect(() => {
    // recarregar a página não perde a simulação em andamento
    let guardada = ''
    try {
      guardada = sessionStorage.getItem(CHAVE_SIM) ?? ''
    } catch {
      /* sem armazenamento */
    }
    if (guardada)
      retomarSimulacao(guardada)
        .then(setSim)
        .catch(() => guardarSim(''))
  }, [])
  // ao sair da aba, as chamadas voltam a ser ao vivo
  useEffect(() => () => usarSimulacao(''), [])
  const simular = (clinicaEscolhida: string) => {
    setOcupado(true)
    setErroSim(null)
    abrirSimulacao(clinicaEscolhida)
      .then((s) => {
        guardarSim(s.id)
        setSim(s)
      })
      .catch((e: Error) => setErroSim(e.message))
      .finally(() => setOcupado(false))
  }
  if (verPlacar) {
    usarSimulacao('')
    return <Placar voltar={() => setVerPlacar(false)} />
  }
  if (sim) {
    usarSimulacao(sim.id) // antes de a Sala montar: a primeira chamada dela já vai para a simulação
    return (
      <Sala
        key={sim.id}
        verPlacar={() => setVerPlacar(true)}
        simulacao={{
          unidadeId: sim.unidadeId,
          execucaoId: sim.execucaoId,
          aoSair: () => {
            usarSimulacao('')
            guardarSim('')
            setSim(null)
          },
        }}
      />
    )
  }
  usarSimulacao('')
  // sem simulação aberta: uma entrada curta com o botão; ao simular, a aba vira a Sala da gerente
  return <Entrada simular={() => simular(lerGerente())} ocupado={ocupado} erro={erroSim} verPlacar={() => setVerPlacar(true)} />
}

// Complexo da Penha e do Alemão, onde foi a operação de 24/01/2025
const CAMERA_DA_ENTRADA = { center: [-43.277, -22.848] as [number, number], zoom: 13.4, padding: { left: 0, top: 0, right: 0, bottom: 0 } }

/** Entrada da aba: poucas palavras e um botão. O que é simulado fica dito aqui e na faixa da sala. */
function Entrada(p: { simular: () => void; ocupado: boolean; erro: string | null; verPlacar: () => void }) {
  const { tema, alternar } = useTema()
  // o mapa da região da operação de 24/01/2025 fica de fundo, só como cenário
  const [unidades, setUnidades] = useState<UnidadeMapa[]>([])
  // o mapa mede de novo quando a janela muda de tamanho
  const [largura, setLargura] = useState(0)
  useEffect(() => {
    const medir = () => setLargura(window.innerWidth * 10000 + window.innerHeight)
    medir()
    window.addEventListener('resize', medir)
    return () => window.removeEventListener('resize', medir)
  }, [])
  useEffect(() => {
    dados
      .unidades()
      .then((r) => setUnidades(r.unidades))
      .catch(() => {})
  }, [])
  return (
    <div className="vl ve" data-tema={tema}>
      <div className="ve-fundo" aria-hidden="true">
        <MapaComando
          tema={tema}
          unidades={unidades}
          tiros={[]}
          agenda={[]}
          risco={{}}
          min={400}
          rota={null}
          tocando={false}
          onSelecionar={() => {}}
          camera={CAMERA_DA_ENTRADA}
          tamanho={largura}
        />
      </div>
      <header className="sl-topo">
        <button className="sl-marca" onClick={() => ir('manifesto')}>
          LEPV Rio
          <b className="ponto" />
        </button>
        <nav className="sl-nav">
          <button onClick={() => ir('sala')}>Sala da gerente</button>
          <button className="ativo">Validação</button>
        </nav>
        <span className="sl-espaco" />
        <button className="sl-tema" onClick={alternar} aria-label="Alternar tema">
          {tema === 'escuro' ? 'claro' : 'escuro'}
        </button>
      </header>
      <main className="ve-palco">
        <span className="ve-data">sexta · 24/01/2025 · 06:40</span>
        <h1>
          Quatro clínicas adiaram a abertura naquela manhã.
          <br />
          Veja o agente decidir, ao vivo.
        </h1>
        <p>Você é a gerente. Os tiroteios são os registros reais do Fogo Cruzado; os pacientes são fictícios.</p>
        <button className="ve-simular" disabled={p.ocupado} onClick={p.simular}>
          {p.ocupado ? 'Abrindo a sala' : 'Simular'}
        </button>
        {p.erro && <p className="vl-erro">{p.erro}</p>}
        <button className="ve-placar" onClick={p.verPlacar}>
          ver o placar do dia
        </button>
      </main>
    </div>
  )
}

function Placar({ voltar }: { voltar: () => void }) {
  const { tema, alternar } = useTema()
  const [placar, setPlacar] = useState<PlacarReplay | null>(null)
  const [erro, setErro] = useState<string | null>(null)
  const [aberta, setAberta] = useState<string | null>(null)

  const ler = useCallback(
    () =>
      api
        .placarReplay()
        .then((p) => {
          setPlacar(p)
          setErro(null)
        })
        .catch((e: Error) => setErro(e.message)),
    [],
  )
  useEffect(() => {
    void ler()
  }, [ler])

  // enquanto o backtest roda no servidor, acompanha o placar
  const rodando = !!placar?.backtest.rodando
  useEffect(() => {
    if (!rodando) return
    const t = setInterval(() => void ler(), 3000)
    return () => clearInterval(t)
  }, [rodando, ler])

  const rodar = async () => {
    setErro(null)
    try {
      await api.rodarBacktest()
      await ler()
    } catch (e) {
      setErro((e as Error).message)
    }
  }

  const regra = placar?.regra
  const agente = placar?.agente ?? null
  // as linhas do agente quando houver backtest; senão, as da regra
  const linhas: LinhaReplay[] = agente?.unidades ?? regra?.unidades ?? []
  const citadas = linhas.filter((l) => !l.controle)
  const controle = linhas.filter((l) => l.controle)

  return (
    <div className="vl" data-tema={tema}>
      <header className="sl-topo">
        <button className="sl-marca" onClick={() => ir('manifesto')}>
          LEPV Rio
          <b className="ponto" />
        </button>
        <nav className="sl-nav">
          <button onClick={() => ir('sala')}>Sala da gerente</button>
          <button className="ativo">Validação</button>
        </nav>
        <span className="sl-espaco" />
        <a className="sl-link" href={api.decisoesCsv()} target="_blank" rel="noreferrer">
          decisoes.csv
        </a>
        <button className="sl-tema" onClick={alternar} aria-label="Alternar tema">
          {tema === 'escuro' ? 'claro' : 'escuro'}
        </button>
      </header>

      <main className="vl-corpo">
        <p>
          <button className="sl-btn" onClick={voltar}>
            Voltar para a sala de validação
          </button>
        </p>
        <section className="vl-abre">
          <span className="meta">{placar?.rotulo ?? 'REPLAY · 24/01/2025 · relógio simulado · dado histórico'}</span>
          <h1>O que teria sido decidido às 07:00 de 24/01/2025, contra o que as unidades fizeram</h1>
          <p>
            A regra-guarda e o agente rodam com o relógio parado na abertura das clínicas, só com os tiroteios registrados até ali.
            O gabarito é o que a imprensa registrou naquele dia.
          </p>
          <div className="sl-botoes">
            <button className="sl-btn primario" disabled={rodando} onClick={() => void rodar()}>
              {rodando ? 'Agente rodando o dia' : 'Rodar o agente de novo'}
            </button>
            {rodando && placar?.backtest.iniciado_em && <span className="meta">começou às {hora(placar.backtest.iniciado_em)}, leva alguns minutos</span>}
          </div>
          {(erro || placar?.backtest.erro) && <p className="vl-erro">{erro ?? placar?.backtest.erro}</p>}
        </section>

        {!placar && !erro && <p className="sl-vazio">Lendo o placar</p>}

        {regra && (
          <section className="vl-placar">
            <Lado titulo="Regra-guarda" sub={`proposta do time, ${regra.versao_regra ?? ''}`} p={regra} />
            {agente ? (
              <Lado titulo="Agente" sub={[agente.modelo, agente.prompt_versao].filter(Boolean).join(' · ')} p={agente} destaque />
            ) : (
              <div className="vl-lado vazio">
                <h2>Agente</h2>
                <p>O agente ainda não rodou neste servidor. Use o botão acima.</p>
              </div>
            )}
          </section>
        )}

        {agente?.regra_nas_mesmas_unidades && (
          <p className="vl-nota">
            Nas mesmas unidades que o agente avaliou, a regra acertou {agente.regra_nas_mesmas_unidades.citadas_acerto_exato} citadas,
            manteve {agente.regra_nas_mesmas_unidades.controle_em_baixo} de controle em baixo e errou para baixo{' '}
            {agente.regra_nas_mesmas_unidades.erros_para_baixo} {agente.regra_nas_mesmas_unidades.erros_para_baixo === 1 ? 'vez' : 'vezes'}.
          </p>
        )}

        {citadas.length > 0 && (
          <section className="vl-tabela">
            <h2>Unidades citadas na imprensa</h2>
            <Tabela linhas={citadas} comAgente={!!agente} aberta={aberta} setAberta={setAberta} />
          </section>
        )}
        {controle.length > 0 && (
          <section className="vl-tabela">
            <h2>Grupo de controle</h2>
            <p className="meta">Clínicas da Família vizinhas que abriram normalmente: o certo para elas é baixo</p>
            <Tabela linhas={controle} comAgente={!!agente} aberta={aberta} setAberta={setAberta} />
          </section>
        )}

        {regra && (
          <footer className="vl-fonte">
            <p>Gabarito: {regra.fonte_gabarito}</p>
            {agente?.limite && <p>Limite: {agente.limite}</p>}
            {agente?.executado_em && <p>Agente executado às {hora(agente.executado_em)}</p>}
          </footer>
        )}
      </main>
    </div>
  )
}

function Lado({ titulo, sub, p, destaque }: { titulo: string; sub: string; p: PlacarLado; destaque?: boolean }) {
  return (
    <div className={`vl-lado${destaque ? ' destaque' : ''}`}>
      <h2>{titulo}</h2>
      <span className="meta">{sub}</span>
      <dl>
        <dt>Acertou o nível exato</dt>
        <dd>
          <b>{p.citadas_acerto_exato}</b> de {p.citadas_total} citadas
        </dd>
        <dt>Errou por até um nível</dt>
        <dd>
          <b>{p.citadas_ate_um_nivel}</b> de {p.citadas_total}
        </dd>
        <dt>Controle mantido em baixo</dt>
        <dd>
          <b>{p.controle_em_baixo}</b> de {p.controle_total}
        </dd>
        {p.erros_para_baixo !== undefined && (
          <>
            <dt>Errou para baixo</dt>
            <dd>
              <b className={p.erros_para_baixo ? 'ruim' : ''}>{p.erros_para_baixo}</b> {p.erros_para_baixo === 1 ? 'vez' : 'vezes'}
            </dd>
          </>
        )}
      </dl>
    </div>
  )
}

function Nv({ n }: { n: Nivel | null | undefined }) {
  if (!n) return <span className="sl-nivel">sem resposta</span>
  return (
    <span className={`sl-nivel ${n}`}>
      <i className={`sl-dot ${n}`} />
      {NIVEL_ROTULO[n]}
    </span>
  )
}

function Tabela(p: { linhas: LinhaReplay[]; comAgente: boolean; aberta: string | null; setAberta: (id: string | null) => void }) {
  return (
    <table>
      <thead>
        <tr>
          <th>Unidade</th>
          <th>O que fez</th>
          <th>Esperado</th>
          <th>Regra</th>
          {p.comAgente && <th>Agente</th>}
          <th className="num">Tiroteio mais perto</th>
        </tr>
      </thead>
      <tbody>
        {p.linhas.map((l) => {
          const acertouAgente = p.comAgente ? l.nivel_agente === l.nivel_esperado : null
          return (
            <Fragment key={l.unidade_id}>
              <tr
                className={l.justificativa ? 'clicavel' : ''}
                onClick={() => l.justificativa && p.setAberta(p.aberta === l.unidade_id ? null : l.unidade_id)}
              >
                <td>{nomeCurto(l.nome)}</td>
                <td className="mudo">{l.acao_observada || 'abriu normalmente'}</td>
                <td>
                  <Nv n={l.nivel_esperado} />
                </td>
                <td className={l.nivel_regra === l.nivel_esperado ? 'certo' : 'errado'}>
                  <Nv n={l.nivel_regra} />
                </td>
                {p.comAgente && (
                  <td className={acertouAgente ? 'certo' : 'errado'}>
                    <Nv n={l.nivel_agente} />
                    {l.divergiu_da_regra && <span className="meta"> diverge da regra</span>}
                  </td>
                )}
                <td className="num mudo">{l.tiroteio_mais_perto_m != null ? `${l.tiroteio_mais_perto_m} m` : 'nenhum'}</td>
              </tr>
              {p.aberta === l.unidade_id && l.justificativa && (
                <tr className="justificativa">
                  <td colSpan={p.comAgente ? 6 : 5}>
                    {l.justificativa}
                    {l.motivo_da_divergencia ? ` Por que diverge: ${l.motivo_da_divergencia}` : ''}
                  </td>
                </tr>
              )}
            </Fragment>
          )
        })}
      </tbody>
    </table>
  )
}
