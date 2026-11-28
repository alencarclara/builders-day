import maplibregl, { type GeoJSONSource, type StyleSpecification } from 'maplibre-gl'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ir } from '../util'
import {
  categoria,
  comoRota,
  dados,
  distanciaM,
  type Encaminhamento,
  hhmm,
  minutoRio,
  minutos,
  nomeCurto,
  type Atendimento,
  type Nivel,
  type RiscoUnidade,
  type RotaMapa,
  type TiroteioMapa,
  type UnidadeMapa,
} from './dados'
import { useTema } from './tema'

const INICIO = 4 * 60 // 04:00 do Rio
const FIM = 10 * 60 // 10:00
const PASSO_MS = 110 // 1 minuto simulado
export const FOCO: [number, number] = [-43.2765, -22.8545] // Alemão e Penha
export const ORIGEM_ROTA = '6664075' // CF Felippe Cardoso: adiou a abertura em 24/01/2025

const NIVEIS: Nivel[] = ['baixo', 'medio', 'alto', 'critico']
export const ROTULO: Record<Nivel, string> = { baixo: 'Baixo', medio: 'Médio', alto: 'Alto', critico: 'Crítico' }
export const EFEITO: Record<Nivel, string> = {
  baixo: 'funciona normal',
  medio: 'visitas suspensas',
  alto: 'abertura adiada',
  critico: 'unidade fechada',
}

const reduzMovimento = () => globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false

// Mapa-base limpo sobre os tiles vetoriais do OpenFreeMap (sem chave): terra, água e só as vias principais
// em traço fino. Sem prédios, sem relevo e sem nenhum rótulo, para nunca exibir nome de bairro.
const CORES = {
  claro: {
    fundo: '#fbfaf7', agua: '#cfe1ea', verde: '#dde9d3', via: '#ffffff', rotulo: '#1a1d21', halo: '#ffffff', ponto: '#1a1d21',
    limite: '#c9bfae', tons: ['#f6efe2', '#f2ead9', '#efe6d3', '#f8f2e8', '#f1e8d8', '#f4ecdf'],
  },
  escuro: {
    fundo: '#07090c', agua: '#112230', verde: '#10201a', via: '#2a3038', rotulo: '#f4efe6', halo: '#000000', ponto: '#f4efe6',
    limite: '#2e3640', tons: ['#141920', '#12171d', '#161c23', '#11161b', '#151a21', '#13181e'],
  },
}

// Mosaico de bairros: tons alternados só para dar textura de papel. Não codifica risco e não tem nome.
const tonsBairro = (tons: string[]) =>
  ['match', ['get', 'tom'], 0, tons[0], 1, tons[1], 2, tons[2], 3, tons[3], 4, tons[4], tons[5]] as unknown as string

function estilo(tema: 'escuro' | 'claro'): StyleSpecification {
  const c = CORES[tema]
  return {
    version: 8,
    glyphs: 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
    sources: {
      omt: {
        type: 'vector',
        url: 'https://tiles.openfreemap.org/planet',
        attribution: '© OpenFreeMap · © OpenStreetMap',
      },
      bairros: { type: 'geojson', data: '/bairros.geojson', attribution: 'Limites: IPP / Prefeitura do Rio' },
    },
    layers: [
      { id: 'base-fundo', type: 'background', paint: { 'background-color': c.fundo } },
      { id: 'base-bairro', type: 'fill', source: 'bairros', paint: { 'fill-color': tonsBairro(c.tons) } },
      {
        id: 'base-verde', type: 'fill', source: 'omt', 'source-layer': 'landcover',
        filter: ['in', ['get', 'class'], ['literal', ['wood', 'forest', 'grass']]],
        paint: { 'fill-color': c.verde },
      },
      { id: 'base-agua', type: 'fill', source: 'omt', 'source-layer': 'water', paint: { 'fill-color': c.agua } },
      {
        id: 'base-limite', type: 'line', source: 'bairros',
        layout: { 'line-join': 'round' },
        paint: {
          'line-color': c.limite,
          'line-width': ['interpolate', ['linear'], ['zoom'], 10, 0.5, 14, 1.4] as unknown as number,
        },
      },
      {
        id: 'base-via', type: 'line', source: 'omt', 'source-layer': 'transportation', minzoom: 10,
        filter: ['in', ['get', 'class'], ['literal', ['primary', 'trunk', 'motorway']]],
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: {
          'line-color': c.via,
          'line-width': ['interpolate', ['exponential', 1.5], ['zoom'], 10, 0.6, 16, 4] as unknown as number,
        },
      },
    ],
  }
}

