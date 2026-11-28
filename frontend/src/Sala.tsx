import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  acompanhar,
  api,
  type AgendaUnidade,
  NIVEIS,
  type Aviso,
  type Decisao,
  type DecisaoDetalhe,
  type Oferta,
  type EventoStream,
  type Nivel,
  type Painel,
  type PainelUnidade,
  type Passo,
  type Pendencia,
  type StatusExecucao,
} from './api'
import { MapaComando } from './comando/Comando'
import { dados, type RiscoUnidade, type RotaMapa, type TiroteioMapa, type UnidadeMapa } from './comando/dados'
import { useTema } from './comando/tema'
import { fraseDeEspera, frasePasso } from './frases'
import { LigacaoAgendada, nivelVigente, useRecargaLigacao } from './LigacaoAgendada'
import { apiUrl } from './lib/api'
import './sala.css'
import { distanciaM, filtrarPorClinica, gravarGerente, hora, ir, lerGerente, NIVEL_EFEITO, NIVEL_ROTULO, nomeCurto, ROTULO_ORIGEM, temCoordenada } from './util'

type Aba = 'decisoes' | 'pendencias' | 'agenda' | 'relato' | 'avisos'

interface ExecucaoAoVivo {
  id: string
  passos: Passo[]
  status: StatusExecucao
  resumo?: string
}

/** Minutos desde a meia-noite de um ISO com fuso, na hora local do Rio. */
function minutoDe(iso: string): number {
  const [h, m] = hora(iso).split(':').map(Number)
  return (h || 0) * 60 + (m || 0)
}

const LARGURA_PADRAO = 440
const LARGURA_MIN = 340
const CHAVE_LARGURA = 'sl-painel-largura'

/** Largura que cabe: nem estreita demais para ler, nem cobrindo o mapa. */
function limitarLargura(px: number): number {
  const max = Math.max(LARGURA_MIN, Math.min(900, window.innerWidth - 360))
  return Math.round(Math.min(max, Math.max(LARGURA_MIN, px)))
}

function lerLargura(): number {
  try {
    const n = Number(localStorage.getItem(CHAVE_LARGURA))
    return n > 0 ? limitarLargura(n) : LARGURA_PADRAO
  } catch {
    return LARGURA_PADRAO
  }
}

/** Atenção primária: Clínica da Família e Centro Municipal de Saúde, as unidades que recebem decisão. */
function atencaoPrimaria(nome: string): boolean {
  const n = ` ${nome.normalize('NFD').replace(/\p{M}/gu, '').toUpperCase()} `
  return [' CF ', ' CMS ', 'CLINICA DA FAMILIA', 'CENTRO MUNICIPAL DE SAUDE'].some((m) => n.includes(m))
}

const CHAVE_EMAILS = 'lepv-sim-emails'
function lerEmailsDaSimulacao(): string {
  try {
    return localStorage.getItem(CHAVE_EMAILS) ?? ''
  } catch {
    return ''
  }
}
function gravarEmailsDaSimulacao(v: string) {
  try {
    localStorage.setItem(CHAVE_EMAILS, v)
  } catch {
    /* sem armazenamento: vale só nesta visita */
  }
}

/** A Sala em modo simulação (aba Validação): mesma tela, sobre o banco e o relógio de uma simulação de 24/01/2025. */
export interface SimulacaoNaSala {
  unidadeId: string
  execucaoId?: string
  aoSair: () => void
}

/** A Sala na aba Validação antes de simular: a mesma tela, com o botão que volta a 24/01/2025. */
export interface AntesDeSimular {
  simular: (clinicaEscolhida: string) => void
  ocupado: boolean
  erro: string | null
}

