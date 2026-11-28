import { useCallback, useEffect, useState } from 'react'
import { api, type Placar } from './api'
import { hora, horaLiteral, ir, NIVEL_ROTULO } from './util'

/** Validação: replay de 24/01/2025 contra o gabarito da CNN. Dado histórico, relógio simulado. */
export function Validacao() {
  const [placar, setPlacar] = useState<Placar | null>(null)
  const [erro, setErro] = useState<string | null>(null)

  const ler = useCallback(
    () =>
      api
        .placar()
        .then(setPlacar)
        .catch((e: Error) => setErro(e.message)),
    [],
  )
  useEffect(() => {
    void ler()
  }, [ler])

  // enquanto o replay roda, acompanha o relógio simulado e o placar
  const rodando = placar?.status === 'rodando'
  useEffect(() => {
    if (!rodando) return
    const t = setInterval(() => void ler(), 700)
    return () => clearInterval(t)
  }, [rodando, ler])

  const rodar = async () => {
    setErro(null)
    try {
      await api.replayIniciar(60)
      await ler()
    } catch (e) {
      setErro((e as Error).message)
    }
  }

  const citadas = placar?.unidades.filter((u) => !u.controle) ?? []
  const controle = placar?.unidades.filter((u) => u.controle) ?? []
  const r = placar?.resumo

  return (
    <div className="validacao">
      <header className="barra">
        <button className="marca" onClick={() => ir('capa')}>
          Copiloto do Programa Acesso
        </button>
        <nav className="abas-topo">
          <button className="link" onClick={() => ir('sala')}>
            Sala do gerente · ao vivo
          </button>
          <span className="on">Validação 24/01/2025</span>
        </nav>
        <div className="relogio replay" title="Relógio simulado do replay">
          <span className="hora">{placar?.relogio_simulado ? horaLiteral(placar.relogio_simulado) : '--:--'}</span>
          <span className="data">24/01/2025</span>
          <span className="sim">relógio simulado</span>
        </div>
        <span className="selo-replay">replay · dado histórico</span>
        <span className="espaco" />
        <button className="btn primario" disabled={rodando} onClick={() => void rodar()}>
          {rodando ? 'Rodando o backtest…' : 'Rodar o backtest'}
        </button>
      </header>

      <main className="validacao-corpo">
        <h1>Como sabemos que funciona</h1>
        <p className="nota">
          Em 24/01/2025 a CNN Brasil publicou quais Clínicas da Família mudaram o funcionamento por causa de tiroteios: quatro adiaram a
          abertura (lemos como <b>alto</b>) e duas suspenderam as visitas (lemos como <b>médio</b>). O replay avança um relógio simulado
          até a abertura das unidades e roda a regra-guarda e o agente com os tiroteios daquele dia. As unidades vizinhas não citadas são o
          controle e deveriam ficar em baixo. A equivalência entre o que a reportagem conta e os níveis é inferência do time.
        </p>
        {erro && <div className="erro-box">{erro}</div>}
        {placar && (
          <>
            <p className="executado">
              {placar.status === 'nunca_rodou' && 'O backtest ainda não rodou neste servidor. Clique em "Rodar o backtest".'}
              {placar.status === 'rodando' && `Rodando: relógio simulado em ${horaLiteral(placar.relogio_simulado)} de 24/01/2025.`}
              {placar.status === 'concluido' && placar.executado_em && `Executado às ${hora(placar.executado_em)} de hoje.`}
              {' '}Fonte do gabarito: {placar.fonte_gabarito}
            </p>
            {r && (
              <div className="placares">
                <div className="placar">
                  <b>
                    {r.regra_acertos}/{r.citadas}
                  </b>
                  regra-guarda × gabarito (unidades citadas)
                </div>
                <div className="placar">
                  <b>{placar.status === 'nunca_rodou' ? '–' : `${r.agente_acertos}/${r.citadas}`}</b>
                  agente × gabarito (unidades citadas)
                </div>
                <div className="placar">
                  <b>
                    {r.controle_regra_baixo}/{r.controle} · {placar.status === 'nunca_rodou' ? '–' : r.controle_agente_baixo}/{r.controle}
                  </b>
                  controle em baixo (regra · agente)
                </div>
              </div>
            )}
            <table className="tabela">
              <thead>
                <tr>
                  <th>Unidade</th>
                  <th>Gabarito</th>
                  <th>Regra-guarda</th>
                  <th>Agente</th>
                </tr>
              </thead>
              <tbody>
                {[...citadas, ...controle].map((u) => (
                  <tr key={u.unidade_id} className={u.controle ? 'controle' : ''}>
                    <td>
                      {u.nome}
                      {u.controle ? <span className="sutil"> · controle</span> : ''}
                    </td>
                    <td>
                      <span className={`tag ${u.esperado}`}>{NIVEL_ROTULO[u.esperado]}</span>
                    </td>
                    <td>
                      <span className={`tag ${u.regra}`}>{NIVEL_ROTULO[u.regra]}</span> {u.acertou_regra ? '✓' : '✗'}
                    </td>
                    <td>
                      {u.agente ? (
                        <>
                          <span className={`tag ${u.agente}`}>{NIVEL_ROTULO[u.agente]}</span> {u.acertou_agente ? '✓' : '✗'}
                        </>
                      ) : (
                        '–'
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {placar.erros.length > 0 && (
              <>
                <h2>Erros</h2>
                <ul className="erros">
                  {placar.erros.map((e, i) => (
                    <li key={i}>
                      <b>{e.quem === 'regra' ? 'Regra-guarda' : 'Agente'}</b> em {e.nome}: esperado {NIVEL_ROTULO[e.esperado]}, deu{' '}
                      {e.obtido ? NIVEL_ROTULO[e.obtido] : 'nada'}.{e.comentario ? ` ${e.comentario}` : ''}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </>
        )}
        <p className="nota">
          A rota sugerida ao paciente é sempre calculada para o horário real de agora: o Google não devolve a rede de ônibus de uma data
          passada. <a href={api.decisoesCsv()}>Baixar decisoes.csv</a> com cada aprovação, mudança ou descarte, quem decidiu e o modelo usado.
        </p>
      </main>
    </div>
  )
}