function aplicarCores(m: maplibregl.Map, tema: 'escuro' | 'claro') {
  const c = CORES[tema]
  const pintar: [string, string, string][] = [
    ['base-fundo', 'background-color', c.fundo],
    ['base-verde', 'fill-color', c.verde],
    ['base-agua', 'fill-color', c.agua],
    ['base-via', 'line-color', c.via],
    ['base-limite', 'line-color', c.limite],
    ['unidades-nome', 'text-color', c.rotulo],
    ['unidades-nome', 'text-halo-color', c.halo],
  ]
  for (const [id, prop, cor] of pintar) if (m.getLayer(id)) m.setPaintProperty(id, prop, cor)
  if (m.getLayer('base-bairro')) m.setPaintProperty('base-bairro', 'fill-color', tonsBairro(c.tons))
  if (m.getLayer('unidades-pt'))
    m.setPaintProperty('unidades-pt', 'circle-color', ['case', ['==', ['get', 'nivel'], 'baixo'], c.ponto, ['get', 'corNivel']])
}

/* ---------------------------------------------------------------- contagem animada */
function useContagem(alvo: number): number {
  const [v, setV] = useState(alvo)
  const atual = useRef(alvo)
  useEffect(() => {
    if (reduzMovimento()) {
      atual.current = alvo
      setV(alvo)
      return
    }
    const de = atual.current
    const t0 = performance.now()
    let id = 0
    const passo = (t: number) => {
      const k = Math.min(1, (t - t0) / 600)
      const e = 1 - (1 - k) ** 3
      const x = Math.round(de + (alvo - de) * e)
      atual.current = x
      setV(x)
      if (k < 1) id = requestAnimationFrame(passo)
    }
    id = requestAnimationFrame(passo)
    return () => cancelAnimationFrame(id)
  }, [alvo])
  return v
}

function Numero({ valor, rotulo, destaque }: { valor: number; rotulo: string; destaque?: boolean }) {
  const v = useContagem(valor)
  return (
    <div className={`kpi${destaque ? ' destaque' : ''}`}>
      <b>{v}</b>
      <span>{rotulo}</span>
    </div>
  )
}

export type Selecao = { tipo: 'unidade'; id: string } | { tipo: 'tiroteio'; id: string } | null