export function Sala({
  simulacao,
  antes,
  verPlacar,
}: { simulacao?: SimulacaoNaSala; antes?: AntesDeSimular; verPlacar?: () => void } = {}) {
  const naValidacao = !!simulacao || !!antes
  const [largura, setLargura] = useState(lerLargura)
  const [arrastando, setArrastando] = useState(false)
  // o mapa encolhe para um quadrado no canto superior esquerdo e o painel ocupa o resto
  const [mapaPequeno, setMapaPequeno] = useState(() => {
    try {
      return localStorage.getItem('sl-mapa-pequeno') === '1'
    } catch {
      return false
    }
  })
  // a câmera só recentra depois que o mapa termina de mudar de tamanho
  const [mapaAssentado, setMapaAssentado] = useState(mapaPequeno)
  useEffect(() => {
    const t = setTimeout(() => {
      setMapaAssentado(mapaPequeno)
    }, 400)
    return () => clearTimeout(t)
  }, [mapaPequeno])
  const alternarMapa = () => {
    setMapaPequeno((v) => {
      try {
        localStorage.setItem('sl-mapa-pequeno', v ? '0' : '1')
      } catch {
        /* sem armazenamento */
      }
      return !v
    })
  }
  const guardarLargura = (px: number) => {
    const l = limitarLargura(px)
    setLargura(l)
    try {
      localStorage.setItem(CHAVE_LARGURA, String(l))
    } catch {
      /* sem armazenamento: vale só nesta visita */
    }
  }
  const { tema, alternar } = useTema()
  const [painel, setPainel] = useState<Painel | null>(null)
  const [pendencias, setPendencias] = useState<Pendencia[]>([])
  const [avisos, setAvisos] = useState<Aviso[]>([])
  const [erro, setErro] = useState<string | null>(null)
  // a gerente se identifica pela clínica; o que fica guardado no navegador é o id da unidade
  const [clinica, setClinica] = useState(() => simulacao?.unidadeId ?? lerGerente())
  const [aba, setAba] = useState<Aba>('decisoes')
  const [selecionada, setSelecionada] = useState<string | undefined>(simulacao?.unidadeId)
  const [exec, setExec] = useState<ExecucaoAoVivo | null>(null)
  const [celular, setCelular] = useState<Aviso | null>(null)
  const [relogio, setRelogio] = useState<string>(() => new Date().toISOString())

  const recarregar = useCallback(async () => {
    try {
      const [p, pe, av] = await Promise.all([api.painel(), api.pendencias(), api.avisos()])
      setPainel(p)
      setPendencias(pe.filter((x) => !x.resposta))
      setAvisos(av)
      return { avisos: av, painel: p }
    } catch (e) {
      setErro((e as Error).message)
      return null
    }
  }, [])

  useEffect(() => {
    void recarregar()
    const t = setInterval(() => void recarregar(), 8000)
    return () => clearInterval(t)
  }, [recarregar])

  useEffect(() => {
    const ler = () =>
      api
        .saude()
        .then((s) => setRelogio(s.relogio.agora_local))
        .catch(() => setRelogio(new Date().toISOString()))
    ler()
    const t = setInterval(ler, 30000)
    return () => clearInterval(t)
  }, [])

  // trilha ao vivo da execução atual
  // na simulação, quem apresenta pode receber os avisos de verdade: os e-mails ficam só neste navegador
  const [emails, setEmails] = useState(lerEmailsDaSimulacao)
  const emailsAtuais = useRef(emails)
  useEffect(() => {
    emailsAtuais.current = emails
  }, [emails])
  const [envio, setEnvio] = useState('')
  const enviarPorEmail = useCallback(async (execucaoId: string) => {
    const lista = emailsAtuais.current.split(/[,;\s]+/).filter((e) => e.includes('@'))
    if (lista.length === 0) return
    setEnvio('enviando os avisos por e-mail…')
    let enviados = 0
    let motivo = ''
    for (const email of lista) {
      try {
        const r = await fetch(apiUrl(`/execucoes/${encodeURIComponent(execucaoId)}/enviar-avisos`), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email }),
        })
        const j = (await r.json()) as { ok?: boolean; motivo?: string; detail?: unknown }
        if (j.ok) enviados += 1
        else motivo = j.motivo || String(j.detail ?? '') || motivo
      } catch {
        motivo = 'sem conexão com o servidor'
      }
    }
    setEnvio(enviados ? `avisos enviados para ${enviados} ${enviados === 1 ? 'e-mail' : 'e-mails'}` : `e-mail não enviado: ${motivo}`)
  }, [])

  const emSimulacao = !!simulacao
  const fechar = useRef<() => void>(() => {})
  const seguir = useCallback(
    (id: string) => {
      fechar.current()
      setExec({ id, passos: [], status: 'rodando' })
      setAba('pendencias') // a conversa com o agente acontece numa aba só
      fechar.current = acompanhar(
        id,
        (ev: EventoStream) => {
          if (ev.tipo === 'passo') {
            setExec((e) => (e && e.id === id ? { ...e, passos: [...e.passos.filter((p) => p.ordem !== ev.passo.ordem), ev.passo] } : e))
            return
          }
          setExec((e) => (e && e.id === id ? { ...e, status: ev.status, resumo: ev.resumo } : e))
          void recarregar().then((r) => {
            if (ev.tipo !== 'fim' || !r) return
            if (emSimulacao && ev.status === 'concluida' && r.avisos.some((a) => a.execucao_id === id)) void enviarPorEmail(id)
            const doPaciente = r.avisos.find((a) => a.execucao_id === id && a.publico === 'paciente')
            if (doPaciente) setCelular(doPaciente)
            // a análise terminou com proposta: leva a gerente à decisão, com a que espera aprovação em foco
            const propostas = r.painel.decisoes.filter((d) => d.execucao_id === id)
            if (propostas.length === 0 || ev.status === 'aguardando_humano') return
            const aDecidir = propostas.find((d) => d.status === 'pendente_aprovacao' || d.status === 'revisao_manual')
            setSelecionada((aDecidir ?? propostas[0]).unidade_id)
            setAba('decisoes')
          })
          if (ev.status === 'aguardando_humano') setAba('pendencias')
        },
        (msg) => setErro(msg),
      )
    },
    [recarregar, emSimulacao, enviarPorEmail],
  )
  useEffect(() => () => fechar.current(), [])
  // na simulação, a investigação já começou quando a sala abre: a trilha acompanha desde o primeiro passo
  const execInicial = simulacao?.execucaoId
  useEffect(() => {
    if (execInicial) seguir(execInicial)
  }, [execInicial, seguir])

  const [base, setBase] = useState<UnidadeMapa[]>([])
  useEffect(() => {
    dados
      .unidades()
      .then((r) => setBase(r.unidades))
      .catch(() => {})
  }, [])
  const coordPorId = useMemo(() => new Map(base.map((u) => [u.id, u])), [base])
  // O /painel pode vir sem coordenadas: completa com a base do mapa.
  const unidades = useMemo<PainelUnidade[]>(
    () =>
      (painel?.unidades ?? []).map((u) => {
        const c = coordPorId.get(u.id)
        return temCoordenada(u) || !c ? u : { ...u, lat: c.lat, lon: c.lon }
      }),
    [painel, coordPorId],
  )
  const porId = useMemo(() => {
    const m = new Map<string, PainelUnidade>()
    for (const b of base) m.set(b.id, { id: b.id, nome: b.nome, lat: b.lat, lon: b.lon, hora_abertura: b.hora_abertura, servicos: b.servicos, nivel: null, status: null, decisao_id: null, pendente: false })
    for (const u of unidades) m.set(u.id, { ...m.get(u.id), ...u, lat: u.lat ?? m.get(u.id)?.lat, lon: u.lon ?? m.get(u.id)?.lon })
    return m
  }, [base, unidades])
  const clinicas = useMemo(
    () =>
      [...porId.values()]
        .filter((u) => atencaoPrimaria(u.nome))
        .map((u) => ({ id: u.id, nome: nomeCurto(u.nome) }))
        .sort((a, b) => a.nome.localeCompare(b.nome, 'pt-BR')),
    [porId],
  )
  // o nome que vai para o registro de cada decisão
  const gerente = useMemo(() => {
    const u = clinicas.find((c) => c.id === clinica)
    return u ? `Gerente · ${u.nome}`.slice(0, 120) : ''
  }, [clinicas, clinica])
  const decisoes = useMemo(() => painel?.decisoes ?? [], [painel])
  // com a clínica escolhida em "Gerente de", as abas mostram só o que é dela; o mapa segue com a cidade toda
  const minha = clinicas.some((c) => c.id === clinica) ? clinica : ''
  const nomeMinha = clinicas.find((c) => c.id === minha)?.nome
  const decisoesVistas = useMemo(() => filtrarPorClinica(decisoes, minha), [decisoes, minha])
  const pendenciasVistas = useMemo(() => filtrarPorClinica(pendencias, minha), [pendencias, minha])
  const avisosVistos = useMemo(() => filtrarPorClinica(avisos, minha), [avisos, minha])
  const unidadeAgenda = minha || selecionada
  const pendentesAprov = decisoesVistas.filter((d) => d.status === 'pendente_aprovacao' || d.status === 'revisao_manual')

  const decisaoSel =
    decisoes.find((d) => d.unidade_id === selecionada && (d.status === 'pendente_aprovacao' || d.status === 'revisao_manual')) ??
    decisoes.find((d) => d.unidade_id === selecionada)
  const unidadeSel = selecionada ? porId.get(selecionada) : undefined
  const evidencias = useMemo(() => {
    if (!decisaoSel?.ids_tiroteios?.length) return []
    const ids = new Set(decisaoSel.ids_tiroteios)
    return (painel?.tiroteios ?? []).filter((t) => ids.has(t.id))
  }, [decisaoSel, painel])

  const contagem = useMemo(() => {
    const c: Record<Nivel, number> = { baixo: 0, medio: 0, alto: 0, critico: 0 }
    unidades.forEach((u) => (c[u.nivel ?? 'baixo'] += 1))
    return c
  }, [unidades])

  const semGerente = !gerente.trim()
  const acao = useCallback(
    async (f: () => Promise<{ execucao_id?: string }>) => {
      setErro(null)
      try {
        const r = await f()
        await recarregar()
        if (r.execucao_id) seguir(r.execucao_id)
      } catch (e) {
        setErro((e as Error).message)
      }
    },
    [recarregar, seguir],
  )

  // ---- o mesmo mapa do comando, alimentado pelo painel
  const centro: [number, number] = useMemo(() => {
    const cs = unidades.filter(temCoordenada)
    return cs.length ? [cs.reduce((s, u) => s + u.lon, 0) / cs.length, cs.reduce((s, u) => s + u.lat, 0) / cs.length] : [-43.36, -22.9]
  }, [unidades])
  const unidadesMapa = base
  const riscoMapa = useMemo<Record<string, RiscoUnidade>>(() => {
    const r: Record<string, RiscoUnidade> = {}
    const pinta = (id: string, nivel: Nivel) => (r[id] = { unidade_id: id, nivel, regra_id: '', descricao: '', evidencias: [] })
    for (const u of unidades) if (u.nivel) pinta(u.id, u.nivel)
    for (const d of decisoes) if (d.status === 'vigente' || d.status === 'pendente_aprovacao' || d.status === 'revisao_manual') pinta(d.unidade_id, d.nivel)
    return r
  }, [unidades, decisoes])
  const tirosMapa = useMemo<TiroteioMapa[]>(
    () => evidencias.map((t) => ({ id: t.id, quando: t.quando, lat: t.lat, lon: t.lon, acao_policial: t.acao_policial, vitimas: t.vitimas })),
    [evidencias],
  )
  const rotaMapa = useMemo<RotaMapa | null>(() => {
    if (!celular?.unidade_destino_id) return null
    const de = porId.get(celular.unidade_id)
    const para = porId.get(celular.unidade_destino_id)
    if (!de || !para || !temCoordenada(de) || !temCoordenada(para)) return null
    return {
      origem_unidade: { id: de.id, nome: de.nome, lat: de.lat, lon: de.lon },
      destino_unidade: { id: para.id, nome: para.nome, lat: para.lat, lon: para.lon },
      duracao_min: celular.rota?.duracao_min ?? 0,
      resumo: celular.rota?.resumo ?? '',
      linha: null,
      geometria: [
        [de.lon, de.lat],
        [para.lon, para.lat],
      ],
      origem: celular.rota?.origem ?? 'simulado',
    }
  }, [celular, porId])
  const camera = useMemo(() => {
    const u = selecionada ? porId.get(selecionada) : undefined
    const alvo: [number, number] = u && temCoordenada(u) ? [u.lon, u.lat] : centro
    const zoom = u ? 14.6 : unidades.some(temCoordenada) ? 13.2 : 10.4
    // no quadrado pequeno o mapa recentra e abre um pouco, para caber a vizinhança
    return { center: alvo, zoom: mapaAssentado ? zoom - 1 : zoom, padding: { left: 0, top: 0, right: 0, bottom: 0 } }
  }, [selecionada, porId, centro, unidades, mapaAssentado])

  return (
    <div className={`sl${arrastando ? ' arrastando' : ''}${mapaPequeno ? ' mapa-pequeno' : ''}${naValidacao ? ' simulando' : ''}`} data-tema={tema} style={{ ['--sl-painel' as string]: `${largura}px` }}>
      <header className="sl-topo">
        <button className="sl-marca" onClick={() => ir('manifesto')}>
          LEPV Rio
          <b className="ponto" />
        </button>
        <nav className="sl-nav">
          <button
            className={naValidacao ? '' : 'ativo'}
            onClick={() => {
              if (naValidacao) ir('sala')
            }}
          >
            Sala da gerente
          </button>
          <button className={naValidacao ? 'ativo' : ''} onClick={() => ir('validacao')}>
            Validação
          </button>
        </nav>
        <div className="sl-relogio" title="Relógio do backend">
          <i className="vivo" />
          <span>{hora(relogio)}</span>
          <small>{simulacao ? 'simulado' : 'ao vivo'}</small>
        </div>
        <span className="sl-espaco" />
        <label className="sl-gerente">
          <span>Gerente de</span>
          <select
            value={clinicas.some((c) => c.id === clinica) ? clinica : ''}
            name="clinica"
            title="A clínica escolhida vai para o registro de cada decisão"
            onChange={(e) => {
              setClinica(e.target.value)
              if (!simulacao) gravarGerente(e.target.value)
              if (e.target.value) setSelecionada(e.target.value)
            }}
          >
            <option value="">{clinicas.length ? 'escolha sua clínica' : 'carregando clínicas…'}</option>
            {clinicas.map((c) => (
              <option key={c.id} value={c.id}>
                {c.nome}
              </option>
            ))}
          </select>
        </label>
        {antes && (
          <button className="sl-btn primario" disabled={antes.ocupado} onClick={() => antes.simular(clinica)}>
            {antes.ocupado ? 'Abrindo 24/01/2025' : 'Simular 24/01/2025'}
          </button>
        )}
        <button
          className={antes ? 'sl-btn' : 'sl-btn primario'}
          disabled={exec?.status === 'rodando' || (!!selecionada && semGerente)}
          title={selecionada && semGerente ? 'Escolha sua clínica para pedir a avaliação' : ''}
          onClick={() =>
            selecionada ? void acao(() => api.avaliar(selecionada, gerente.trim())) : setAba('relato')
          }
        >
          {exec?.status === 'rodando' ? 'Agente investigando' : selecionada ? 'Avaliar esta unidade' : 'Novo relato'}
        </button>
        <button className="sl-tema" onClick={alternar} aria-label="Alternar tema">
          {tema === 'escuro' ? 'claro' : 'escuro'}
        </button>
      </header>
      {simulacao && (
        <div className="sl-faixa-sim" role="status">
          <b>SIMULAÇÃO</b> · sexta, 24/01/2025 · {hora(relogio)} · relógio simulado e parado · tiroteios: dado histórico do Fogo Cruzado ·
          pacientes fictícios · o agente roda agora, sem saber o que aconteceu depois
          <button onClick={simulacao.aoSair}>sair da simulação</button>
          <label className="emails">
            receber os avisos em
            <input
              value={emails}
              onChange={(e) => {
                setEmails(e.target.value)
                gravarEmailsDaSimulacao(e.target.value)
              }}
              placeholder="e-mails, separados por vírgula"
              aria-label="E-mails que recebem os avisos desta simulação"
            />
          </label>
          {envio && <span> · {envio}</span>}
          {verPlacar && <button onClick={verPlacar}>placar do dia</button>}
        </div>
      )}
      {antes && (
        <div className="sl-faixa-sim" role="status">
          <b>VALIDAÇÃO</b> · agora a sala mostra o Rio ao vivo. <b>Simular 24/01/2025</b> põe esta mesma sala às 06:40 daquela sexta, com os
          tiroteios reais do Fogo Cruzado até essa hora e pacientes fictícios; o agente investiga de verdade e você decide como gerente
          <button disabled={antes.ocupado} onClick={() => antes.simular(clinica)}>
            {antes.ocupado ? 'abrindo…' : 'simular'}
          </button>
          {verPlacar && <button onClick={verPlacar}>placar do dia</button>}
          {antes.erro && <span className="erro"> · {antes.erro}</span>}
        </div>
      )}

      <section className="sl-palco">
        <button
          className="sl-encolher"
          onClick={alternarMapa}
          aria-pressed={mapaPequeno}
          title={mapaPequeno ? 'Ampliar o mapa' : 'Encolher o mapa para o canto'}
        >
          {mapaPequeno ? '⤢ Ampliar mapa' : '⤡ Encolher mapa'}
        </button>
        <MapaComando
          tema={tema}
          unidades={unidadesMapa}
          tiros={tirosMapa}
          agenda={[]}
          risco={riscoMapa}
          min={minutoDe(relogio)}
          rota={rotaMapa}
          tocando={false}
          selecionado={selecionada}
          onSelecionar={(s) => {
            if (s?.tipo === 'unidade') {
              setSelecionada(s.id)
              setAba('decisoes')
              // clicar numa clínica do mapa também troca o filtro "Gerente de"
              if (clinicas.some((c) => c.id === s.id)) {
                setClinica(s.id)
                if (!simulacao) gravarGerente(s.id)
              }
            }
          }}
          camera={camera}
          tamanho={mapaAssentado}
        />

        <div className="sl-kpis">
          <div className={pendentesAprov.length ? 'destaque' : ''}>
            <b>{pendentesAprov.length}</b>
            <span>esperando você</span>
          </div>
          <div>
            <b>{contagem.alto + contagem.critico}</b>
            <span>em alto ou crítico</span>
          </div>
          <div>
            <b>{contagem.medio}</b>
            <span>em médio</span>
          </div>
        </div>

        <ul className="sl-legenda">
          {NIVEIS.map((n) => (
            <li key={n} title={NIVEL_EFEITO[n]}>
              <i className={`sl-dot ${n}`} />
              {NIVEL_ROTULO[n]}
            </li>
          ))}
          {evidencias.length > 0 && (
            <li>
              <i className="sl-dot tiro" />
              tiroteio citado
            </li>
          )}
        </ul>

        {celular && <Celular aviso={celular} onFechar={() => setCelular(null)} />}
      </section>

      <aside className="sl-painel">
        <div
          className="sl-alca"
          role="separator"
          aria-orientation="vertical"
          aria-label="Largura do painel: arraste ou use as setas"
          aria-valuenow={largura}
          aria-valuemin={LARGURA_MIN}
          tabIndex={0}
          title="Arraste para mudar a largura. Dois cliques voltam ao padrão."
          onPointerDown={(e) => {
            e.preventDefault()
            e.currentTarget.setPointerCapture(e.pointerId)
            setArrastando(true)
          }}
          onPointerMove={(e) => {
            if (arrastando) guardarLargura(window.innerWidth - e.clientX)
          }}
          onPointerUp={() => setArrastando(false)}
          onPointerCancel={() => setArrastando(false)}
          onDoubleClick={() => guardarLargura(LARGURA_PADRAO)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowLeft') guardarLargura(largura + 24)
            else if (e.key === 'ArrowRight') guardarLargura(largura - 24)
            else return
            e.preventDefault()
          }}
        />
        <div className="sl-abas" role="tablist">
          <BotaoAba aba="decisoes" atual={aba} setAba={setAba} rotulo="Decisões" n={pendentesAprov.length} />
          <BotaoAba aba="pendencias" atual={aba} setAba={setAba} rotulo={exec?.status === 'rodando' ? 'Agente · trabalhando' : 'Agente'} n={pendenciasVistas.length} alerta />
          <BotaoAba aba="agenda" atual={aba} setAba={setAba} rotulo="Agenda" />
          <BotaoAba aba="relato" atual={aba} setAba={setAba} rotulo="Relato" />
          <BotaoAba aba="avisos" atual={aba} setAba={setAba} rotulo="Caixa de saída" n={avisosVistos.length} />
        </div>

        <div className="sl-lista">
          {erro && (
            <button className="sl-erro" onClick={() => setErro(null)}>
              {erro}
            </button>
          )}

          {nomeMinha && <p className="sl-ajuda">Mostrando só {nomeMinha}. Para ver todas as unidades, limpe o campo "Gerente de"</p>}

          {aba === 'decisoes' && (
            <>
              {unidadeSel && !decisaoSel && (!minha || selecionada === minha) && (
                <p className="sl-vazio">
                  {nomeCurto(unidadeSel.nome)} não tem decisão hoje. Mande um relato da equipe ou peça a avaliação desta unidade
                </p>
              )}
              {decisoesVistas.length === 0 && !(unidadeSel && !decisaoSel && selecionada === minha) && (
                <Vazio
                  titulo="Nenhuma decisão hoje"
                  texto="O agente propõe um nível quando há tiroteio perto de uma unidade ou quando a equipe manda um relato. Médio ele executa sozinho; alto e crítico esperam você aqui"
                  acao={{ rotulo: 'Escrever um relato', fazer: () => setAba('relato') }}
                />
              )}
              {decisoesVistas.map((d) => (
                <CartaoDecisao
                  key={d.id}
                  d={d}
                  unidade={porId.get(d.unidade_id)}
                  tiroteios={painel?.tiroteios ?? []}
                  ativo={d.unidade_id === selecionada}
                  semGerente={semGerente}
                  onFocar={() => setSelecionada(d.unidade_id)}
                  onAprovar={() => void acao(() => api.aprovar(d.id, gerente.trim()))}
                  onMudar={(n, motivo) => void acao(() => api.mudar(d.id, n, motivo, gerente.trim()))}
                  onDescartar={(motivo) => void acao(() => api.descartar(d.id, motivo, gerente.trim()))}
                  onVerTrilha={() => seguir(d.execucao_id)}
                />
              ))}
            </>
          )}

          {aba === 'pendencias' && (
            <>
              {/* uma aba só para o que o agente faz e o que ele pergunta */}
              {!exec && pendenciasVistas.length === 0 && (
                <Vazio
                  titulo="O agente não está trabalhando agora"
                  texto="Quando ele investigar uma unidade, cada passo aparece aqui, em ordem. Se precisar de você, a pergunta vem no fim da conversa, com o campo para responder"
                  acao={{ rotulo: 'Escrever um relato', fazer: () => setAba('relato') }}
                />
              )}
              <Trilha exec={exec} porId={porId} onFechar={() => setExec(null)} />
              {pendenciasVistas
                .filter((p) => p.execucao_id === exec?.id)
                .map((p) => (
                  <CartaoPendencia
                    key={p.id}
                    p={p}
                    nome={p.unidade_nome ?? porId.get(p.unidade_id)?.nome ?? p.unidade_id}
                    semGerente={semGerente}
                    onResponder={(resposta) =>
                      void acao(async () => {
                        const r = await api.responder(p.id, gerente.trim(), resposta)
                        return { execucao_id: r.execucao_id ?? p.execucao_id }
                      })
                    }
                  />
                ))}
              {pendenciasVistas.some((p) => p.execucao_id !== exec?.id) && (
                <p className="sl-ajuda">{exec ? 'Outras perguntas esperando você' : 'O agente pausou e espera a sua resposta para continuar'}</p>
              )}
              {pendenciasVistas
                .filter((p) => p.execucao_id !== exec?.id)
                .map((p) => (
                  <CartaoPendencia
                    key={p.id}
                    p={p}
                    nome={p.unidade_nome ?? porId.get(p.unidade_id)?.nome ?? p.unidade_id}
                    semGerente={semGerente}
                    onResponder={(resposta) =>
                      void acao(async () => {
                        const r = await api.responder(p.id, gerente.trim(), resposta)
                        return { execucao_id: r.execucao_id ?? p.execucao_id }
                      })
                    }
                  />
                ))}
            </>
          )}

          {aba === 'relato' && (
            <Relato
              key={minha}
              unidades={minha ? [...porId.values()].filter((u) => u.id === minha) : [...porId.values()]}
              inicial={minha || selecionada}
              ocupado={exec?.status === 'rodando'}
              onEnviar={(uid, texto) => {
                setSelecionada(uid)
                void acao(() => api.relato(uid, texto, gerente.trim() || undefined))
              }}
            />
          )}

          {aba === 'agenda' && <Agenda unidadeId={unidadeAgenda} nome={unidadeAgenda ? porId.get(unidadeAgenda)?.nome : undefined} recarga={avisos.length + decisoes.length} nivel={nivelVigente(unidadeAgenda, decisoes, unidadeAgenda ? porId.get(unidadeAgenda) : undefined)} />}

          {aba === 'avisos' && <CaixaSaida avisos={avisosVistos} porId={porId} onAbrir={setCelular} />}
        </div>
      </aside>
    </div>
  )
}

