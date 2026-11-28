import { useEffect, useMemo, useRef, useState } from 'react'
import { ir } from '../util'
import { useTema } from './tema'
import {
  dados,
  comoRota,
  hhmm,
  minutoRio,
  minutos,
  nomeCurto,
  type Atendimento,
  type RiscoUnidade,
  type RotaMapa,
  type TiroteioMapa,
  type UnidadeMapa,
} from './dados'
import { EFEITO, FOCO, MapaComando, ORIGEM_ROTA, ROTULO, type Camera } from './Comando'
import { EfeitosCapa } from './EfeitosCapa'
import { FOTOS } from './fotos'

/** Discovery: a rolagem conduz o mapa e cada passo mostra o componente real do produto. */
type Passo = { id: string; min: number; rotulo: string; frase: string; camera: Camera }

/** O enredo antes do mapa: quatro cenas objetivas, cada uma com uma foto ou a escala do protocolo. */
const ENREDO: { id: string; rotulo: string; titulo: string; texto: string; fonte?: string; foto?: string }[] = [
  {
    id: 'parar',
    rotulo: 'o problema',
    titulo: '784 vezes',
    texto: 'De janeiro a outubro de 2025, unidades de saúde do Rio pararam 784 vezes por confronto armado',
    fonte: 'O Globo, interrupções de unidades da SMS, jan a 15/out/2025',
    foto: 'parar',
  },
  {
    id: 'sozinha',
    rotulo: 'quem decide',
    titulo: 'Às seis da manhã, alguém decide sozinho',
    texto: 'A gerente da Clínica da Família junta o que ouve por telefone e WhatsApp e decide se a unidade abre, se as visitas saem e quem avisar',
    foto: 'sozinha',
  },
  {
    id: 'perde',
    rotulo: 'quem perde',
    titulo: 'Fechar não pode significar perder o atendimento',
    texto: 'Pré-natal, vacina, curativo, visita domiciliar. Quem estava marcado precisa saber para onde ir e como chegar',
    foto: 'perde',
  },
  {
    id: 'protocolo',
    rotulo: 'o que já existe',
    titulo: 'O protocolo existe',
    texto: 'A Secretaria tem o Programa Acesso, com quatro níveis. Falta quem junte os sinais antes de a unidade abrir. É isso que a LEPV Rio faz',
    fonte: 'SMS Rio, Programa Acesso',
  },
]

const VISTA_RIO: Camera = { center: [-43.36, -22.9], zoom: 10.2 }
const NA_UNIDADE: [number, number] = [-43.2885, -22.8445]
const PASSOS: Passo[] = [
  { id: 'capa', min: minutos('04:00'), rotulo: 'o dia no mapa', frase: 'A manhã de 24/01/2025, minuto a minuto', camera: VISTA_RIO },
  { id: 'rede', min: minutos('04:00'), rotulo: '01 · a rede', frase: 'Cada ponto é uma unidade de saúde', camera: VISTA_RIO },
  {
    id: 'sinal',
    min: minutos('06:30'),
    rotulo: '02 · o sinal',
    frase: 'Começa a operação policial',
    camera: { center: FOCO, zoom: 13.2, pitch: 0, bearing: 0 },
  },
  {
    id: 'agente',
    min: minutos('06:50'),
    rotulo: '03 · o agente investiga',
    frase: 'O agente junta os tiroteios e consulta a regra',
    camera: { center: NA_UNIDADE, zoom: 14.6, pitch: 0, bearing: 0 },
  },
  {
    id: 'gerente',
    min: minutos('06:58'),
    rotulo: '04 · a gerente decide',
    frase: 'Alto e crítico só com aprovação da gerente',
    camera: { center: NA_UNIDADE, zoom: 15.2, pitch: 0, bearing: 0 },
  },
  {
    id: 'paciente',
    min: minutos('07:20'),
    rotulo: '05 · o paciente',
    frase: 'Ninguém fica sem atendimento',
    camera: { center: [-43.293, -22.838], zoom: 13.9, pitch: 0, bearing: 0 },
  },
  {
    id: 'panorama',
    min: minutos('10:00'),
    rotulo: '06 · o panorama',
    frase: 'A manhã inteira, num painel só',
    camera: { center: [-43.279, -22.849], zoom: 13.6, pitch: 0, bearing: 0 },
  },
  {
    id: 'fim',
    min: minutos('10:00'),
    rotulo: '07 · a sala da gerente',
    frase: 'Agora é com você: entre como gerente',
    camera: { center: [-43.279, -22.849], zoom: 13.4, pitch: 0, bearing: 0 },
  },
]