export function Comando() {
  const { tema, alternar } = useTema()
  const [unidades, setUnidades] = useState<UnidadeMapa[]>([])
  const [tiros, setTiros] = useState<TiroteioMapa[]>([])
  const [agenda, setAgenda] = useState<Atendimento[]>([])
  const [enc, setEnc] = useState<Encaminhamento | null>(null)
  const [risco, setRisco] = useState<Record<string, RiscoUnidade>>({})
  const [erro, setErro] = useState<string | null>(null)
  const [carregando, setCarregando] = useState(true)
  const [min, setMin] = useState(INICIO)
  const [tocando, setTocando] = useState(false)
  const [sel, setSel] = useState<Selecao>(null)

  useEffect(() => {
    Promise.all([dados.unidades(), dados.tiroteios(), dados.agenda()])
      .then(([u, t, a]) => {
        setUnidades(u.unidades)
        setTiros(t.tiroteios)
        setAgenda(a.agenda)
      })
      .catch((e: Error) => setErro(e.message))
      .finally(() => setCarregando(false))
  }, [])

  // relógio do replay
  useEffect(() => {
    if (!tocando) return
    const t = setInterval(() => {
      setMin((m) => {
        if (m >= FIM) {
          setTocando(false)
          return m
        }
        return m + 1
      })
    }, PASSO_MS)
    return () => clearInterval(t)
  }, [tocando])

  // risco da regra-guarda a cada 10 minutos simulados
  const passo10 = Math.floor(min / 10) * 10
  useEffect(() => {
    const t = setTimeout(() => {
      dados
        .risco(hhmm(passo10))
        .then((r) => {
          setRisco(Object.fromEntries(r.unidades.map((x) => [x.unidade_id, x])))
          setErro(null)
        })
        .catch((e: Error) => setErro(`Não consegui ler o nível das unidades (${e.message}). O mapa mostra o último nível lido.`))
    }, 80)
    return () => clearTimeout(t)
  }, [passo10])

  const visiveis = useMemo(() => tiros.filter((t) => minutoRio(t.quando) <= min), [tiros, min])
  const porNivel = useMemo(() => {
    const c: Record<Nivel, number> = { baixo: 0, medio: 0, alto: 0, critico: 0 }
    for (const u of unidades) c[risco[u.id]?.nivel ?? 'baixo'] += 1
    return c
  }, [unidades, risco])
  const afetados = useMemo(
    () =>
      agenda.filter((a) => {
        const n = risco[a.unidade_id]?.nivel
        const atinge = n === 'alto' || n === 'critico' || (n === 'medio' && a.tipo === 'visita')
        return atinge && minutos(a.hora) >= min - 60
      }).length,
    [agenda, risco, min],
  )
  const origemGab = unidades.find((u) => u.id === ORIGEM_ROTA)?.gabarito ?? ''
  // Destino do paciente: o backend escolhe (GET /api/encaminhar, mesmo critério da fase B do agente).
  // Sem seleção, a unidade do caso às 07:00; com uma unidade clicada, ela, no horário do replay.
  const unidadeClicada = sel?.tipo === 'unidade' ? sel.id : null
  const origemRota = unidadeClicada ?? ORIGEM_ROTA
  const horaRota = unidadeClicada ? hhmm(passo10) : '07:00'
  useEffect(() => {
    let vivo = true
    dados
      .encaminhar(origemRota, horaRota)
      .then((r) => vivo && setEnc(r))
      .catch(() => vivo && setEnc(null))
    return () => {
      vivo = false
    }
  }, [origemRota, horaRota])
  const rota = comoRota(enc)
  const nivelOrigem = risco[ORIGEM_ROTA]?.nivel
  // O paciente é redirecionado quando a unidade fecha ou adia: no nível alto ou crítico, ou, no replay,
  // a partir das 07:00 se o gabarito (CNN, 24/01/2025) registra que ela adiou a abertura (nível alto).
  const rotaVisivel =
    !!rota &&
    (!!unidadeClicada ||
      nivelOrigem === 'alto' || nivelOrigem === 'critico' || (min >= minutos('07:00') && (origemGab === 'alto' || origemGab === 'critico')))

  const play = useCallback(() => {
    if (min >= FIM) setMin(INICIO)
    setTocando((t) => !t)
  }, [min])

  const unidadeSel = sel?.tipo === 'unidade' ? unidades.find((u) => u.id === sel.id) : undefined
  const tiroSel = sel?.tipo === 'tiroteio' ? tiros.find((t) => t.id === sel.id) : undefined

  return (
    <div className="mc" data-tema={tema}>
      <MapaComando
        tema={tema}
        unidades={unidades}
        tiros={visiveis}
        agenda={agenda}
        risco={risco}
        min={min}
        rota={rotaVisivel ? rota : null}
        tocando={tocando}
        selecionado={sel?.id}
        onSelecionar={setSel}
      />

      <div className={`dc-cidade mc-cidade${!tocando && min === INICIO && !sel ? ' on' : ''}`} aria-hidden>
        Rio de Janeiro
      </div>

      <header className="mc-topo">
        <div className="mc-marca">
          LEPV Rio
          <i className="ponto" />
        </div>
        <nav className="mc-nav">
          <button className="ativo">Comando</button>
          <button onClick={() => ir('sala')}>Sala do gerente</button>
          <button onClick={() => ir('validacao')}>Validação</button>
          <button onClick={() => ir('manifesto')}>Como funciona</button>
          <button className="tema" onClick={alternar} aria-label="Alternar tema">
            {tema === 'escuro' ? 'claro' : 'escuro'}
          </button>
        </nav>
      </header>

      <section className="mc-relogio" aria-live="polite">
        <span className="mc-selo">replay · dado histórico · 24/01/2025</span>
        <div className="mc-hora">{hhmm(min)}</div>
        <div className="mc-controles">
          <button className="mc-play" onClick={play} aria-label={tocando ? 'Pausar' : 'Tocar'}>
            {tocando ? '❚❚' : '▶'}
          </button>
          <input
            type="range"
            min={INICIO}
            max={FIM}
            value={min}
            onChange={(e) => setMin(Number(e.target.value))}
            aria-label="Horário do replay"
          />
        </div>
        <p className="mc-legenda">
          {min < minutos('04:30')
            ? 'Madrugada tranquila. As clínicas abrem às 07:00.'
            : min < minutos('07:00')
              ? 'Operação policial começa. Faltam ' + (minutos('07:00') - min) + ' min para as clínicas abrirem.'
              : 'Horário de abertura. Quem decide o que abre?'}
        </p>
      </section>

      <section className="mc-kpis">
        <Numero valor={unidades.length} rotulo="unidades monitoradas" />
        <Numero valor={visiveis.length} rotulo={`tiroteios até ${hhmm(min)}`} destaque={visiveis.length > 0} />
        <Numero valor={afetados} rotulo="atendimentos afetados" destaque={afetados > 0} />
        <div className="kpi niveis">
          {NIVEIS.map((n) => (
            <span key={n} className={`nv ${n}`}>
              <b>{porNivel[n]}</b> {ROTULO[n]}
            </span>
          ))}
        </div>
      </section>

      <ol className="mc-trilho" aria-label="Fluxo do produto">
        <li className={visiveis.length ? 'feito' : 'ativo'}>
          <b>1</b> Sinal <small>tiroteio ou relato</small>
        </li>
        <li className={porNivel.medio + porNivel.alto + porNivel.critico ? 'feito' : visiveis.length ? 'ativo' : ''}>
          <b>2</b> Agente investiga <small>regra, tiroteios, agenda</small>
        </li>
        <li className={rotaVisivel ? 'feito' : porNivel.medio + porNivel.alto + porNivel.critico ? 'ativo' : ''}>
          <b>3</b> Gerente decide <small>alto e crítico só com aprovação</small>
        </li>
        <li className={rotaVisivel ? 'ativo' : ''}>
          <b>4</b> Paciente avisado <small>unidade aberta e ônibus</small>
        </li>
        <li className="ir">
          <button onClick={() => ir('sala')}>Abrir a sala do gerente →</button>
        </li>
      </ol>

      {rotaVisivel && rota && (
        <aside className="mc-paciente">
          <span className="mc-selo">aviso ao paciente · fictício</span>
          <p>
            A {nomeCurto(rota.origem_unidade.nome)} abriu mais tarde hoje. Seu atendimento pode ser na{' '}
            <b>{nomeCurto(rota.destino_unidade.nome)}</b>.
          </p>
          <p className="mc-linha">
            Linha {rota.linha ?? 'a pé'} · {Math.round(rota.duracao_min)} min
          </p>
        </aside>
      )}

      {(unidadeSel || tiroSel) && (
        <Detalhe
          unidade={unidadeSel}
          tiro={tiroSel}
          unidades={unidades}
          risco={unidadeSel ? risco[unidadeSel.id] : undefined}
          agenda={unidadeSel ? agenda.filter((a) => a.unidade_id === unidadeSel.id) : []}
          onFechar={() => setSel(null)}
        />
      )}

      {carregando && <div className="mc-estado">Carregando unidades, tiroteios e agenda…</div>}
      {erro && <div className="mc-estado erro">Não consegui ler os dados: {erro}</div>}
      {!carregando && !erro && unidades.length === 0 && (
        <div className="mc-estado">Nenhuma unidade carregada. Rode scripts/preparar_dados.py.</div>
      )}

      <footer className="mc-rodape">
        Tiroteios: Fogo Cruzado · Unidades: CNES · Agenda e pacientes fictícios · Níveis: regra-guarda, proposta do
        time para a SMS calibrar · Linha: GTFS da SMTR
      </footer>
    </div>
  )
}

