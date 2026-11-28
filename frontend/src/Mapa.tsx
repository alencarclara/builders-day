import maplibregl, { type GeoJSONSource } from 'maplibre-gl'
import { useEffect, useRef } from 'react'
import type { Nivel } from './api'
import { COR_NIVEL, hora, nomeCurto } from './util'

const STYLE = 'https://tiles.openfreemap.org/styles/positron'

export interface PontoUnidade {
  id: string
  nome: string
  lat: number
  lon: number
  nivel: Nivel | null
  pendente: boolean
}

export interface PontoTiroteio {
  id: string
  quando: string
  lat: number
  lon: number
}

interface Props {
  unidades: PontoUnidade[]
  /** só evidência da decisão aberta, na tela do gerente */
  tiroteios?: PontoTiroteio[]
  selecionada?: string
  /** trajeto do paciente: da unidade de origem até a unidade aberta (linha reta) */
  trajeto?: { de: { lat: number; lon: number }; para: { lat: number; lon: number } } | null
  centro: [number, number]
  zoom: number
  interativo?: boolean
  onSelecionar?: (id: string) => void
}

const vazio = { type: 'FeatureCollection' as const, features: [] }

export function Mapa(props: Props) {
  const ref = useRef<HTMLDivElement>(null)
  const map = useRef<maplibregl.Map | null>(null)
  const pronto = useRef(false)
  const enquadrado = useRef(false)
  const ultimo = useRef(props)
  useEffect(() => {
    ultimo.current = props
  })

  useEffect(() => {
    if (!ref.current) return
    let m: maplibregl.Map
    try {
      m = new maplibregl.Map({
        container: ref.current,
        style: STYLE,
        center: props.centro,
        zoom: props.zoom,
        attributionControl: { compact: true },
        interactive: props.interativo !== false,
      })
    } catch {
      // sem WebGL: a tela segue sem o mapa
      return
    }
    map.current = m
    m.on('load', () => {
      // O produto fala de unidade e equipe, nunca de bairro: some com os nomes de lugar do mapa-base.
      for (const camada of m.getStyle().layers ?? [])
        if (/^(place|label)_(other|village|town|suburb|neighbourhood|quarter|hamlet)/.test(camada.id)) m.setLayoutProperty(camada.id, 'visibility', 'none')
      m.addSource('unidades', { type: 'geojson', data: vazio })
      m.addSource('tiroteios', { type: 'geojson', data: vazio })
      m.addSource('trajeto', { type: 'geojson', data: vazio })
      m.addLayer({
        id: 'trajeto',
        type: 'line',
        source: 'trajeto',
        paint: { 'line-color': '#14201c', 'line-width': 3, 'line-dasharray': [2, 1.5] },
      })
      m.addLayer({
        id: 'pendente-anel',
        type: 'circle',
        source: 'unidades',
        filter: ['==', ['get', 'pendente'], true],
        paint: {
          'circle-radius': 16,
          'circle-color': 'rgba(0,0,0,0)',
          'circle-stroke-color': '#14201c',
          'circle-stroke-width': 2,
          'circle-stroke-opacity': 0.75,
        },
      })
      m.addLayer({
        id: 'unidades-ponto',
        type: 'circle',
        source: 'unidades',
        paint: {
          'circle-radius': ['case', ['==', ['get', 'nivel'], 'baixo'], 6, 8],
          'circle-color': ['get', 'cor'],
          'circle-stroke-color': '#fffdf8',
          'circle-stroke-width': 1.5,
        },
      })
      m.addLayer({
        id: 'unidades-nome',
        type: 'symbol',
        source: 'unidades',
        filter: ['any', ['!=', ['get', 'nivel'], 'baixo'], ['==', ['get', 'rotulo'], true], ['==', ['get', 'pendente'], true]],
        layout: {
          'text-field': ['get', 'curto'],
          'text-size': 12,
          'text-offset': [0, 1.3],
          'text-anchor': 'top',
          'text-font': ['Noto Sans Regular'],
        },
        paint: { 'text-color': '#14201c', 'text-halo-color': '#fffdf8', 'text-halo-width': 1.5 },
      })
      m.addLayer({
        id: 'tiroteios-x',
        type: 'symbol',
        source: 'tiroteios',
        layout: {
          'text-field': ['concat', '× ', ['get', 'hora']],
          'text-size': 11,
          'text-font': ['Noto Sans Regular'],
        },
        paint: { 'text-color': '#5b2a86', 'text-halo-color': '#fffdf8', 'text-halo-width': 1.2 },
      })
      m.on('click', 'unidades-ponto', (e) => {
        const id = e.features?.[0]?.properties?.id
        if (id) ultimo.current.onSelecionar?.(String(id))
      })
      m.on('mouseenter', 'unidades-ponto', () => (m.getCanvas().style.cursor = 'pointer'))
      m.on('mouseleave', 'unidades-ponto', () => (m.getCanvas().style.cursor = ''))
      pronto.current = true
      desenhar(m, ultimo.current)
      enquadrar(m, ultimo.current, enquadrado)
    })
    return () => {
      pronto.current = false
      m.remove()
      map.current = null
    }
    // o mapa nasce uma vez; as mudanças entram por desenhar()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (!map.current || !pronto.current) return
    desenhar(map.current, props)
    enquadrar(map.current, props, enquadrado)
  }, [props])

  const t = props.trajeto
  useEffect(() => {
    const m = map.current
    if (!m || !t) return
    const b = new maplibregl.LngLatBounds()
    b.extend([t.de.lon, t.de.lat])
    b.extend([t.para.lon, t.para.lat])
    m.fitBounds(b, { padding: { top: 90, bottom: 90, left: 90, right: 380 }, duration: 900, maxZoom: 14.5 })
  }, [t])

  return <div className="mapa" ref={ref} />
}

/** Na primeira vez que chegam unidades, enquadra todas (o centro inicial é só um palpite). */
function enquadrar(m: maplibregl.Map, p: Props, feito: { current: boolean }) {
  if (feito.current || p.unidades.length === 0) return
  feito.current = true
  const b = new maplibregl.LngLatBounds()
  p.unidades.forEach((u) => b.extend([u.lon, u.lat]))
  m.fitBounds(b, { padding: 70, duration: 0, maxZoom: 14 })
}

function desenhar(m: maplibregl.Map, p: Props) {
  ;(m.getSource('unidades') as GeoJSONSource | undefined)?.setData({
    type: 'FeatureCollection',
    features: p.unidades.map((u) => {
      const nivel = u.nivel ?? 'baixo'
      return {
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [u.lon, u.lat] },
        properties: {
          id: u.id,
          nivel,
          cor: u.nivel === null ? '#9aa6a0' : COR_NIVEL[nivel],
          curto: nomeCurto(u.nome),
          pendente: u.pendente,
          rotulo: u.id === p.selecionada,
        },
      }
    }),
  })
  ;(m.getSource('tiroteios') as GeoJSONSource | undefined)?.setData({
    type: 'FeatureCollection',
    features: (p.tiroteios ?? []).map((t) => ({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [t.lon, t.lat] },
      properties: { hora: hora(t.quando) },
    })),
  })
  const t = p.trajeto
  ;(m.getSource('trajeto') as GeoJSONSource | undefined)?.setData(
    t
      ? {
          type: 'FeatureCollection',
          features: [
            {
              type: 'Feature',
              geometry: { type: 'LineString', coordinates: [[t.de.lon, t.de.lat], [t.para.lon, t.para.lat]] },
              properties: {},
            },
          ],
        }
      : vazio,
  )
}
