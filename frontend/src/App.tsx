import { useEffect, useMemo, useState } from 'react'
import { aoMudarMock, api, rotasMock, type Painel } from './api'
import { Mapa } from './Mapa'
import { Sala } from './Sala'
import { SalaPrototipo, varianteDaUrl } from './prototipo/SalaPrototipo'
import { distanciaM, hora, ir, lerRota, ROTULO_ORIGEM, temCoordenada, type Rota } from './util'
import { Validacao } from './Validacao'
import { Comando } from './comando/Comando'
import { Manifesto } from './comando/Manifesto'
import './comando/comando.css'


export default function App() {
  const [rota, setRota] = useState<Rota>(lerRota)
  useEffect(() => {
    const f = () => setRota(lerRota())
    window.addEventListener('hashchange', f)
    return () => window.removeEventListener('hashchange', f)
  }, [])
  return (
    <>
      <FaixaMock />
      {rota === 'comando' && <Comando />}
      {rota === 'manifesto' && <Manifesto />}
      {rota === 'capa' && <Capa />}
      {rota === 'sala' && (import.meta.env.DEV && varianteDaUrl() ? <SalaPrototipo /> : <Sala />)}
      {rota === 'validacao' && <Validacao />}
    </>
  )
}

/** Avisa, na tela, quais rotas ainda respondem com dados de exemplo. */
function FaixaMock() {
  const [rotas, setRotas] = useState<string[]>(rotasMock)
  useEffect(() => {
    const sair = aoMudarMock(setRotas)
    return () => {
      sair()
    }
  }, [])
  if (rotas.length === 0) return null
  return (
    <div className="faixa-mock" role="status">
      <b>Dados de exemplo</b> nestas rotas, que ainda não existem no backend: {rotas.join(', ')}
    </div>
  )
}

/* ------------------------------------------------------------------ capa */

function Capa() {
  const [painel, setPainel] = useState<Painel | null>(null)
  const [erro, setErro] = useState<string | null>(null)
  const [agora, setAgora] = useState(() => new Date().toISOString())

  useEffect(() => {
    api
      .painel()
      .then(setPainel)
      .catch((e: Error) => setErro(e.message))
    api
      .saude()
      .then((s) => setAgora(s.relogio.agora_local))
      .catch(() => {})
  }, [])

  const unidades = useMemo(() => (painel?.unidades ?? []).filter(temCoordenada), [painel])
  const tiros = painel?.tiroteios
  const perto = useMemo(
    () => (tiros ? unidades.filter((u) => tiros.some((t) => distanciaM(u, t) <= 1000)) : []),
    [tiros, unidades],
  )
  const centro: [number, number] = unidades.length
    ? [unidades.reduce((s, u) => s + u.lon, 0) / unidades.length, unidades.reduce((s, u) => s + u.lat, 0) / unidades.length]
    : [-43.33, -22.88]
  const origemTiros = tiros?.[0]?.origem ?? painel?.origem

  return (
    <main className="capa">
      <section className="capa-texto">
        <span className="capa-kicker">LEPV Rio · Linha de Evidências para Proteger Vidas · Programa Acesso · SMS Rio · Builders Day 1565 × Taicor</span>
        <h1>
          Hoje, <span className="hora">{hora(agora)}</span>. Rio de Janeiro.
        </h1>
        <p className="capa-dor">
          {!painel && !erro && 'Consultando o Fogo Cruzado…'}
          {tiros && tiros.length > 0 && (
            <>
              <b>{tiros.length} tiroteios</b> registrados hoje; <b>{perto.length} unidades de saúde</b> a menos de 1 km de algum
              deles.
            </>
          )}
          {painel && (!tiros || tiros.length === 0) && (
            <>
              Nenhum tiroteio registrado hoje até agora. Basta <b>um relato da equipe</b> para o agente começar a investigar.
            </>
          )}
        </p>
        {perto.length > 0 && (
          <ul className="capa-perto">
            {perto.slice(0, 5).map((u) => (
              <li key={u.id}>{u.nome}</li>
            ))}
          </ul>
        )}
        <p className="capa-lead">
          Quando há tiroteio perto, a gerente da Clínica da Família decide sozinha, por telefone e WhatsApp, se a unidade abre,
          adia ou fecha, e quem tinha atendimento fica sem resposta. O copiloto investiga com ela, propõe o nível do Programa
          Acesso, leva o paciente até uma unidade aberta e <b>só age no que é grave depois que ela aprova</b>.
        </p>
        {erro && <div className="erro-box">Não consegui falar com a API: {erro}</div>}
        <div className="capa-acoes">
          <button className="capa-cta" onClick={() => ir('sala')}>
            Entrar na sala do gerente (ao vivo) →
          </button>
          <button className="link claro" onClick={() => ir('validacao')}>
            Validação: replay de 24/01/2025
          </button>
        </div>
        <div className="capa-passos">
          <div>
            <b>1</b>A equipe manda um relato, ou o Fogo Cruzado registra um tiroteio perto de uma unidade.
          </div>
          <div>
            <b>2</b>O agente investiga, propõe o nível e o gerente aprova, muda ou descarta.
          </div>
          <div>
            <b>3</b>Quem tinha atendimento recebe a unidade aberta e como chegar. Pacientes e agenda desta demo são fictícios.
          </div>
        </div>
      </section>
      <section className="capa-mapa">
        <Mapa
          unidades={unidades.map((u) => ({ ...u, nivel: u.nivel, pendente: u.pendente }))}
          centro={centro}
          zoom={12.6}
          interativo={false}
        />
        <span className="capa-fonte">
          Unidades: CNES · Nível vigente de cada unidade às {hora(agora)}
          {origemTiros ? ` · Tiroteios: Fogo Cruzado (${ROTULO_ORIGEM[origemTiros] ?? origemTiros})` : ''}
        </span>
      </section>
    </main>
  )
}