const NIVEIS_PAINEL = ['baixo', 'medio', 'alto', 'critico'] as const

export function Manifesto() {
  const { tema, alternar } = useTema()
  const [ativo, setAtivo] = useState(0)
  const [unidades, setUnidades] = useState<UnidadeMapa[]>([])
  const [tiros, setTiros] = useState<TiroteioMapa[]>([])
  const [agenda, setAgenda] = useState<Atendimento[]>([])
  const [riscoBase, setRiscoBase] = useState<Record<string, RiscoUnidade>>({})
  const [rota, setRota] = useState<RotaMapa | null>(null)
  const raiz = useRef<HTMLDivElement>(null)

  const passo = PASSOS[ativo]
  const min = passo.min

  useEffect(() => {
    Promise.all([dados.unidades(), dados.tiroteios(), dados.agenda()])
      .then(([u, t, a]) => {
        setUnidades(u.unidades)
        setTiros(t.tiroteios)
        setAgenda(a.agenda)
      })
      .catch(() => {})
  }, [])

  // passo ativo: o que cruza o meio da tela
  useEffect(() => {
    const secoes = raiz.current?.querySelectorAll<HTMLElement>('[data-passo]')
    if (!secoes) return
    const obs = new IntersectionObserver(
      (es) => {
        for (const e of es) if (e.isIntersecting) setAtivo(Number((e.target as HTMLElement).dataset.passo))
      },
      { rootMargin: '-50% 0px -50% 0px' },
    )
    secoes.forEach((s) => obs.observe(s))
    return () => obs.disconnect()
  }, [])

  const hora10 = hhmm(Math.floor(min / 10) * 10)
  useEffect(() => {
    dados
      .risco(hora10)
      .then((r) => setRiscoBase(Object.fromEntries(r.unidades.map((x) => [x.unidade_id, x]))))
      .catch(() => {})
  }, [hora10])

  // depois da decisão da gerente, a unidade de origem passa a alto
  const decidido = ativo >= 4
  const risco = useMemo(() => {
    const base = riscoBase[ORIGEM_ROTA]
    if (!decidido || !base) return riscoBase
    return { ...riscoBase, [ORIGEM_ROTA]: { ...base, nivel: 'alto' as const } }
  }, [riscoBase, decidido])

  // O destino é do backend (GET /api/encaminhar): a unidade aberta da atenção primária mais rápida
  // de alcançar de ônibus às 07:00, o mesmo critério que a fase B do agente usa com os pacientes.
  useEffect(() => {
    dados
      .encaminhar(ORIGEM_ROTA, '07:00')
      .then((e) => setRota(comoRota(e)))
      .catch(() => setRota(null))
  }, [])

  // O texto ocupa a esquerda: o mapa enquadra a cena no espaço livre à direita.
  // Do passo do paciente em diante, a câmera centra a rota entre a origem e o destino.
  const camera = useMemo<Camera>(() => {
    const largo = globalThis.innerWidth > 720
    const padding = largo
      ? { left: Math.min(560, globalThis.innerWidth * 0.4), top: 60, right: 60, bottom: 60 }
      : { left: 0, top: 80, right: 0, bottom: globalThis.innerHeight * 0.45 }
    if (ativo >= 5 && rota) {
      const o = rota.origem_unidade
      const d = rota.destino_unidade
      return { center: [(o.lon + d.lon) / 2, (o.lat + d.lat) / 2], zoom: 13.9, padding }
    }
    const o = unidades.find((u) => u.id === ORIGEM_ROTA)
    if ((ativo === 3 || ativo === 4) && o) return { center: [o.lon, o.lat], zoom: ativo === 3 ? 14.2 : 14.8, padding }
    return { ...passo.camera, padding: ativo === 0 ? { left: 0, top: 0, right: 0, bottom: 0 } : padding }
  }, [ativo, rota, passo, unidades])

  const visiveis = useMemo(() => tiros.filter((t) => minutoRio(t.quando) <= min), [tiros, min])
  const porNivel = useMemo(() => {
    const c = { baixo: 0, medio: 0, alto: 0, critico: 0 }
    for (const u of unidades) c[risco[u.id]?.nivel ?? 'baixo'] += 1
    return c
  }, [unidades, risco])
  const afetados = useMemo(
    () =>
      agenda.filter((a) => {
        const n = risco[a.unidade_id]?.nivel
        return n === 'alto' || n === 'critico' || (n === 'medio' && a.tipo === 'visita')
      }).length,
    [agenda, risco],
  )
  const origem = unidades.find((u) => u.id === ORIGEM_ROTA)
  const rOrigem = riscoBase[ORIGEM_ROTA]

  return (
    <div className="dc" data-tema={tema} ref={raiz}>
      <header className="dc-topo">
        <span className="mf-marca">
          LEPV Rio
          <b className="ponto" />
        </span>
        <nav>
          <button onClick={() => ir('sala')}>Sala da gerente</button>
          <button onClick={() => ir('validacao')}>Validação</button>
          <button className="ativo" aria-current="page">
            Como funciona
          </button>
          <button className="mf-tema" onClick={alternar} aria-label="Alternar tema">
            {tema === 'escuro' ? 'claro' : 'escuro'}
          </button>
        </nav>
      </header>

      <section className="dc-abre">
        {FOTOS.capa && <img className="dc-abre-foto" src={FOTOS.capa.src} alt={FOTOS.capa.alt} />}
        <EfeitosCapa />
        <div className="dc-abre-texto">
          <h1>
            A gerente tem <em>48 minutos</em> para decidir se a clínica abre
          </h1>
          <p>Tiros perto da unidade, a equipe sem saber se sai para as visitas, pacientes marcados. A LEPV Rio junta os sinais e ajuda a decidir.</p>
        </div>
        <div className="dc-abre-selo" aria-label="Situação naquela manhã">
          <span>Rio de Janeiro</span>
          <i />
          <span>24/01/2025 · chuva</span>
          <i />
          <span className="hora">06:12</span>
          <i />
          <span className="tiros">{tiros.filter((t) => minutoRio(t.quando) <= minutos('06:12') && minutoRio(t.quando) >= minutos('04:00')).length || '–'} tiroteios desde 04:00</span>
        </div>
        {FOTOS.capa && <span className="dc-credito">{FOTOS.capa.credito}</span>}
      </section>

      <Problema />

      {ENREDO.filter((c) => !c.foto).map((c) => {
        const foto = c.foto ? FOTOS[c.foto] : undefined
        return (
          <section key={c.id} className="dc-cena">
            {foto ? (
              <figure className="dc-cena-foto">
                <img src={foto.src} alt={foto.alt} loading="lazy" />
                <figcaption>{foto.credito}</figcaption>
              </figure>
            ) : (
              <ol className="dc-escala" aria-label="Os quatro níveis do Programa Acesso">
                {(['baixo', 'medio', 'alto', 'critico'] as const).map((n) => (
                  <li key={n} className={n}>
                    <b>{ROTULO[n]}</b>
                    <span>{EFEITO[n]}</span>
                  </li>
                ))}
              </ol>
            )}
            <div className="dc-cena-texto">
              <span className="mc-selo">{c.rotulo}</span>
              <h2>{c.titulo}</h2>
              <p>{c.texto}</p>
              {c.fonte && <small>{c.fonte}</small>}
            </div>
          </section>
        )
      })}

      <div className="dc-palco">
        <MapaComando
          tema={tema}
          unidades={unidades}
          tiros={ativo >= 2 ? visiveis : []}
          agenda={ativo >= 1 ? agenda : []}
          risco={ativo >= 2 ? risco : {}}
          min={min}
          rota={ativo >= 5 ? rota : null}
          tocando={false}
          selecionado={ativo >= 3 && ativo <= 4 ? ORIGEM_ROTA : undefined}
          onSelecionar={() => {}}
          camera={camera}
          corRota="#8e1b2c"
        />
        <div className={`dc-cidade${ativo === 0 ? ' on' : ''}`} aria-hidden>
          Rio de Janeiro
        </div>
        <ol className="dc-progresso" aria-hidden>
          {PASSOS.slice(1).map((p, i) => (
            <li key={p.id} className={i + 1 <= ativo ? 'on' : ''} />
          ))}
        </ol>
      </div>

      <div className="dc-passos">
        {PASSOS.map((p, i) => {
          return (
            <section key={p.id} data-passo={i} className={`dc-passo ${p.id}${ativo === i ? ' ativo' : ''}`}>
              <div className="dc-cartao">
                <span className="mc-selo">{p.rotulo}</span>
                {i > 0 && p.id !== 'fim' && (
                  <div className="dc-hora-passo">
                    <b>{hhmm(p.min)}</b>
                    <span>24/01/2025</span>
                  </div>
                )}
                <h2>{p.frase}</h2>

                {p.id === 'rede' && (
                  <div className="dc-comp dc-kpi">
                    <b>{unidades.length || '…'}</b>
                    <span>unidades · {agenda.length} atendimentos marcados</span>
                  </div>
                )}

                {p.id === 'sinal' && (
                  <ul className="dc-comp dc-tiros">
                    {visiveis.slice(-4).map((t) => (
                      <li key={t.id}>
                        <b>{hhmm(minutoRio(t.quando))}</b>
                        <span>{t.acao_policial ? 'ação policial' : 'disparos'}</span>
                        <span>{t.vitimas ? `${t.vitimas} vítimas` : 'sem vítimas'}</span>
                      </li>
                    ))}
                    <li className="fonte">
                      Fogo Cruzado · {visiveis.length} {visiveis.length === 1 ? 'registro' : 'registros'} até {hhmm(min)}
                    </li>
                  </ul>
                )}

                {p.id === 'agente' && origem && (
                  <div className="dc-comp">
                    <strong>{nomeCurto(origem.nome)}</strong>
                    <div className={`mc-nivel ${rOrigem?.nivel ?? 'baixo'}`}>
                      <b>{ROTULO[rOrigem?.nivel ?? 'baixo']}</b> regra {rOrigem?.regra_id ?? '—'}
                    </div>
                    <ul className="mc-evid">
                      {rOrigem?.evidencias.slice(0, 4).map((e) => (
                        <li key={e.id}>
                          × {e.quando.slice(11, 16)} · {e.distancia_m} m
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {p.id === 'gerente' && (
                  <div className="dc-comp dc-decisao">
                    <span className="dc-mini">agente propõe</span>
                    <div className="mc-nivel medio">
                      <b>Médio</b> {EFEITO.medio}
                    </div>
                    <div className="dc-botoes">
                      <button tabIndex={-1}>aprovar médio</button>
                      <button tabIndex={-1} className="escolhido">
                        subir para alto
                      </button>
                    </div>
                    <span className="dc-mini">a unidade adiou a abertura, como registrou a CNN</span>
                  </div>
                )}

                {p.id === 'paciente' && rota && (
                  <div className="dc-comp dc-sms">
                    <span className="dc-mini">aviso ao paciente · fictício</span>
                    <p>
                      Seu pré-natal hoje pode ser na <b>{nomeCurto(rota.destino_unidade.nome)}</b>.
                    </p>
                    <p className="mc-linha">
                      Linha {rota.linha ?? 'a pé'} · {Math.round(rota.duracao_min)} min
                    </p>
                  </div>
                )}

                {p.id === 'panorama' && (
                  <div className="dc-comp dc-panorama">
                    <span className="dc-mini">dado histórico · 24/01/2025 · situação às {hhmm(min)}</span>
                    <div className="dc-pn-numeros">
                      <div>
                        <b>{unidades.length || '…'}</b>
                        <span>unidades monitoradas</span>
                      </div>
                      <div className={visiveis.length ? 'destaque' : ''}>
                        <b>{visiveis.length}</b>
                        <span>{visiveis.length === 1 ? 'tiroteio' : 'tiroteios'} até {hhmm(min)}</span>
                      </div>
                      <div className={afetados ? 'destaque' : ''}>
                        <b>{afetados}</b>
                        <span>atendimentos afetados</span>
                      </div>
                    </div>
                    <div className="dc-pn-niveis">
                      {NIVEIS_PAINEL.map((n) => (
                        <span key={n} className={`nv ${n}`}>
                          <b>{porNivel[n]}</b> {ROTULO[n]}
                        </span>
                      ))}
                    </div>
                    <ol className="dc-pn-trilho" aria-label="Fluxo do produto">
                      <li>
                        <b>1</b> Sinal <small>tiroteio ou relato</small>
                      </li>
                      <li>
                        <b>2</b> Agente investiga <small>regra, tiroteios, agenda</small>
                      </li>
                      <li>
                        <b>3</b> Gerente decide <small>alto e crítico só com aprovação</small>
                      </li>
                      <li>
                        <b>4</b> Paciente avisado <small>unidade aberta e ônibus</small>
                      </li>
                    </ol>
                    <small className="dc-pn-fontes">
                      Tiroteios: Fogo Cruzado · Unidades: CNES · Agenda e pacientes fictícios · Níveis: regra-guarda, proposta
                      do time para a SMS calibrar · Linha: GTFS da SMTR
                    </small>
                  </div>
                )}

                {p.id === 'fim' && (
                  <button className="mf-cta" onClick={() => ir('sala')}>
                    entrar na sala da gerente →
                  </button>
                )}
              </div>
            </section>
          )
        })}
      </div>
    </div>
  )
}

/** As três cenas do problema numa seção só: dados e fontes à esquerda, as fotos num carrossel ao lado. */
const PROBLEMA = ENREDO.filter((c) => c.foto)
const TROCA_MS = 6000

function Problema() {
  const [i, setI] = useState(0)
  const [pausa, setPausa] = useState(false)

  // avança sozinho; parar o mouse em cima pausa, e quem pede menos movimento não ganha troca automática
  useEffect(() => {
    if (pausa || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
    const t = window.setTimeout(() => setI((x) => (x + 1) % PROBLEMA.length), TROCA_MS)
    return () => clearTimeout(t)
  }, [pausa, i])

  const atual = FOTOS[PROBLEMA[i].foto ?? '']

  return (
    <section className="dc-cena dc-problema" onMouseEnter={() => setPausa(true)} onMouseLeave={() => setPausa(false)}>
      <div className="dc-problema-dados">
        <span className="mc-selo">o problema</span>
        <ol>
          {PROBLEMA.map((c, k) => (
            <li key={c.id} className={k === i ? 'on' : undefined} onClick={() => setI(k)}>
              <h2>{c.titulo}</h2>
              <p>{c.texto}</p>
              {c.fonte && <small>Fonte: {c.fonte}</small>}
            </li>
          ))}
        </ol>
      </div>
      <figure className="dc-cena-foto dc-carrossel" aria-roledescription="carrossel" aria-label="Fotos do problema">
        {PROBLEMA.map((c, k) => {
          const f = FOTOS[c.foto ?? '']
          return f ? (
            <img key={c.id} src={f.src} alt={f.alt} className={k === i ? 'on' : undefined} aria-hidden={k !== i} loading="lazy" />
          ) : null
        })}
        {atual && <figcaption>{atual.credito}</figcaption>}
        <div className="dc-carrossel-pontos">
          {PROBLEMA.map((c, k) => (
            <button
              key={c.id}
              className={k === i ? 'on' : undefined}
              onClick={() => setI(k)}
              aria-label={`Foto ${k + 1} de ${PROBLEMA.length}: ${c.titulo}`}
              aria-current={k === i}
            />
          ))}
        </div>
      </figure>
    </section>
  )
}