function Vazio(p: { titulo: string; texto: string; acao?: { rotulo: string; fazer: () => void } }) {
  return (
    <div className="sl-vazio-bloco">
      <h3>{p.titulo}</h3>
      <p>{p.texto}</p>
      {p.acao && (
        <button className="sl-btn" onClick={p.acao.fazer}>
          {p.acao.rotulo}
        </button>
      )}
    </div>
  )
}

function BotaoAba(p: { aba: Aba; atual: Aba; setAba: (a: Aba) => void; rotulo: string; n?: number; alerta?: boolean }) {
  return (
    <button role="tab" aria-selected={p.aba === p.atual} className={p.aba === p.atual ? 'on' : ''} onClick={() => p.setAba(p.aba)}>
      {p.rotulo}
      {p.n ? <span className={`n${p.alerta ? ' urgente' : ''}`}>{p.n}</span> : null}
    </button>
  )
}

/* -------------------------------------------------------------- trilha */

function Trilha({ exec, porId, onFechar }: { exec: ExecucaoAoVivo | null; porId: Map<string, PainelUnidade>; onFechar: () => void }) {
  const fim = useRef<HTMLDivElement>(null)
  useEffect(() => {
    fim.current?.scrollIntoView({ block: 'nearest' })
  }, [exec?.passos.length])
  if (!exec) return null
  const modelos = [...new Set(exec.passos.map((p) => p.modelo).filter(Boolean))]
  const passos = [...exec.passos].sort((a, b) => a.ordem - b.ordem)
  const espera = fraseDeEspera(exec.status, passos.length)
  return (
    <div className="sl-trilha" aria-live="polite">
      <header>
        <strong>O que o agente está fazendo</strong>
        <span className={`estado ${exec.status}`}>
          {exec.status === 'rodando' && <i className="vivo" />}
          {ROTULO_STATUS[exec.status] ?? exec.status}
        </span>
        <button className="fechar" onClick={onFechar} aria-label="Fechar trilha">
          ×
        </button>
      </header>
      <ol>
        {passos.map((p) => {
          const f = frasePasso(p, (id) => porId.get(id)?.nome)
          return (
            <li key={p.ordem} className={p.erro ? 'erro' : ''}>
              <span className="icone" aria-hidden="true">
                {f.icone}
              </span>
              <div>
                <div className="frase">{f.texto}</div>
                {f.detalhe && <div className="detalhe">{f.detalhe}</div>}
                <details>
                  <summary>
                    passo {p.fase ? `${p.fase}${p.ordem}` : p.ordem} · {p.ferramenta}
                    {p.origem ? ` · ${ROTULO_ORIGEM[p.origem] ?? p.origem}` : ''} · {p.duracao_ms} ms
                  </summary>
                  <pre>
                    {`entrada: ${JSON.stringify(p.entrada)}
saída: ${p.saida.slice(0, 1200)}`}
                  </pre>
                </details>
              </div>
            </li>
          )
        })}
        {espera && (
          <li className="espera">
            <span className="icone" aria-hidden="true">
              …
            </span>
            <div className="frase">{espera}</div>
          </li>
        )}
      </ol>
      {exec.resumo && <p className="resumo">{exec.resumo}</p>}
      {modelos.length > 0 && <p className="meta modelos">Modelo: {modelos.join(', ')}</p>}
      <div ref={fim} />
    </div>
  )
}