/* ---------------------------------------------------------------- painel de detalhe */
function Detalhe(p: {
  unidade?: UnidadeMapa
  tiro?: TiroteioMapa
  unidades: UnidadeMapa[]
  risco?: RiscoUnidade
  agenda: Atendimento[]
  onFechar: () => void
}) {
  const perto = useMemo(() => {
    if (!p.tiro) return null
    let melhor: { u: UnidadeMapa; d: number } | null = null
    for (const u of p.unidades) {
      const d = distanciaM(u, p.tiro)
      if (!melhor || d < melhor.d) melhor = { u, d }
    }
    return melhor
  }, [p.tiro, p.unidades])
  const n = p.risco?.nivel ?? 'baixo'
  return (
    <aside className="mc-detalhe" role="dialog" aria-label="Detalhe">
      <button className="fechar" onClick={p.onFechar} aria-label="Fechar">
        ×
      </button>
      {p.unidade && (
        <>
          <span className="mc-selo">{p.unidade.tipo}</span>
          <h2>{nomeCurto(p.unidade.nome)}</h2>
          <div className={`mc-nivel ${n}`}>
            <b>{ROTULO[n]}</b> {EFEITO[n]}
          </div>
          <p className="mc-porque">{p.risco?.descricao ?? 'nenhuma regra disparou'}</p>
          <dl>
            <dt>abre</dt>
            <dd>{p.unidade.hora_abertura}</dd>
            <dt>serviços</dt>
            <dd>{p.unidade.servicos.join(', ') || '—'}</dd>
            <dt>agenda hoje</dt>
            <dd>{p.agenda.length} atendimentos (fictícios)</dd>
            {p.unidade.gabarito && (
              <>
                <dt>gabarito CNN</dt>
                <dd>nível {p.unidade.gabarito} em 24/01/2025</dd>
              </>
            )}
          </dl>
          {p.risco?.evidencias?.length ? (
            <ul className="mc-evid">
              {p.risco.evidencias.slice(0, 4).map((e) => (
                <li key={e.id}>
                  {e.tipo === 'tiroteio' ? '×' : '✎'} {e.quando.slice(11, 16)}
                  {e.distancia_m !== undefined ? ` · ${e.distancia_m} m` : ''}
                </li>
              ))}
            </ul>
          ) : null}
        </>
      )}
      {p.tiro && (
        <>
          <span className="mc-selo">tiroteio registrado · Fogo Cruzado</span>
          <h2>{hhmm(minutoRio(p.tiro.quando))}</h2>
          <dl>
            <dt>data</dt>
            <dd>24/01/2025</dd>
            <dt>ação policial</dt>
            <dd>{p.tiro.acao_policial ? 'sim' : 'não'}</dd>
            <dt>vítimas</dt>
            <dd>{p.tiro.vitimas}</dd>
            {perto && (
              <>
                <dt>unidade mais perto</dt>
                <dd>
                  {nomeCurto(perto.u.nome)} · {Math.round(perto.d)} m
                </dd>
              </>
            )}
          </dl>
        </>
      )}
    </aside>
  )
}

