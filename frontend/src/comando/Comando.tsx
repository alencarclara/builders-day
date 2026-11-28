import maplibregl, { type GeoJSONSource, type StyleSpecification } from 'maplibre-gl'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ir } from '../util'
import {
  categoria,
  dados,
  distanciaM,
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

// Mapa-base vetorial próprio sobre os tiles do OpenFreeMap (sem chave): cidade em 3D, sem nenhum rótulo,
// para nunca exibir nome de bairro. As cores mudam com o tema sem recriar as camadas de dados.
const CORES = {
  escuro: {
    fundo: '#05070a', agua: '#0b1724', verde: '#0b130f', via: '#1f262f', viaMaior: '#353f4b',
    viaTronco: '#4b5563', predio: '#202833', ceu: '#05070a', horizonte: '#24180f',
  },
  claro: {
    fundo: '#ece7dc', agua: '#c4d3d9', verde: '#dfe3d2', via: '#fbf9f4', viaMaior: '#ffffff',
    viaTronco: '#f1d3a6', predio: '#ddd6c8', ceu: '#ece7dc', horizonte: '#f6efe2',
  },
}

function estilo(tema: 'escuro' | 'claro'): StyleSpecification {
  const c = CORES[tema]
  const largura = (a: number, b: number) =>
    ['interpolate', ['exponential', 1.6], ['zoom'], 11, a, 17, b] as unknown as number
  return {
    version: 8,
    glyphs: 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
    sources: {
      omt: {
        type: 'vector',
        url: 'https://tiles.openfreemap.org/planet',
        attribution: '© OpenFreeMap · © OpenMapTiles · © OpenStreetMap',
      },
    },
    layers: [
      { id: 'base-fundo', type: 'background', paint: { 'background-color': c.fundo } },
      {
        id: 'base-verde', type: 'fill', source: 'omt', 'source-layer': 'landcover',
        filter: ['in', ['get', 'class'], ['literal', ['wood', 'grass', 'forest', 'farmland']]],
        paint: { 'fill-color': c.verde },
      },
      { id: 'base-agua', type: 'fill', source: 'omt', 'source-layer': 'water', paint: { 'fill-color': c.agua } },
      {
        id: 'base-via', type: 'line', source: 'omt', 'source-layer': 'transportation',
        filter: ['in', ['get', 'class'], ['literal', ['minor', 'service', 'tertiary', 'track']]],
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': c.via, 'line-width': largura(0.3, 4) },
      },
      {
        id: 'base-via-maior', type: 'line', source: 'omt', 'source-layer': 'transportation',
        filter: ['in', ['get', 'class'], ['literal', ['primary', 'secondary', 'trunk']]],
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': c.viaMaior, 'line-width': largura(0.7, 9) },
      },
      {
        id: 'base-via-tronco', type: 'line', source: 'omt', 'source-layer': 'transportation',
        filter: ['==', ['get', 'class'], 'motorway'],
        layout: { 'line-cap': 'round', 'line-join': 'round' },
        paint: { 'line-color': c.viaTronco, 'line-width': largura(1, 11) },
      },
      {
        id: 'base-predio', type: 'fill-extrusion', source: 'omt', 'source-layer': 'building', minzoom: 13,
        paint: {
          'fill-extrusion-color': c.predio,
          'fill-extrusion-height': ['coalesce', ['get', 'render_height'], 6],
          'fill-extrusion-base': ['coalesce', ['get', 'render_min_height'], 0],
          'fill-extrusion-opacity': 0.92,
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
    ['base-via-maior', 'line-color', c.viaMaior],
    ['base-via-tronco', 'line-color', c.viaTronco],
    ['base-predio', 'fill-extrusion-color', c.predio],
  ]
  for (const [id, prop, cor] of pintar) if (m.getLayer(id)) m.setPaintProperty(id, prop, cor)
  try {
    m.setSky({ 'sky-color': c.ceu, 'horizon-color': c.horizonte, 'fog-color': c.fundo, 'sky-horizon-blend': 0.6, 'horizon-fog-blend': 0.7, 'fog-ground-blend': 0.4 })
  } catch {
    /* versão sem céu: segue sem neblina */
  }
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

/** A Clínica da Família mais perto da origem (até 4 km) que segue em nível baixo. */
export function destinoMaisPerto(unidades: UnidadeMapa[], risco: Record<string, RiscoUnidade>): string | null {
  const o = unidades.find((u) => u.id === ORIGEM_ROTA)
  if (!o) return null
  let melhor: { id: string; d: number } | null = null
  for (const u of unidades) {
    if (u.id === o.id || categoria(u.tipo) !== 'clinica' || (risco[u.id]?.nivel ?? 'baixo') !== 'baixo') continue
    const d = distanciaM(o, u)
    if (d < 4000 && (!melhor || d < melhor.d)) melhor = { id: u.id, d }
  }
  return melhor?.id ?? null
}

export function Comando() {
  const { tema, alternar } = useTema()
  const [unidades, setUnidades] = useState<UnidadeMapa[]>([])
  const [tiros, setTiros] = useState<TiroteioMapa[]>([])
  const [agenda, setAgenda] = useState<Atendimento[]>([])
  const [rota, setRota] = useState<RotaMapa | null>(null)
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
        .then((r) => setRisco(Object.fromEntries(r.unidades.map((x) => [x.unidade_id, x]))))
        .catch(() => {})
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
  // Destino do paciente: a Clínica da Família mais perto que segue em nível baixo agora.
  const destinoId = useMemo(() => destinoMaisPerto(unidades, risco), [unidades, risco])
  useEffect(() => {
    if (!destinoId) return
    let vivo = true
    dados
      .rota(ORIGEM_ROTA, destinoId, '07:00')
      .then((r) => vivo && setRota(r))
      .catch(() => vivo && setRota(null))
    return () => {
      vivo = false
    }
  }, [destinoId])
  const nivelOrigem = risco[ORIGEM_ROTA]?.nivel
  // O paciente é redirecionado quando a unidade fecha ou adia: no nível alto ou crítico, ou, no replay,
  // a partir das 07:00 se o gabarito (CNN, 24/01/2025) registra que ela adiou a abertura (nível alto).
  const rotaVisivel =
    !!rota &&
    (nivelOrigem === 'alto' || nivelOrigem === 'critico' || (min >= minutos('07:00') && (origemGab === 'alto' || origemGab === 'critico')))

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

      <header className="mc-topo">
        <div className="mc-marca">
          LEPV <em>Rio</em>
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
  clinica: '#e9e4d8',
  upa: '#7cc6ff',
  hospital: '#c9a4ff',
  outro: '#9aa6a0',
}
const COR_NIVEL: Record<Nivel, string> = {
  baixo: 'rgba(0,0,0,0)',
  medio: '#f2b134',
  alto: '#ff6a2b',
  critico: '#ff2d55',
}

export type Camera = { center: [number, number]; zoom: number; pitch?: number; bearing?: number }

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
      for (const id of ['unidades', 'tiros', 'agenda', 'rota', 'veiculo']) m.addSource(id, { type: 'geojson', data: vazio })
      // Calor da rede: onde a saúde pública está (421 unidades). Nunca calor de tiroteio por bairro.
      m.addLayer({
        id: 'rede-calor',
        type: 'heatmap',
        source: 'unidades',
        paint: {
          'heatmap-radius': ['interpolate', ['linear'], ['zoom'], 9, 14, 12, 34, 15, 70],
          'heatmap-intensity': ['interpolate', ['linear'], ['zoom'], 9, 0.6, 14, 1.4],
          'heatmap-opacity': ['interpolate', ['linear'], ['zoom'], 9, 0.75, 15.5, 0.25],
          'heatmap-color': [
            'interpolate',
            ['linear'],
            ['heatmap-density'],
            0, 'rgba(0,0,0,0)',
            0.15, 'rgba(32,96,120,0.35)',
            0.4, 'rgba(46,160,170,0.55)',
            0.7, 'rgba(150,220,200,0.7)',
            1, 'rgba(240,250,235,0.85)',
          ],
        },
      })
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
        paint: { 'line-color': '#ffcf4a', 'line-width': 4, 'line-dasharray': [0, 2, 3] },
      })
      m.addLayer({
        id: 'veiculo',
        type: 'circle',
        source: 'veiculo',
        paint: { 'circle-radius': 6, 'circle-color': '#ffcf4a', 'circle-stroke-color': '#111', 'circle-stroke-width': 2 },
      })
      m.addLayer({
        id: 'unidades-pt',
        type: 'circle',
        source: 'unidades',
        paint: {
          'circle-radius': ['case', ['==', ['get', 'nivel'], 'baixo'], ['interpolate', ['linear'], ['zoom'], 10, 1.6, 14, 4], 6],
          'circle-color': ['case', ['==', ['get', 'nivel'], 'baixo'], ['get', 'corCategoria'], ['get', 'corNivel']],
          'circle-stroke-color': ['case', ['get', 'sel'], '#ffffff', 'rgba(0,0,0,0.6)'],
          'circle-stroke-width': ['case', ['get', 'sel'], 3, 1],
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
    const alvo = { center: FOCO, zoom: 14.2, pitch: 60, bearing: -24 }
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
    if (m.loaded()) ir()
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
          rotuloNivel: nivel === 'baixo' ? '' : ROTULO[nivel].toUpperCase(),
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