const ROTULO_STATUS: Record<string, string> = {
  rodando: 'investigando',
  aguardando_humano: 'esperando a sua resposta',
  concluida: 'concluída',
  revisao_manual: 'caiu em revisão manual',
}

/* -------------------------------------------------------------- decisão */

const ROTULO_DECISAO: Record<string, string> = {
  vigente: 'Vigente',
  pendente_aprovacao: 'Esperando aprovação',
  revisao_manual: 'Revisão manual',
  substituida: 'Substituída',
  descartada: 'Descartada',
}

function CartaoDecisao(props: {
  d: Decisao
  unidade?: PainelUnidade
  tiroteios: { id: string; quando: string; lat: number; lon: number; acao_policial: boolean; vitimas: number }[]
  ativo: boolean
  semGerente: boolean
  onFocar: () => void
  onAprovar: () => void
  onMudar: (n: Nivel, motivo: string) => void
  onDescartar: (motivo: string) => void
  onVerTrilha: () => void
}) {
  const { d, unidade } = props
  const [modo, setModo] = useState<'nada' | 'mudar' | 'descartar'>('nada')
  const [nivel, setNivel] = useState<Nivel>(d.nivel)
  const [motivo, setMotivo] = useState('')
  const [detalhe, setDetalhe] = useState<DecisaoDetalhe | null>(null)
  const aberta = d.status === 'pendente_aprovacao' || d.status === 'revisao_manual'
  const nome = d.unidade_nome ?? unidade?.nome ?? d.unidade_id
  const evid = props.tiroteios.filter((t) => d.ids_tiroteios?.includes(t.id))
  const distancias = unidade && temCoordenada(unidade) ? evid.map((t) => `${Math.round(distanciaM(unidade, t) / 10) * 10} m`) : []
  const rodape =
    !aberta && d.gerente
      ? `${d.status === 'descartada' ? 'Descartada' : 'Decidido'} por ${d.gerente}${d.decidida_em ? ` às ${hora(d.decidida_em)}` : ''}`
      : !aberta && d.status === 'vigente'
        ? 'O agente executou sozinho, como manda a regra'
        : `Registrada às ${hora(d.criada_em)}`

  const [aberto, setAberto] = useState(false)
  const texto = limparIds(d.justificativa ?? '')
  const longo = texto.length > 180 || (d.diverge_da_regra && !!d.divergencia_da_regra)
  const estado = aberta ? 'proposta · esperando você' : (ROTULO_DECISAO[d.status] ?? d.status).toLowerCase()
  const decididoPor = !aberta && d.gerente ? rodape : null

  return (
    <article className={`sl-cartao compacto${props.ativo ? ' ativo' : ''}${aberta ? ' aberta' : ''}`} onClick={props.onFocar}>
      <header>
        <span className={`sl-tag ${d.nivel}`} title={!aberta && d.status === 'vigente' && !d.gerente ? 'O agente executou sozinho, como manda a regra' : undefined}>
          {NIVEL_ROTULO[d.nivel]}
        </span>
        <span className={aberta ? 'sl-estado vez' : 'sl-estado'}>{estado}</span>
        <span className="sl-efeito">{NIVEL_EFEITO[d.nivel].toLowerCase()}</span>
        <span className="sl-quem">
          {nomeCurto(nome)} · {hora(d.criada_em)}
        </span>
      </header>

      <div className={`sl-porque${aberto ? ' aberto' : ''}`}>
        <p className="sl-texto">{texto}</p>
        {aberto && d.diverge_da_regra && d.divergencia_da_regra && (
          <p className="sl-texto mudo">
            A regra dizia {NIVEL_ROTULO[d.nivel_regra].toLowerCase()}. {limparIds(d.divergencia_da_regra)}
          </p>
        )}
        {longo && (
          <button
            className="sl-link sl-mais"
            onClick={(e) => {
              e.stopPropagation()
              setAberto(!aberto)
            }}
          >
            {aberto ? 'ver menos' : 'ver mais'}
          </button>
        )}
      </div>

      {(d.acoes.length > 0 || evid.length > 0 || d.reavaliar_em) && (
        <div className="sl-chips" aria-label={aberta ? 'Se aprovar' : 'Feito'}>
          {!aberta && d.acoes.length > 0 && <span className="sl-chips-rotulo">feito</span>}
          {aberta && d.acoes.length > 0 && <span className="sl-chips-rotulo">se aprovar</span>}
          {d.acoes.map((a, i) => (
            <span key={i} className="sl-chip">
              {aberta ? '' : '✓ '}
              {a}
            </span>
          ))}
          {evid.length > 0 && (
            <span className="sl-chip">
              {evid.length} tiroteio{evid.length > 1 ? 's' : ''} às {evid.map((t) => hora(t.quando)).join(' e ')}
              {distancias.length ? `, a ${distancias.join(' e ')}` : ''}
            </span>
          )}
          {d.reavaliar_em && <span className="sl-chip">↻ reavalia às {hora(d.reavaliar_em)}</span>}
        </div>
      )}

      {(d as DecisaoDetalhe).ofertas?.length ? <Remarcacoes ofertas={(d as DecisaoDetalhe).ofertas ?? []} /> : null}

      {modo !== 'nada' && (aberta || d.status === 'vigente') && (
        <div onClick={(e) => e.stopPropagation()}>
          <form
            className="sl-form"
            onSubmit={(e) => {
              e.preventDefault()
              if (!motivo.trim()) return
              if (modo === 'mudar') props.onMudar(nivel, motivo.trim())
              else props.onDescartar(motivo.trim())
              setModo('nada')
            }}
          >
            {modo === 'mudar' && (
              <div className="sl-escolha" role="radiogroup" aria-label="Novo nível">
                {NIVEIS.map((n) => (
                  <button type="button" key={n} role="radio" aria-checked={nivel === n} className={nivel === n ? `on ${n}` : n} onClick={() => setNivel(n)}>
                    {NIVEL_ROTULO[n]}
                  </button>
                ))}
              </div>
            )}
            {modo === 'mudar' && <p className="meta">{NIVEL_EFEITO[nivel]}</p>}
            <textarea
              rows={2}
              required
              value={motivo}
              placeholder={modo === 'mudar' ? 'Motivo da mudança' : 'Por que descartar'}
              onChange={(e) => setMotivo(e.target.value)}
            />
            <div className="sl-botoes">
              <button className="sl-btn primario" disabled={!motivo.trim()}>
                {modo === 'mudar' ? `Valer ${NIVEL_ROTULO[nivel].toLowerCase()}` : 'Descartar decisão'}
              </button>
              <button type="button" className="sl-btn quieto" onClick={() => setModo('nada')}>
                Cancelar
              </button>
            </div>
          </form>
        </div>
      )}

      <footer onClick={(e) => e.stopPropagation()}>
        {modo === 'nada' && aberta && (
          <div className="sl-botoes">
            <button className="sl-btn primario" disabled={props.semGerente} onClick={props.onAprovar}>
              Aprovar {NIVEL_ROTULO[d.nivel].toLowerCase()}
            </button>
            <button className="sl-btn quieto" disabled={props.semGerente} onClick={() => setModo('mudar')}>
              Mudar nível
            </button>
            <button className="sl-btn quieto" disabled={props.semGerente} onClick={() => setModo('descartar')}>
              Descartar
            </button>
          </div>
        )}
        {modo === 'nada' && !aberta && d.status === 'vigente' && (
          <button className="sl-link" disabled={props.semGerente} onClick={() => setModo('mudar')}>
            Mudar nível
          </button>
        )}
        {decididoPor && <span className="sl-decidido">{decididoPor}</span>}
        {modo === 'nada' && props.semGerente && (aberta || d.status === 'vigente') && (
          <span className="meta sl-dica">Escolha sua clínica no topo para decidir</span>
        )}
        <span className="sl-links">
          <button className="sl-link" onClick={props.onVerTrilha}>
            passos do agente
          </button>
          <button
            className="sl-link"
            onClick={() =>
              detalhe
                ? setDetalhe(null)
                : api
                    .decisao(d.id)
                    .then(setDetalhe)
                    .catch(() => {})
            }
          >
            {detalhe ? 'fechar registro' : 'registro'}
          </button>
        </span>
      </footer>
      {detalhe && (
        <ol className="sl-registro">
          {(detalhe.eventos ?? []).map((e, i) => (
            <li key={i}>
              <b>{hora(e.criado_em)}</b> {ROTULO_DECISAO[e.status] ?? e.status}
              {e.nivel ? ` em ${NIVEL_ROTULO[e.nivel].toLowerCase()}` : ''}
              {e.gerente ? ` · ${e.gerente}` : ''}
              {e.motivo ? ` · ${e.motivo}` : ''}
            </li>
          ))}
          <li>
            {(detalhe.passos ?? []).length} passos do agente · {(detalhe.avisos ?? []).length} avisos
            {d.modelo ? ` · ${d.modelo}` : ''}
          </li>
        </ol>
      )}
    </article>
  )
}