/* ---------------------------------------------------------------- mapa */
const COR_CATEGORIA: Record<string, string> = {
  clinica: '#1f7a86',
  upa: '#2f6fd6',
  hospital: '#7b4fd0',
  outro: '#8a948f',
}
const COR_NIVEL: Record<Nivel, string> = {
  baixo: 'rgba(0,0,0,0)',
  medio: '#f2b134',
  alto: '#ff6a2b',
  critico: '#ff2d55',
}

export type Camera = {
  center: [number, number]
  zoom: number
  pitch?: number
  bearing?: number
  padding?: { left: number; top: number; right: number; bottom: number }
}

export function MapaComando(p: {
  tema: 'escuro' | 'claro'
  unidades: UnidadeMapa[]
  tiros: TiroteioMapa[]
  agenda: Atendimento[]
  risco: Record<string, RiscoUnidade>
  min: number
  rota: RotaMapa | null
  tocando: boolean
  selecionado?: string
  onSelecionar: (s: Selecao) => void
  camera?: Camera
}) {
  const ref = useRef<HTMLDivElement>(null)
  const mapa = useRef<maplibregl.Map | null>(null)
  const pronto = useRef(false)
  const voou = useRef(false)
  const ultimo = useRef(p)
  useEffect(() => {
    ultimo.current = p
  })

  useEffect(() => {
    if (!ref.current) return
    const m = new maplibregl.Map({
      container: ref.current,
      style: estilo(ultimo.current.tema),
      center: [-43.33, -22.88],
      zoom: 10.4,
      attributionControl: { compact: true },
    })
    mapa.current = m
    m.on('load', () => {
      const vazio = { type: 'FeatureCollection' as const, features: [] }
      for (const id of ['unidades', 'tiros', 'agenda', 'rota', 'veiculo', 'destino']) m.addSource(id, { type: 'geojson', data: vazio })
      // Calor de quem perde o atendimento: pacientes (fictícios) das unidades em médio, alto ou crítico.
      m.addLayer({
        id: 'afetados-calor',
        type: 'heatmap',
        source: 'agenda',
        filter: ['==', ['get', 'afetado'], true],
        paint: {
          'heatmap-weight': 1,
          'heatmap-radius': ['interpolate', ['linear'], ['zoom'], 9, 18, 13, 40, 16, 80],
          'heatmap-intensity': ['interpolate', ['linear'], ['zoom'], 9, 1.2, 15, 2.2],
          'heatmap-opacity': 0.85,
          'heatmap-color': [
            'interpolate',
            ['linear'],
            ['heatmap-density'],
            0, 'rgba(0,0,0,0)',
            0.2, 'rgba(255,207,74,0.35)',
            0.5, 'rgba(255,140,40,0.6)',
            0.8, 'rgba(255,90,31,0.8)',
            1, 'rgba(255,45,85,0.9)',
          ],
        },
      })
      m.addLayer({
        id: 'risco-halo',
        type: 'circle',
        source: 'unidades',
        filter: ['!=', ['get', 'nivel'], 'baixo'],
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 10, 10, 14, 46],
          'circle-color': ['get', 'corNivel'],
          'circle-opacity': 0.22,
          'circle-blur': 0.6,
          'circle-color-transition': { duration: 900 },
        },
      })
      m.addLayer({
        id: 'agenda-pt',
        type: 'circle',
        source: 'agenda',
        minzoom: 12,
        paint: {
          'circle-radius': 2.6,
          'circle-color': ['case', ['get', 'afetado'], '#ff6a2b', '#8fa3b0'],
          'circle-opacity': 0.9,
        },
      })
      m.addLayer({
        id: 'rota-linha',
        type: 'line',
        source: 'rota',
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': '#ff5a1f', 'line-width': 4, 'line-dasharray': [0, 2, 3] },
      })
      m.addLayer({
        id: 'veiculo',
        type: 'circle',
        source: 'veiculo',
        paint: { 'circle-radius': 6, 'circle-color': '#ff5a1f', 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 2.5 },
      })
      m.addLayer({
        id: 'unidades-pt',
        type: 'circle',
        source: 'unidades',
        paint: {
          'circle-radius': [
            'interpolate',
            ['linear'],
            ['zoom'],
            10,
            ['case', ['==', ['get', 'nivel'], 'baixo'], 2.2, 5],
            14,
            ['case', ['==', ['get', 'nivel'], 'baixo'], 3.6, 7],
          ],
          'circle-color': ['case', ['==', ['get', 'nivel'], 'baixo'], ['get', 'corCategoria'], ['get', 'corNivel']],
          'circle-opacity': ['case', ['==', ['get', 'nivel'], 'baixo'], 0.75, 1],
          'circle-stroke-color': ['case', ['get', 'sel'], '#111111', 'rgba(255,255,255,0.9)'],
          'circle-stroke-width': ['case', ['get', 'sel'], 3, ['==', ['get', 'nivel'], 'baixo'], 0, 1.2],
        },
      })
      m.addLayer({
        id: 'unidades-nome',
        type: 'symbol',
        source: 'unidades',
        filter: ['any', ['!=', ['get', 'nivel'], 'baixo'], ['get', 'sel']],
        layout: {
          'text-field': ['concat', ['get', 'curto'], '\n', ['get', 'rotuloNivel']],
          'text-size': 11,
          'text-offset': [0, 1.4],
          'text-anchor': 'top',
          'text-font': ['Noto Sans Regular'],
        },
        paint: { 'text-color': '#f4efe6', 'text-halo-color': 'rgba(0,0,0,0.85)', 'text-halo-width': 1.4 },
      })
      m.addLayer({
        id: 'tiros-pulso',
        type: 'circle',
        source: 'tiros',
        paint: {
          'circle-radius': ['get', 'raioPulso'],
          'circle-color': 'rgba(0,0,0,0)',
          'circle-stroke-color': '#ff2d55',
          'circle-stroke-width': 1.5,
          'circle-stroke-opacity': ['get', 'opPulso'],
        },
      })
      m.addLayer({
        id: 'tiros-pt',
        type: 'circle',
        source: 'tiros',
        paint: {
          'circle-radius': ['min', 9, ['+', 3.5, ['*', 1.5, ['get', 'vitimas']], ['case', ['get', 'policial'], 1.5, 0]]],
          'circle-color': '#ff2d55',
          'circle-stroke-color': ['case', ['get', 'policial'], '#ffffff', '#ff2d55'],
          'circle-stroke-width': ['case', ['get', 'policial'], 1.2, 0],
        },
      })
      m.addLayer({
        id: 'destino-halo',
        type: 'circle',
        source: 'destino',
        paint: { 'circle-radius': 18, 'circle-color': '#1f8a5b', 'circle-opacity': 0.18 },
      })
      m.addLayer({
        id: 'destino-pt',
        type: 'circle',
        source: 'destino',
        paint: { 'circle-radius': 8, 'circle-color': '#1f8a5b', 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 3 },
      })
      m.addLayer({
        id: 'destino-nome',
        type: 'symbol',
        source: 'destino',
        layout: {
          'text-field': ['concat', ['get', 'nome'], '\n', 'aberta · atende o paciente'],
          'text-size': 12,
          'text-offset': [0, 1.5],
          'text-anchor': 'top',
          'text-font': ['Noto Sans Regular'],
        },
        paint: { 'text-color': '#145c3c', 'text-halo-color': '#ffffff', 'text-halo-width': 1.6 },
      })
      const clique = (camada: string, tipo: 'unidade' | 'tiroteio') => {
        m.on('click', camada, (e) => {
          const id = e.features?.[0]?.properties?.id
          if (id) ultimo.current.onSelecionar({ tipo, id: String(id) } as Selecao)
        })
        m.on('mouseenter', camada, () => (m.getCanvas().style.cursor = 'pointer'))
        m.on('mouseleave', camada, () => (m.getCanvas().style.cursor = ''))
      }
      clique('unidades-pt', 'unidade')
      clique('tiros-pt', 'tiroteio')
      aplicarCores(m, ultimo.current.tema)
      pronto.current = true
      desenhar(m, ultimo.current)
    })
    return () => {
      pronto.current = false
      m.remove()
    }
  }, [])

  // troca de tema: só a fonte de tiles muda; as camadas ficam
  useEffect(() => {
    const m = mapa.current
    if (!m || !pronto.current) return
    aplicarCores(m, p.tema)
  }, [p.tema])

  useEffect(() => {
    if (mapa.current && pronto.current) desenhar(mapa.current, p)
  }, [p])

  // voo de câmera no primeiro play
  useEffect(() => {
    const m = mapa.current
    if (!m || !p.tocando || voou.current) return
    voou.current = true
    const alvo = { center: FOCO, zoom: 14.2, pitch: 0, bearing: 0 }
    if (reduzMovimento()) m.jumpTo(alvo)
    else m.flyTo({ ...alvo, duration: 4200, essential: true })
  }, [p.tocando])

  // câmera conduzida de fora (discovery)
  const cam = p.camera ? JSON.stringify(p.camera) : ''
  useEffect(() => {
    const m = mapa.current
    if (!m || !p.camera) return
    const alvo = { pitch: 0, bearing: 0, ...p.camera }
    const ir = () => (reduzMovimento() ? m.jumpTo(alvo) : m.flyTo({ ...alvo, duration: 2600, essential: true }))
    // não usar m.loaded(): ele fica falso enquanto os tiles do relevo carregam e o voo nunca dispararia
    if (pronto.current) ir()
    else m.once('load', ir)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cam])

  // foco no item clicado
  useEffect(() => {
    const m = mapa.current
    if (!m || !p.selecionado) return
    const u = p.unidades.find((x) => x.id === p.selecionado)
    const t = p.tiros.find((x) => x.id === p.selecionado)
    const alvo = u ?? t
    if (!alvo) return
    const op = { center: [alvo.lon, alvo.lat] as [number, number], zoom: Math.max(m.getZoom(), 14) }
    if (reduzMovimento()) m.jumpTo(op)
    else m.easeTo({ ...op, duration: 900 })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.selecionado])

  // destino da rota: a unidade aberta para onde o paciente vai
  useEffect(() => {
    const m = mapa.current
    if (!m) return
    const pinta = () => {
      const d = p.rota?.destino_unidade
      ;(m.getSource('destino') as GeoJSONSource | undefined)?.setData(
        d
          ? { type: 'Feature', geometry: { type: 'Point', coordinates: [d.lon, d.lat] }, properties: { nome: nomeCurto(d.nome) } }
          : { type: 'FeatureCollection', features: [] },
      )
    }
    if (pronto.current) pinta()
    else m.once('load', pinta)
  }, [p.rota])

  // rota: linha que se desenha e um ponto correndo sobre ela
  useEffect(() => {
    const m = mapa.current
    const geo = p.rota?.geometria
    if (!m || !geo || geo.length < 2 || reduzMovimento()) return
    let id = 0
    const t0 = performance.now()
    const anima = (t: number) => {
      if (!pronto.current) return
      const k = ((t - t0) / 6000) % 1
      const n = Math.max(2, Math.floor(geo.length * Math.min(1, ((t - t0) / 2500))))
      ;(m.getSource('rota') as GeoJSONSource | undefined)?.setData({
        type: 'Feature',
        geometry: { type: 'LineString', coordinates: geo.slice(0, n) },
        properties: {},
      })
      const pos = geo[Math.floor(k * (geo.length - 1))]
      ;(m.getSource('veiculo') as GeoJSONSource | undefined)?.setData({
        type: 'Feature',
        geometry: { type: 'Point', coordinates: pos },
        properties: {},
      })
      id = requestAnimationFrame(anima)
    }
    id = requestAnimationFrame(anima)
    return () => {
      cancelAnimationFrame(id)
      if (!pronto.current) return // o mapa já foi destruído (troca de tela)
      const vazio = { type: 'FeatureCollection' as const, features: [] }
      ;(m.getSource('rota') as GeoJSONSource | undefined)?.setData(vazio)
      ;(m.getSource('veiculo') as GeoJSONSource | undefined)?.setData(vazio)
    }
  }, [p.rota])

  return <div className="mc-mapa" ref={ref} />
}

