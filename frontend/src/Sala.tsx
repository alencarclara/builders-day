import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  acompanhar,
  api,
  NIVEIS,
  type Aviso,
  type Decisao,
  type DecisaoDetalhe,
  type EventoStream,
  type Nivel,
  type Painel,
  type PainelUnidade,
  type Passo,
  type Pendencia,
  type StatusExecucao,
} from './api'
import { Mapa } from './Mapa'
import { distanciaM, gravarGerente, hora, ir, lerGerente, NIVEL_EFEITO, NIVEL_ROTULO, nomeCurto, ROTULO_ORIGEM, temCoordenada } from './util'

type Aba = 'decisoes' | 'pendencias' | 'relato' | 'avisos'

interface ExecucaoAoVivo {
  id: string
  passos: Passo[]
  status: StatusExecucao
  resumo?: string
}

export function Sala() {
  const [painel, setPainel] = useState<Painel | null>(null)
  const [pendencias, setPendencias] = useState<Pendencia[]>([])
  const [avisos, setAvisos] = useState<Aviso[]>([])
  const [erro, setErro] = useState<string | null>(null)
  const [gerente, setGerente] = useState(lerGerente)
  const [aba, setAba] = useState<Aba>('decisoes')
  const [selecionada, setSelecionada] = useState<string | undefined>()
  const [exec, setExec] = useState<ExecucaoAoVivo | null>(null)
  const [celular, setCelular] = useState<Aviso | null>(null)
  const [relogio, setRelogio] = useState<string>(() => new Date().toISOString())

  const recarregar = useCallback(async () => {
    try {
      const [p, pe, av] = await Promise.all([api.painel(), api.pendencias(), api.avisos()])
      setPainel(p)
      setPendencias(pe.filter((x) => !x.resposta))
      setAvisos(av)
      return av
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
  const fechar = useRef<() => void>(() => {})
  const seguir = useCallback(
    (id: string) => {
      fechar.current()
      setExec({ id, passos: [], status: 'rodando' })
      fechar.current = acompanhar(
        id,
        (ev: EventoStream) => {
          if (ev.tipo === 'passo') {
            setExec((e) => (e && e.id === id ? { ...e, passos: [...e.passos.filter((p) => p.ordem !== ev.passo.ordem), ev.passo] } : e))
            return
          }
          setExec((e) => (e && e.id === id ? { ...e, status: ev.status, resumo: ev.resumo } : e))
          void recarregar().then((av) => {
            if (ev.tipo !== 'fim' || !av) return
            const doPaciente = av.find((a) => a.execucao_id === id && a.publico === 'paciente')
            if (doPaciente) setCelular(doPaciente)
          })
          if (ev.status === 'aguardando_humano') setAba('pendencias')
        },
        (msg) => setErro(msg),
      )
    },
    [recarregar],
  )
  useEffect(() => () => fechar.current(), [])

  const unidades = useMemo(() => painel?.unidades ?? [], [painel])
  const porId = useMemo(() => new Map(unidades.map((u) => [u.id, u])), [unidades])
  const decisoes = useMemo(() => painel?.decisoes ?? [], [painel])
  const pendentesAprov = decisoes.filter((d) => d.status === 'pendente_aprovacao' || d.status === 'revisao_manual')

  const decisaoSel = decisoes.find((d) => d.unidade_id === selecionada && (d.status === 'pendente_aprovacao' || d.status === 'revisao_manual')) ??
    decisoes.find((d) => d.unidade_id === selecionada)
  const unidadeSel = selecionada ? porId.get(selecionada) : undefined
  const evidencias = useMemo(() => {
    if (!decisaoSel?.ids_tiroteios?.length) return []
    const ids = new Set(decisaoSel.ids_tiroteios)
    return (painel?.tiroteios ?? []).filter((t) => ids.has(t.id))
  }, [decisaoSel, painel])

  const trajeto = useMemo(() => {
    if (!celular?.unidade_destino_id) return null
    const de = porId.get(celular.unidade_id)
    const para = porId.get(celular.unidade_destino_id)
    return de && para && temCoordenada(de) && temCoordenada(para) ? { de, para } : null
  }, [celular, porId])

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

  const centro: [number, number] = useMemo(() => {
    const cs = unidades.filter(temCoordenada)
    return cs.length ? [cs.reduce((s, u) => s + u.lon, 0) / cs.length, cs.reduce((s, u) => s + u.lat, 0) / cs.length] : [-43.33, -22.88]
  }, [unidades])

  return (
    <div className="sala">
      <header className="barra">
        <button className="marca" onClick={() => ir('capa')}>
          Copiloto do Programa Acesso
        </button>
        <nav className="abas-topo">
          <span className="on">Sala do gerente · ao vivo</span>
          <button className="link" onClick={() => ir('validacao')}>
            Validação 24/01/2025
          </button>
        </nav>
        <div className="relogio" title="Relógio do backend">
          <span className="hora">{hora(relogio)}</span>
          <span className="data">hoje</span>
          <span className="sim">ao vivo</span>
        </div>
        <span className="espaco" />
        <label className="operador">
          Gerente:
          <input
            value={gerente}
            list="gerentes"
            placeholder="seu nome"
            title="O nome vai para o registro de cada decisão"
            onChange={(e) => {
              setGerente(e.target.value)
              gravarGerente(e.target.value)
            }}
          />
          <datalist id="gerentes">
            <option value="Gerente da unidade" />
            <option value="Jurado (no papel de gerente)" />
          </datalist>
        </label>
        <button
          className="btn primario"
          disabled={exec?.status === 'rodando'}
          onClick={() => void acao(() => api.avaliar(selecionada ? [selecionada] : undefined))}
        >
          {exec?.status === 'rodando' ? 'Agente investigando…' : selecionada ? 'Avaliar esta unidade' : 'Pedir avaliação'}
        </button>
        <a className="link" href={api.decisoesCsv()} target="_blank" rel="noreferrer">
          decisoes.csv
        </a>
      </header>

      <section className="palco">
        <Mapa
          unidades={unidades.filter(temCoordenada)}
          tiroteios={evidencias}
          selecionada={selecionada}
          trajeto={trajeto}
          centro={centro}
          zoom={13.4}
          onSelecionar={(id) => {
            setSelecionada(id)
            setAba('decisoes')
          }}
        />
        <div className="legenda">
          {NIVEIS.map((n) => (
            <span className="item" key={n}>
              <i className="dot" style={{ background: `var(--${n})` }} />
              {NIVEL_ROTULO[n]} · {NIVEL_EFEITO[n].toLowerCase()}
            </span>
          ))}
          <span className="item">
            <i className="dot" style={{ background: '#9aa6a0' }} /> sem decisão hoje
          </span>
          <span className="item">
            <i className="dot anel" /> esperando aprovação do gerente
          </span>
          {evidencias.length > 0 && (
            <span className="item">
              <span className="cross">×</span> tiroteio citado na decisão aberta (hora)
            </span>
          )}
        </div>
        <div className="contadores">
          <div className="contador">
            <b>{pendentesAprov.length}</b>esperando você
          </div>
          <div className="contador">
            <b>{contagem.alto + contagem.critico}</b>em alto ou crítico
          </div>
          <div className="contador">
            <b>{contagem.medio}</b>em médio
          </div>
        </div>
        <Trilha exec={exec} porId={porId} onFechar={() => setExec(null)} />
        {celular && <Celular aviso={celular} onFechar={() => setCelular(null)} />}
      </section>

      <aside className="painel">
        <div className="abas" role="tablist">
          <BotaoAba aba="decisoes" atual={aba} setAba={setAba} rotulo="Decisões" n={pendentesAprov.length} />
          <BotaoAba aba="pendencias" atual={aba} setAba={setAba} rotulo="Perguntas" n={pendencias.length} alerta />
          <BotaoAba aba="relato" atual={aba} setAba={setAba} rotulo="Relato" />
          <BotaoAba aba="avisos" atual={aba} setAba={setAba} rotulo="Caixa de saída" n={avisos.length} />
        </div>
        {erro && (
          <div className="erro-box" onClick={() => setErro(null)}>
            {erro}
          </div>
        )}
        {semGerente && aba !== 'avisos' && <div className="nota-gerente">Preencha o nome do gerente no topo: ele vai para o registro de cada decisão.</div>}

        {aba === 'decisoes' && (
          <>
            {unidadeSel && !decisaoSel && (
              <div className="vazio">
                <b>{unidadeSel.nome}</b> não tem decisão hoje. Mande um relato da equipe ou peça a avaliação desta unidade.
              </div>
            )}
            {decisoes.length === 0 && <div className="vazio">Nenhuma decisão hoje. Mande um relato da equipe ou peça a avaliação.</div>}
            {decisoes.map((d) => (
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
            <p className="ajuda">Quando o agente não tem certeza (por exemplo, um lugar ambíguo no relato), ele pausa e pergunta. A mesma execução continua com a sua resposta.</p>
            {pendencias.length === 0 && <div className="vazio">Nenhuma pergunta do agente agora.</div>}
            {pendencias.map((p) => (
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
            unidades={unidades}
            inicial={selecionada}
            ocupado={exec?.status === 'rodando'}
            onEnviar={(uid, texto) => {
              setSelecionada(uid)
              void acao(() => api.relato(uid, texto, gerente.trim() || undefined))
            }}
          />
        )}

        {aba === 'avisos' && <CaixaSaida avisos={avisos} porId={porId} onAbrir={setCelular} />}
      </aside>
    </div>
  )
}

function BotaoAba(p: { aba: Aba; atual: Aba; setAba: (a: Aba) => void; rotulo: string; n?: number; alerta?: boolean }) {
  return (
    <button role="tab" aria-selected={p.aba === p.atual} className={p.aba === p.atual ? 'on' : ''} onClick={() => p.setAba(p.aba)}>
      {p.rotulo}
      {p.n ? <span className={`contagem${p.alerta ? ' alerta' : ''}`}>{p.n}</span> : null}
    </button>
  )
}

/* -------------------------------------------------------------- trilha */

function resumoEntrada(e: Record<string, unknown>): string {
  return Object.entries(e)
    .map(([k, v]) => `${k}=${typeof v === 'string' ? v : JSON.stringify(v)}`)
    .join(', ')
    .slice(0, 90)
}

function Trilha({ exec, porId, onFechar }: { exec: ExecucaoAoVivo | null; porId: Map<string, PainelUnidade>; onFechar: () => void }) {
  const fim = useRef<HTMLDivElement>(null)
  useEffect(() => {
    fim.current?.scrollIntoView({ block: 'nearest' })
  }, [exec?.passos.length])
  if (!exec) return null
  const modelos = [...new Set(exec.passos.map((p) => p.modelo).filter(Boolean))]
  const passos = [...exec.passos].sort((a, b) => a.ordem - b.ordem)
  return (
    <div className="trilha" aria-live="polite">
      <h3>
        Trilha do agente · execução {exec.id}
        {exec.status === 'rodando' && <span className="pulsa" />}
        <span className="estado">{ROTULO_STATUS[exec.status] ?? exec.status}</span>
        {modelos.length > 0 && <span className="chip modelo">modelo {modelos.join(', ')}</span>}
        <button className="fechar-trilha" onClick={onFechar} aria-label="Fechar trilha">
          ×
        </button>
      </h3>
      {passos.length === 0 && <div className="sutil">Esperando o primeiro passo…</div>}
      <ol>
        {passos.map((p) => {
          const uid = typeof p.entrada.unidade_id === 'string' ? porId.get(p.entrada.unidade_id)?.nome : undefined
          return (
            <li key={p.ordem} className={p.erro ? 'erro' : ''}>
              <span className="ord">{p.fase ? `${p.fase}${p.ordem}` : p.ordem}</span>
              <span className="chip" title={JSON.stringify(p.entrada)}>
                {p.ferramenta}
              </span>
              <span className="sutil">{uid ? nomeCurto(uid) : resumoEntrada(p.entrada)}</span>
              <span className="seta">→</span>
              <span>{p.saida.slice(0, 140)}</span>
              {p.origem && <span className={`chip origem ${p.origem}`}>{ROTULO_ORIGEM[p.origem] ?? p.origem}</span>}
              <span className="sutil">{p.duracao_ms} ms</span>
            </li>
          )
        })}
      </ol>
      {exec.resumo && <div className="sutil">{exec.resumo}</div>}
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

  return (
    <article className={`alerta${props.ativo ? ' ativo' : ''}${aberta ? ' aberta' : ''}`} onClick={props.onFocar}>
      <div className="topo">
        <div>
          <div className="nome">{nome}</div>
          <div className="tipo">
            {ROTULO_DECISAO[d.status] ?? d.status} · registrada às {hora(d.criada_em)}
            {d.motivo_pendencia ? ` · ${d.motivo_pendencia}` : ''}
          </div>
        </div>
        <span className={`tag ${d.nivel}`}>{NIVEL_ROTULO[d.nivel]}</span>
      </div>
      <div className="niveis">
        regra-guarda <span className={`tag ${d.nivel_regra}`}>{NIVEL_ROTULO[d.nivel_regra]}</span>
        <span>→ agente</span>
        {d.nivel_agente ? <span className={`tag ${d.nivel_agente}`}>{NIVEL_ROTULO[d.nivel_agente]}</span> : <span>sem proposta</span>}
        {d.nivel_agente && d.nivel !== d.nivel_agente && (
          <>
            <span>→ gerente</span>
            <span className={`tag ${d.nivel}`}>{NIVEL_ROTULO[d.nivel]}</span>
          </>
        )}
        {d.diverge_da_regra && <span className="diverge">diverge da regra</span>}
      </div>
      <p className="justificativa">{d.justificativa}</p>
      {d.divergencia_da_regra && <p className="justificativa sutil">Por que diverge: {d.divergencia_da_regra}</p>}
      {d.acoes.length > 0 && (
        <ul className="acoes-lista">
          {d.acoes.map((a, i) => (
            <li key={i}>{a}</li>
          ))}
        </ul>
      )}
      {evid.length > 0 && (
        <div className="evidencias">
          Evidência:{' '}
          {evid.map((t) => (
            <span key={t.id} className="evid">
              tiroteio às {hora(t.quando)}
              {unidade && temCoordenada(unidade) ? `, a ${Math.round(distanciaM(unidade, t) / 10) * 10} m` : ''}
              {t.acao_policial ? ', ação policial' : ''}
              {t.vitimas ? `, ${t.vitimas} vítima(s)` : ''}
            </span>
          ))}
        </div>
      )}
      {d.reavaliar_em && <div className="tipo">Próxima avaliação às {hora(d.reavaliar_em)}</div>}

      {aberta && (
        <div onClick={(e) => e.stopPropagation()}>
          {modo === 'nada' && (
            <div className="acoes-alerta">
              <button className="btn ok pequeno" disabled={props.semGerente} title={props.semGerente ? 'Preencha o nome do gerente' : ''} onClick={props.onAprovar}>
                Aprovar {NIVEL_ROTULO[d.nivel]}
              </button>
              <button className="btn pequeno" disabled={props.semGerente} onClick={() => setModo('mudar')}>
                Mudar nível
              </button>
              <button className="btn pequeno" disabled={props.semGerente} onClick={() => setModo('descartar')}>
                Descartar
              </button>
            </div>
          )}
          {modo !== 'nada' && (
            <form
              className="ajuste"
              onSubmit={(e) => {
                e.preventDefault()
                if (!motivo.trim()) return
                if (modo === 'mudar') props.onMudar(nivel, motivo.trim())
                else props.onDescartar(motivo.trim())
                setModo('nada')
              }}
            >
              {modo === 'mudar' && (
                <select value={nivel} onChange={(e) => setNivel(e.target.value as Nivel)} aria-label="Novo nível">
                  {NIVEIS.map((n) => (
                    <option key={n} value={n}>
                      {NIVEL_ROTULO[n]} · {NIVEL_EFEITO[n]}
                    </option>
                  ))}
                </select>
              )}
              <textarea
                rows={2}
                required
                value={motivo}
                placeholder={modo === 'mudar' ? 'Motivo da mudança (vai para o registro)' : 'Por que descartar (vai para o registro)'}
                onChange={(e) => setMotivo(e.target.value)}
              />
              <div className="acoes-alerta">
                <button className="btn ok pequeno" disabled={!motivo.trim()}>
                  {modo === 'mudar' ? `Valer ${NIVEL_ROTULO[nivel]}` : 'Descartar decisão'}
                </button>
                <button type="button" className="btn pequeno" onClick={() => setModo('nada')}>
                  Cancelar
                </button>
              </div>
            </form>
          )}
        </div>
      )}
      {!aberta && d.gerente && (
        <div className="decidido">
          {d.status === 'descartada' ? 'Descartada' : `Vale ${NIVEL_ROTULO[d.nivel]}`} por {d.gerente}
          {d.decidida_em ? ` às ${hora(d.decidida_em)}` : ''} · registrado em decisoes.csv
        </div>
      )}
      {!aberta && !d.gerente && d.status === 'vigente' && <div className="decidido">Médio: o agente executou sozinho, como manda a regra.</div>}
      <div className="rodape-cartao" onClick={(e) => e.stopPropagation()}>
        <button className="link" onClick={props.onVerTrilha}>
          ver a trilha
        </button>
        <button
          className="link"
          onClick={() =>
            detalhe
              ? setDetalhe(null)
              : api
                  .decisao(d.id)
                  .then(setDetalhe)
                  .catch(() => {})
          }
        >
          {detalhe ? 'fechar o registro' : 'o registro completo'}
        </button>
        {d.modelo && <span className="sutil">{d.modelo}</span>}
      </div>
      {detalhe && (
        <div className="registro">
          {(detalhe.eventos ?? []).map((e, i) => (
            <div key={i}>
              {hora(e.criado_em)} · {ROTULO_DECISAO[e.status] ?? e.status}
              {e.nivel ? ` em ${NIVEL_ROTULO[e.nivel]}` : ''}
              {e.gerente ? ` · ${e.gerente}` : ''}
              {e.motivo ? ` · ${e.motivo}` : ''}
            </div>
          ))}
          <div>
            {(detalhe.passos ?? []).length} passos do agente · {(detalhe.avisos ?? []).length} avisos
          </div>
        </div>
      )}
    </article>
  )
}

/* -------------------------------------------------------------- pendência */

function CartaoPendencia(props: { p: Pendencia; nome: string; semGerente: boolean; onResponder: (r: string) => void }) {
  const [resposta, setResposta] = useState('')
  const { p } = props
  return (
    <article className="alerta aberta">
      <div className="topo">
        <div>
          <div className="nome">{props.nome}</div>
          <div className="tipo">
            {p.motivo} · perguntado às {hora(p.criada_em)}
          </div>
        </div>
        <span className="tag pergunta">pergunta</span>
      </div>
      <p className="justificativa">{p.pergunta}</p>
      <form
        className="ajuste"
        onSubmit={(e) => {
          e.preventDefault()
          if (resposta.trim()) props.onResponder(resposta.trim())
        }}
      >
        <textarea rows={2} value={resposta} placeholder="Sua resposta ao agente" onChange={(e) => setResposta(e.target.value)} />
        <button className="btn ok pequeno" disabled={props.semGerente || !resposta.trim()}>
          Responder e retomar o agente
        </button>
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
      className="relato"
      onSubmit={(e) => {
        e.preventDefault()
        if (uid && texto.trim()) {
          props.onEnviar(uid, texto.trim())
          setTexto('')
        }
      }}
    >
      <strong>Relato da equipe</strong>
      <p className="ajuda">O relato dispara o agente na hora, mesmo sem tiroteio confirmado. Ele localiza o lugar citado e pergunta se ficar em dúvida.</p>
      <select value={uid} onChange={(e) => setUid(e.target.value)} aria-label="Unidade de quem escreve">
        <option value="">Unidade de quem escreve…</option>
        {ordenadas.map((u) => (
          <option key={u.id} value={u.id}>
            {u.nome}
          </option>
        ))}
      </select>
      <textarea
        rows={3}
        placeholder="Ex.: ouvimos tiros na rua de trás da unidade às 6h20, a equipe da visita voltou"
        value={texto}
        maxLength={500}
        onChange={(e) => setTexto(e.target.value)}
      />
      <button className="btn primario" disabled={props.ocupado || !uid || !texto.trim()}>
        {props.ocupado ? 'Agente investigando…' : 'Enviar relato ao agente'}
      </button>
    </form>
  )
}

/* -------------------------------------------------------------- caixa de saída */

const PUBLICO: Record<string, string> = { paciente: 'Paciente', equipe: 'Equipe', coordenacao: 'Coordenação' }
const ENVIO: Record<string, string> = { caixa_de_saida: 'na caixa de saída', enviado: 'enviado', nao_enviado: 'não enviado' }

function CaixaSaida(props: { avisos: Aviso[]; porId: Map<string, PainelUnidade>; onAbrir: (a: Aviso) => void }) {
  if (props.avisos.length === 0) return <div className="vazio">Nenhum aviso ainda. Eles aparecem quando uma decisão passa a valer.</div>
  return (
    <>
      <p className="ajuda">Pacientes e agenda são fictícios ("Paciente 12"). Nada sai em alto ou crítico antes da aprovação do gerente.</p>
      {props.avisos.map((a) => (
        <article key={a.id} className={`aviso ${a.publico}`} onClick={() => a.publico === 'paciente' && props.onAbrir(a)}>
          <div className="topo">
            <span className="publico">
              {PUBLICO[a.publico] ?? a.publico}
              {a.paciente ? ` · ${a.paciente} (fictício)` : ''}
            </span>
            <span className="sutil">
              {hora(a.criado_em)} · {ENVIO[a.envio] ?? a.envio}
              {a.canal ? ` · ${a.canal}` : ''}
            </span>
          </div>
          <div className="tipo">{a.unidade_nome ?? props.porId.get(a.unidade_id)?.nome ?? a.unidade_id}</div>
          <p>{a.texto}</p>
          {a.publico === 'paciente' && <button className="link">ver no celular do paciente</button>}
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
    <div className="celular" ref={ref} tabIndex={-1} aria-label="Mensagem que o paciente recebe">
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
            <span className="meta">{ENVIO[a.envio] ?? a.envio}</span>
          </div>
          {a.unidade_destino_nome && (
            <div className="rota-card">
              <span className="linha">Unidade aberta: {nomeCurto(a.unidade_destino_nome)}</span>
              {a.servico && (
                <div className="rota-passo">
                  <span>serviço</span>
                  <span>
                    {a.servico}
                    {a.hora ? `, era às ${a.hora}` : ''}
                  </span>
                </div>
              )}
              {a.rota ? (
                <>
                  <div className="rota-passo">
                    <span>trajeto</span>
                    <span>{a.rota.resumo}</span>
                  </div>
                  <div className="rota-passo">
                    <span>tempo</span>
                    <span>
                      cerca de {a.rota.duracao_min} min ({ROTULO_ORIGEM[a.rota.origem] ?? a.rota.origem}, horário de agora)
                    </span>
                  </div>
                </>
              ) : (
                <div className="rota-passo">
                  <span>trajeto</span>
                  <span>sem rota calculada: a unidade aberta mais próxima em linha reta</span>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