/** Tira do texto os ids internos (rel-…, t1…) que o agente cita como fonte: o registro guarda os ids. */
function limparIds(texto: string): string {
  return texto
    .replace(/\(?\brel-[0-9a-f]{6,}\b,?\s*/g, (m) => (m.startsWith('(') ? '(' : ''))
    .replace(/\(\s*\)/g, '')
    .replace(/\s{2,}/g, ' ')
    .trim()
}

/* -------------------------------------------------------------- agenda da clínica */

const SITUACAO: Record<string, string> = {
  agendado: 'Agendado',
  marcado: 'marcado',
  remarcado: 'remarcado',
  encaminhado: 'encaminhado',
  cancelado: 'cancelado',
  suspenso: 'suspenso',
}

/** GET /unidades/{id}/agenda: quem estava marcado hoje e o que aconteceu com cada um. */
function Agenda({ unidadeId, nome, recarga, nivel }: { unidadeId?: string; nome?: string; recarga: number; nivel: Nivel | null }) {
  const [agenda, setAgenda] = useState<AgendaUnidade | null>(null)
  const [verOutros, setVerOutros] = useState(false)
  const [tique, recarregar] = useRecargaLigacao(agenda)
  const [erro, setErro] = useState<string | null>(null)
  useEffect(() => {
    if (!unidadeId) return
    let vivo = true
    api
      .agendaUnidade(unidadeId)
      .then((a) => vivo && (setAgenda(a), setErro(null)))
      .catch((e: Error) => vivo && setErro(e.message))
    return () => {
      vivo = false
    }
  }, [unidadeId, recarga, tique])
  if (!unidadeId)
    return (
      <Vazio
        titulo="Escolha uma unidade no mapa"
        texto="A agenda do dia mostra quem estava marcado, a situação de cada atendimento e a remarcação que o agente ofereceu ao paciente"
      />
    )
  if (erro) return <p className="sl-erro">{erro}</p>
  if (!agenda || agenda.unidade_id !== unidadeId) return <p className="sl-vazio">Lendo a agenda</p>
  if (agenda.atendimentos.length === 0)
    return <Vazio titulo="Sem atendimentos hoje" texto={`${nomeCurto(nome ?? agenda.nome)} não tem atendimento marcado na agenda de hoje`} />
  const mexeu = (a: AgendaUnidade['atendimentos'][number]) =>
    !!(a.afetado || a.remarcacao || a.encaminhado_para || a.com_a_equipe)
  const afetados = agenda.atendimentos.filter(mexeu)
  const outros = agenda.atendimentos.filter((a) => !mexeu(a))
  return (
    <>
      <p className="sl-ajuda">
        {nomeCurto(agenda.nome)} · {agenda.atendimentos.length} atendimentos hoje · pacientes fictícios
      </p>

      <section className="ag-grupo">
        <h4>
          Afetados pelo nível <span>{afetados.length}</span>
        </h4>
        {afetados.length === 0 ? (
          <p className="ag-vazio">Ninguém perde o atendimento com o nível que vale agora.</p>
        ) : (
          <ol className="ag-lista">
            {afetados.map((a) => (
              <LinhaAgenda key={a.id} a={a} nivel={nivel} onMudou={recarregar} />
            ))}
          </ol>
        )}
      </section>

      {outros.length > 0 && (
        <section className="ag-grupo">
          <button className="ag-abrir" onClick={() => setVerOutros(!verOutros)} aria-expanded={verOutros}>
            Não afetados <span>{outros.length}</span> {verOutros ? '▴' : '▾'}
          </button>
          {verOutros && (
            <ol className="ag-lista">
              {outros.map((a) => (
                <LinhaAgenda key={a.id} a={a} nivel={nivel} onMudou={recarregar} />
              ))}
            </ol>
          )}
        </section>
      )}
    </>
  )
}

/** Data e hora curtas em português: "seg 30/11, 08:00". */
function diaHora(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return hora(iso)
  const dia = d.toLocaleDateString('pt-BR', { weekday: 'short', day: '2-digit', month: '2-digit', timeZone: 'America/Sao_Paulo' })
  return `${dia.replace('.', '').replace(',', '')}, ${hora(iso)}`
}

/** O que aconteceu com o atendimento, numa frase curta, e o tom da etiqueta. */
function statusAgenda(a: AgendaUnidade['atendimentos'][number]): { texto: string; tom: string } {
  const r = a.remarcacao
  if (a.com_a_equipe) return { texto: 'Sem data · a equipe vai ligar', tom: 'equipe' }
  if (r?.resultado === 'remarcado' && r.novo_horario) return { texto: `Remarcado → ${diaHora(r.novo_horario)}`, tom: 'ok' }
  if (a.encaminhado_para || r?.resultado === 'encaminhado')
    return { texto: `Encaminhado → ${a.encaminhado_para ? nomeCurto(a.encaminhado_para) : 'outra unidade'}`, tom: 'ok' }
  if (r?.resultado === 'nova_oferta') return { texto: 'Horário ocupado · nova oferta enviada', tom: 'espera' }
  if (r?.estado === 'aberta') return { texto: 'Esperando o paciente', tom: 'espera' }
  if (r?.estado === 'respondida') return { texto: 'Paciente respondeu · o agente está tratando', tom: 'espera' }
  if (r?.estado === 'expirada') return { texto: 'Link venceu sem resposta', tom: 'equipe' }
  if (a.afetado) return { texto: 'Afetado · ainda sem aviso', tom: 'espera' }
  return { texto: SITUACAO[a.situacao] ?? a.situacao, tom: 'neutro' }
}

function LinhaAgenda({ a, nivel, onMudou }: { a: AgendaUnidade['atendimentos'][number]; nivel: Nivel | null; onMudou: () => void }) {
  const st = statusAgenda(a)
  return (
    <li className="ag-linha">
      <b className="hora">{a.hora}</b>
      <span className="ag-quem">
        {a.prioridade === 'alta' && <i className="ag-prioridade" title="prioridade" aria-label="prioridade" />}
        {a.paciente} · {a.servico}
        {a.tipo === 'visita' ? ' · visita' : ''}
      </span>
      <span className={`ag-status ${st.tom}`}>{st.texto}</span>
      <span className="ag-acao">
        {a.remarcacao?.link && a.remarcacao.estado === 'aberta' && (
          <a className="sl-link" href={a.remarcacao.link} target="_blank" rel="noreferrer">
            abrir ↗
          </a>
        )}
      </span>
      {a.afetado && (
        <div className="ag-ligacao">
          <LigacaoAgendada atendimento={a} nivel={nivel} onMudou={onMudou} />
        </div>
      )}
    </li>
  )
}

/* -------------------------------------------------------------- remarcação */

const ESTADO_OFERTA: Record<string, string> = {
  aberta: 'esperando o paciente',
  respondida: 'paciente respondeu',
  concluida: 'concluída',
  expirada: 'link expirou',
}

function escolhaLegivel(o: Oferta): string {
  if (!o.escolha) return ''
  if (o.escolha === 'outra_clinica') return 'quer outra clínica próxima'
  if (o.escolha === 'nao_consigo') return 'não consegue nesses horários'
  if (o.escolha.startsWith('horario:')) {
    const h = o.horarios.find((x) => `horario:${x.id}` === o.escolha)
    return h ? `escolheu ${hora(h.inicio)}` : 'escolheu um horário'
  }
  return o.escolha
}

const RESULTADO_OFERTA: Record<string, string> = {
  remarcado: 'remarcado',
  encaminhado: 'encaminhado a outra clínica',
  equipe: 'com a equipe da unidade',
  nova_oferta: 'nova oferta enviada',
}

/** O backend devolve o resultado como objeto ({tipo, ...}); versões antigas, como texto. */
function resultadoLegivel(r: unknown): string {
  if (!r) return ''
  const tipo = typeof r === 'string' ? r : (r as { tipo?: string }).tipo
  return tipo ? ` · ${RESULTADO_OFERTA[tipo] ?? tipo}` : ''
}

/** As remarcações que o agente ofereceu por link: estado, escolha do paciente e o link da página dele. */
function Remarcacoes({ ofertas }: { ofertas: Oferta[] }) {
  const esperando = ofertas.filter((o) => o.status === 'aberta').length
  return (
    <div className="sl-remarcacoes compacto" onClick={(e) => e.stopPropagation()}>
      <h4>
        Remarcações{esperando ? ` · ${esperando} esperando o paciente` : ` · ${ofertas.length}`}
      </h4>
      <ul>
        {ofertas.map((o) => (
          <li key={o.id}>
            <span className="quem">
              <b>{o.paciente}</b> · {o.servico} ·{' '}
              {o.escolha ? escolhaLegivel(o) : `${o.horarios.length} horário${o.horarios.length === 1 ? '' : 's'}`}
              {resultadoLegivel(o.resultado)}
            </span>
            <span className={`estado ${o.status}`}>{ESTADO_OFERTA[o.status] ?? o.status}</span>
            {o.status === 'aberta' ? (
              <a className="sl-link" href={o.link} target="_blank" rel="noreferrer">
                abrir ↗
              </a>
            ) : (
              <span />
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

/* -------------------------------------------------------------- pendência */

function CartaoPendencia(props: { p: Pendencia; nome: string; semGerente: boolean; onResponder: (r: string) => void }) {
  const [resposta, setResposta] = useState('')
  const { p } = props
  return (
    <article className="sl-cartao aberta">
      <header>
        <div>
          <h3>{nomeCurto(props.nome)}</h3>
          <p className="meta">
            {p.motivo} · {hora(p.criada_em)}
          </p>
        </div>
        <span className="sl-nivel pergunta">pergunta</span>
      </header>
      <p className="sl-texto">{p.pergunta}</p>
      <form
        className="sl-form"
        onSubmit={(e) => {
          e.preventDefault()
          if (resposta.trim()) props.onResponder(resposta.trim())
        }}
      >
        <textarea rows={2} value={resposta} placeholder="Sua resposta ao agente" onChange={(e) => setResposta(e.target.value)} />
        <div className="sl-botoes">
          <button className="sl-btn primario" disabled={props.semGerente || !resposta.trim()}>
            Responder e retomar
          </button>
        </div>
      </form>
    </article>
  )
}

/* -------------------------------------------------------------- relato */

function Relato(props: { unidades: PainelUnidade[]; inicial?: string; ocupado: boolean; onEnviar: (uid: string, texto: string) => void }) {
  const [uid, setUid] = useState(props.inicial ?? '')
  const [texto, setTexto] = useState('')
  const ordenadas = useMemo(() => [...props.unidades].sort((a, b) => a.nome.localeCompare(b.nome)), [props.unidades])
  return (
    <form
      className="sl-cartao sl-form"
      onSubmit={(e) => {
        e.preventDefault()
        if (uid && texto.trim()) {
          props.onEnviar(uid, texto.trim())
          setTexto('')
        }
      }}
    >
      <h3>Relato da equipe</h3>
      <p className="sl-ajuda">O relato dispara o agente na hora, mesmo sem tiroteio confirmado. Ele localiza o lugar citado e pergunta se ficar em dúvida</p>
      <label className="sl-campo">
        <span>Unidade</span>
        <select value={uid} onChange={(e) => setUid(e.target.value)}>
          <option value="">Escolha a unidade de quem escreve</option>
          {ordenadas.map((u) => (
            <option key={u.id} value={u.id}>
              {u.nome}
            </option>
          ))}
        </select>
      </label>
      <label className="sl-campo">
        <span>Relato</span>
        <textarea
          rows={4}
          placeholder="Ouvimos tiros na rua de trás da unidade às 6h20, a equipe da visita voltou"
          value={texto}
          maxLength={500}
          onChange={(e) => setTexto(e.target.value)}
        />
      </label>
      <div className="sl-botoes">
        <button className="sl-btn primario" disabled={props.ocupado || !uid || !texto.trim()}>
          {props.ocupado ? 'Agente investigando' : 'Enviar ao agente'}
        </button>
      </div>
    </form>
  )
}

/* -------------------------------------------------------------- caixa de saída */

const PUBLICO: Record<string, string> = { paciente: 'Paciente', equipe: 'Equipe', coordenacao: 'Coordenação' }
const ENVIO: Record<string, string> = { caixa_de_saida: 'na caixa de saída', enviado: 'enviado', nao_enviado: 'não enviado' }

function CaixaSaida(props: { avisos: Aviso[]; porId: Map<string, PainelUnidade>; onAbrir: (a: Aviso) => void }) {
  if (props.avisos.length === 0)
    return (
      <Vazio
        titulo="Nenhum aviso ainda"
        texto="Quando uma decisão passa a valer, os avisos para a equipe, a coordenação e os pacientes remarcados aparecem aqui, com a unidade aberta e a linha de ônibus"
      />
    )
  return (
    <>
      <p className="sl-ajuda">Pacientes e agenda são fictícios. Nada sai em alto ou crítico antes da aprovação da gerente</p>
      {props.avisos.map((a) => (
        <article key={a.id} className={`sl-cartao sl-aviso ${a.publico}`} onClick={() => a.publico === 'paciente' && props.onAbrir(a)}>
          <header>
            <div>
              <h3>
                {PUBLICO[a.publico] ?? a.publico}
                {a.paciente ? ` · ${a.paciente}` : ''}
              </h3>
              <p className="meta">{nomeCurto(a.unidade_nome ?? props.porId.get(a.unidade_id)?.nome ?? a.unidade_id)}</p>
            </div>
            <span className="meta">
              {hora(a.criado_em)} · {ENVIO[(a.envio ?? '').split(':')[0]] ?? a.envio}
              {a.canal ? ` · ${a.canal}` : ''}
            </span>
          </header>
          <p className="sl-texto">{a.texto}</p>
          {a.publico === 'paciente' && (
            <footer>
              <button className="sl-link">Ver no celular do paciente</button>
            </footer>
          )}
        </article>
      ))}
    </>
  )
}

/* -------------------------------------------------------------- celular */

function Celular({ aviso: a, onFechar }: { aviso: Aviso; onFechar: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    ref.current?.focus()
  }, [a.id])
  return (
    <div className="sl-celular" ref={ref} tabIndex={-1} aria-label="Mensagem que o paciente recebe">
      <button className="fechar" onClick={onFechar} aria-label="Fechar">
        ×
      </button>
      <div className="tela">
        <div className="cab">
          <span>
            {nomeCurto(a.unidade_nome ?? 'Clínica da Família')}
            <small>{a.paciente ?? 'paciente'} · fictício</small>
          </span>
          <span>{hora(a.criado_em)}</span>
        </div>
        <div className="msgs">
          <div className="bolha">
            {a.texto}
            <span className="meta">{ENVIO[(a.envio ?? '').split(':')[0]] ?? a.envio}</span>
          </div>
          {a.unidade_destino_nome && (
            <dl className="rota">
              <dt>unidade aberta</dt>
              <dd>{nomeCurto(a.unidade_destino_nome)}</dd>
              {a.servico && (
                <>
                  <dt>serviço</dt>
                  <dd>
                    {a.servico}
                    {a.hora ? `, era às ${a.hora}` : ''}
                  </dd>
                </>
              )}
              <dt>trajeto</dt>
              <dd>{a.rota ? a.rota.resumo : 'a unidade aberta mais próxima em linha reta'}</dd>
              {a.rota && (
                <>
                  <dt>tempo</dt>
                  <dd>
                    cerca de {a.rota.duracao_min} min ({ROTULO_ORIGEM[a.rota.origem] ?? a.rota.origem})
                  </dd>
                </>
              )}
            </dl>
          )}
        </div>
      </div>
    </div>
  )
}