function desenhar(m: maplibregl.Map, p: Parameters<typeof MapaComando>[0]) {
  ;(m.getSource('unidades') as GeoJSONSource | undefined)?.setData({
    type: 'FeatureCollection',
    features: p.unidades.map((u) => {
      const nivel = p.risco[u.id]?.nivel ?? 'baixo'
      return {
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [u.lon, u.lat] },
        properties: {
          id: u.id,
          nivel,
          corNivel: COR_NIVEL[nivel],
          corCategoria: COR_CATEGORIA[categoria(u.tipo)],
          curto: nomeCurto(u.nome),
          rotuloNivel: nivel === 'baixo' ? '' : ROTULO[nivel],
          sel: u.id === p.selecionado,
        },
      }
    }),
  })
  ;(m.getSource('tiros') as GeoJSONSource | undefined)?.setData({
    type: 'FeatureCollection',
    features: p.tiros.map((t) => {
      const idade = Math.max(0, p.min - minutoRio(t.quando)) // minutos desde o tiroteio
      const pulso = Math.min(1, idade / 25)
      return {
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [t.lon, t.lat] },
        properties: {
          id: t.id,
          vitimas: t.vitimas,
          policial: t.acao_policial,
          raioPulso: 6 + pulso * 34,
          opPulso: 1 - pulso,
        },
      }
    }),
  })
  ;(m.getSource('agenda') as GeoJSONSource | undefined)?.setData({
    type: 'FeatureCollection',
    features: p.agenda.map((a) => {
      const n = p.risco[a.unidade_id]?.nivel
      return {
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [a.lon, a.lat] },
        properties: { afetado: n === 'alto' || n === 'critico' || (n === 'medio' && a.tipo === 'visita') },
      }
    }),
  })
}
