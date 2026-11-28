/* PROTÓTIPO DESCARTÁVEL — não é código de produção.
   Pergunta: como a Sala da gerente deve ser para alguém pouco acostumado a sistemas, com o mapa
   reduzido a um quadrado de localização?
   Três variações da rota #/sala, trocadas por ?variant=A|B|C (ex.: /?variant=B#/sala).
   Dados de exemplo fixos, fictícios; nenhum botão grava nada. */
import { useEffect, useState } from 'react'
import './prototipo.css'

type Nivel = 'baixo' | 'medio' | 'alto' | 'critico'
const ROTULO: Record<Nivel, string> = { baixo: 'BAIXO', medio: 'MÉDIO', alto: 'ALTO', critico: 'CRÍTICO' }
const EFEITO: Record<Nivel, string> = {
  baixo: 'funcionamento normal',
  medio: 'atende com atenção redobrada',
  alto: 'fechar temporariamente',
  critico: 'fechar e abrigar a equipe',
}

const FILA = [
  { id: 'a', nome: 'Clínica da Família Adib Jatene', nivel: 'alto' as Nivel, espera: 'há 4 min', aberta: true },
  { id: 'b', nome: 'Clínica da Família Felippe Cardoso', nivel: 'alto' as Nivel, espera: 'há 9 min', aberta: true },
  { id: 'c', nome: 'Clínica da Família Zilda Arns', nivel: 'medio' as Nivel, espera: 'decidido 15:40', aberta: false },
  { id: 'd', nome: 'CMS Américo Veloso', nivel: 'medio' as Nivel, espera: 'decidido 15:12', aberta: false },
]
const PORQUES = [
  { hora: '16:00', fonte: 'Relato da equipe', texto: 'Tiros na rua de trás da unidade.' },
  { hora: '16:02', fonte: 'Sua resposta', texto: 'A cerca de 100 m, e ainda está acontecendo.' },
  { hora: '16:03', fonte: 'Fogo Cruzado', texto: 'Ainda sem registro. O atraso é normal nos primeiros minutos.' },
  { hora: '16:03', fonte: 'Regra do time (proposta)', texto: 'Indicaria médio. O agente subiu para alto porque o tiroteio está em curso.' },
]
const SE_APROVAR = [
  'A unidade fecha agora e reavalia às 17:00',
  '8 pacientes de hoje são avisados: remarcar ou ir a outra clínica',
  'A equipe recebe a orientação de abrigo, longe das janelas',
]
const VIZINHAS = [
  { nome: 'Clínica da Família Felippe Cardoso', dist: '1,2 km', estado: 'aguarda decisão' },
  { nome: 'CMS Américo Veloso', dist: '1,9 km', estado: 'aberta' },
  { nome: 'Clínica da Família Zilda Arns', dist: '2,4 km', estado: 'aberta' },
]
const PERGUNTA = { clinica: 'Clínica da Família Felippe Cardoso', texto: 'Os tiros que a equipe ouviu às 15:55 continuam ou já pararam?' }

function Selo({ n, grande }: { n: Nivel; grande?: boolean }) {
  return <span className={`pt-selo ${n}${grande ? ' grande' : ''}`}>{ROTULO[n]}</span>
}

/** Quadrado de localização: só onde fica a clínica e as vizinhas, em cor neutra, sem nível pintado. */
function MapaQuadrado({ lado = 240 }: { lado?: number }) {
  return (
    <figure className="pt-mapa" style={{ width: lado }}>
      <svg viewBox="0 0 200 200" role="img" aria-label="Localização da clínica e das unidades vizinhas">
        <rect width="200" height="200" className="chao" />
        <path d="M-10 70 L80 60 L140 90 L210 80 M60 -10 L80 60 L70 140 L90 210 M140 90 L150 210 M-10 150 L70 140 L150 160 L210 150" className="rua" />
        <circle cx="46" cy="44" r="5" className="viz" />
        <circle cx="158" cy="62" r="5" className="viz" />
        <circle cx="132" cy="168" r="5" className="viz" />
        <circle cx="96" cy="108" r="9" className="aqui" />
        <circle cx="96" cy="108" r="3.5" className="miolo" />
      </svg>
      <figcaption>
        <b>●</b> sua clínica &nbsp; <i>●</i> unidades vizinhas
        <small>Mostra só a localização. Não é mapa de risco.</small>
      </figcaption>
    </figure>
  )
}

function Topo() {
  return (
    <header className="pt-topo">
      <b>LEPV Rio</b>
      <span className="pt-aba">Sala da gerente</span>
      <span className="pt-flex" />
      <span className="pt-hora">16:04 · ao vivo</span>
      <span className="pt-quem">Gerente de <b>Clínica da Família Adib Jatene</b></span>
      <button className="pt-btn">+ Novo relato</button>
    </header>
  )
}

function Porques() {
  return (
    <ul className="pt-porques">
      {PORQUES.map((p) => (
        <li key={p.fonte}>
          <time>{p.hora}</time>
          <div>
            <b>{p.fonte}</b>
            <span>{p.texto}</span>
          </div>
        </li>
      ))}
    </ul>
  )
}

function Botoes({ nivel }: { nivel: Nivel }) {
  return (
    <div className="pt-botoes">
      <button className="pt-btn primario">✔ Aprovar {ROTULO[nivel].toLowerCase()}</button>
      <button className="pt-btn">Mudar o nível</button>
      <button className="pt-btn quieto">Descartar</button>
    </div>
  )
}

/* ------------------------------------------------------------------ A: fila e detalhe */
function VarianteA() {
  const [sel, setSel] = useState('a')
  const u = FILA.find((f) => f.id === sel) ?? FILA[0]
  return (
    <div className="pt pt-a">
      <Topo />
      <div className="pt-faixa">
        <span>⚠ O agente tem <b>1 pergunta</b> para você e está parado esperando.</span>
        <button className="pt-btn">Responder</button>
      </div>
      <aside className="pt-fila">
        <h2>Precisa da sua decisão ({FILA.filter((f) => f.aberta).length})</h2>
        {FILA.filter((f) => f.aberta).map((f) => (
          <button key={f.id} className={f.id === sel ? 'pt-linha ativa' : 'pt-linha'} onClick={() => setSel(f.id)}>
            <span>{f.nome}<small>{f.espera}</small></span>
            <Selo n={f.nivel} />
          </button>
        ))}
        <h2>Já decidido hoje ({FILA.filter((f) => !f.aberta).length})</h2>
        {FILA.filter((f) => !f.aberta).map((f) => (
          <button key={f.id} className={f.id === sel ? 'pt-linha ativa' : 'pt-linha'} onClick={() => setSel(f.id)}>
            <span>{f.nome}<small>{f.espera}</small></span>
            <Selo n={f.nivel} />
          </button>
        ))}
        <MapaQuadrado lado={220} />
      </aside>
      <main className="pt-detalhe">
        <h1>{u.nome}</h1>
        <div className={`pt-proposta ${u.nivel}`}>
          <Selo n={u.nivel} grande />
          <p>O agente propõe <b>{EFEITO[u.nivel]}</b>.</p>
        </div>
        {u.aberta ? <Botoes nivel={u.nivel} /> : <p className="pt-mudo">Decidido hoje. Nada a fazer aqui.</p>}
        <h3>Por quê</h3>
        <Porques />
        <h3>Se você aprovar</h3>
        <ul className="pt-lista">{SE_APROVAR.map((s) => <li key={s}>{s}</li>)}</ul>
        <details><summary>Ver o raciocínio completo e os passos do agente</summary><p className="pt-mudo">Rastro de auditoria, com os códigos internos.</p></details>
      </main>
    </div>
  )
}

/* ------------------------------------------------------------------ B: uma decisão por vez */
function VarianteB() {
  return (
    <div className="pt pt-b">
      <Topo />
      <main>
        <p className="pt-passo">Decisão 1 de 2 que esperam você</p>
        <h1>O agente propõe fechar a Clínica da Família Adib Jatene agora.</h1>
        <div className="pt-b-meio">
          <section>
            <div className="pt-proposta alto"><Selo n="alto" grande /><p>Nível <b>alto</b>: {EFEITO.alto}.</p></div>
            <h3>O que o agente viu</h3>
            <Porques />
          </section>
          <MapaQuadrado lado={260} />
        </div>
        <h3>O que acontece se você aprovar</h3>
        <ol className="pt-lista num">{SE_APROVAR.map((s) => <li key={s}>{s}</li>)}</ol>
        <div className="pt-b-acao">
          <button className="pt-btn primario enorme">✔ Aprovar o fechamento</button>
          <button className="pt-btn enorme">Não concordo: mudar o nível</button>
        </div>
        <p className="pt-mudo centro">Nada é enviado a pacientes ou à equipe antes da sua aprovação. <u>Pular para a próxima</u></p>
      </main>
    </div>
  )
}

/* ------------------------------------------------------------------ C: a página da minha clínica */
function VarianteC() {
  return (
    <div className="pt pt-c">
      <Topo />
      <section className="pt-c-estado alto">
        <div>
          <small>Sua clínica agora</small>
          <h1>Clínica da Família Adib Jatene</h1>
          <p>Aberta. O agente propõe <b>fechar temporariamente</b> e espera a sua decisão há 4 min.</p>
        </div>
        <div className="pt-c-botoes">
          <Selo n="alto" grande />
          <button className="pt-btn primario">✔ Aprovar alto</button>
          <button className="pt-btn">Mudar o nível</button>
        </div>
      </section>
      <div className="pt-c-grade">
        <article>
          <h3>Por que o agente propõe isso</h3>
          <Porques />
        </article>
        <article>
          <h3>Onde fica</h3>
          <MapaQuadrado lado={230} />
        </article>
        <article>
          <h3>Pacientes de hoje</h3>
          <p className="pt-numero">8</p>
          <p>perdem o atendimento se a unidade fechar. O agente avisa cada um e oferece remarcar ou ir a outra clínica.</p>
          <button className="pt-btn">Ver a agenda</button>
        </article>
        <article>
          <h3>O agente perguntou</h3>
          <p className="pt-mudo">{PERGUNTA.clinica}</p>
          <p><b>{PERGUNTA.texto}</b></p>
          <div className="pt-botoes"><button className="pt-btn">Continuam</button><button className="pt-btn">Já pararam</button><button className="pt-btn quieto">Não sei</button></div>
        </article>
        <article className="largo">
          <h3>Unidades vizinhas, para onde encaminhar</h3>
          <table><tbody>{VIZINHAS.map((v) => <tr key={v.nome}><td>{v.nome}</td><td>{v.dist}</td><td>{v.estado}</td></tr>)}</tbody></table>
        </article>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ D, E, F: versão simples.
   Uma coisa por tela: a situação da minha clínica em uma frase e, no máximo, uma pergunta com
   duas respostas. Todo o resto fica atrás de "Ver por quê". São três estados da mesma tela. */
function Simples(p: { estado: 'decidir' | 'calmo' | 'pergunta' }) {
  const [aberto, setAberto] = useState(false)
  return (
    <div className="pt pt-s">
      <header className="pt-s-topo">
        <b>Clínica da Família Adib Jatene</b>
        <span>16:04</span>
      </header>
      <main>
        {p.estado === 'calmo' && (
          <>
            <div className="pt-s-bloco baixo">
              <span className="pt-s-icone">✓</span>
              <h1>Sua clínica está funcionando normalmente.</h1>
              <p>Nenhum tiroteio registrado por perto nas últimas horas.</p>
            </div>
            <button className="pt-s-btn contorno">Ouvi tiros ou soube de algo: avisar</button>
            <p className="pt-s-nota">Última conferência do agente às 16:00. A próxima é automática.</p>
          </>
        )}
        {p.estado === 'decidir' && (
          <>
            <div className="pt-s-bloco alto">
              <span className="pt-s-icone">!</span>
              <h1>Fechar a clínica agora?</h1>
              <p>A equipe avisou às 16:00 que há tiros a cerca de 100 m, e eles continuam.</p>
            </div>
            <button className="pt-s-btn sim">Sim, fechar a clínica</button>
            <button className="pt-s-btn contorno">Não, continuar atendendo</button>
            <p className="pt-s-nota">Se você fechar, os 8 pacientes de hoje são avisados e a clínica é reavaliada às 17:00.</p>
            <button className="pt-s-link" onClick={() => setAberto(!aberto)}>{aberto ? 'Esconder' : 'Ver por quê e onde'}</button>
            {aberto && (
              <div className="pt-s-mais">
                <Porques />
                <MapaQuadrado lado={220} />
              </div>
            )}
          </>
        )}
        {p.estado === 'pergunta' && (
          <>
            <div className="pt-s-bloco medio">
              <span className="pt-s-icone">?</span>
              <h1>Os tiros continuam ou já pararam?</h1>
              <p>O agente precisa da sua resposta para decidir se a clínica deve fechar.</p>
            </div>
            <button className="pt-s-btn sim">Continuam</button>
            <button className="pt-s-btn contorno">Já pararam</button>
            <button className="pt-s-btn contorno">Não sei</button>
          </>
        )}
      </main>
    </div>
  )
}
const VarianteD = () => <Simples estado="decidir" />
const VarianteE = () => <Simples estado="calmo" />
const VarianteF = () => <Simples estado="pergunta" />

/* ------------------------------------------------------------------ G: decisão + avisos + linha do tempo
   Baseada na referência da Milena: cartão de decisão à esquerda, avisos que saem ao aprovar à
   direita, linha do tempo embaixo. O mapa continua na página, colapsado num quadrado. */
const AVISOS_G = [
  { para: 'Equipe', quantos: '8 pessoas', canal: 'SMS', texto: 'Bom dia. Por avaliação de risco, a abertura de hoje está adiada. Não saiam para o território. Nova avaliação às 9h.' },
  { para: 'Pacientes com horário', quantos: '12 pacientes', canal: 'SMS e e-mail', texto: 'Olá. A Clínica da Família vai abrir mais tarde hoje por segurança. Responda REMARCAR para uma nova data ou aguarde novo aviso às 9h.' },
  { para: 'Coordenação da área', quantos: '1 pessoa', canal: 'E-mail', texto: 'Unidade em nível ALTO desde 06:40. Motivo e fontes no registro.' },
]
const LINHA_G = [
  { hora: '05:10', titulo: 'Tiroteio · 480 m · ação policial', fonte: 'Fogo Cruzado', tipo: 'fogo' },
  { hora: '06:15', titulo: 'Tiroteio · 320 m', fonte: 'Fogo Cruzado', tipo: 'fogo' },
  { hora: '06:22', titulo: '“Cinco disparos na rua de trás”', fonte: 'Relato da equipe', tipo: 'relato' },
  { hora: '06:30', titulo: 'Disparos relatados · 1,1 km', fonte: 'Relato de outra clínica', tipo: 'relato' },
  { hora: '07:00', titulo: 'Abertura prevista', fonte: '', tipo: 'marco' },
  { hora: '09:00', titulo: 'Reavaliação automática', fonte: 'Agendada pelo agente', tipo: 'futuro' },
]

function VarianteG() {
  const [mapaAberto, setMapaAberto] = useState(false)
  const [editando, setEditando] = useState<string | null>(null)
  return (
    <div className="pt pt-g">
      <header className="pt-topo">
        <b>LEPV Rio</b>
        <span className="pt-aba">Sala da gerente</span>
        <span className="pt-mudo">Validação</span>
        <span className="pt-hora">24/01/2025 · 06:40</span>
        <span className="pt-flex" />
        <span className="pt-quem">Gerente de <b>Clínica da Família Felippe Cardoso</b></span>
        <button className="pt-btn">+ Novo relato</button>
      </header>

      <div className={mapaAberto ? 'pt-g-grade mapa-aberto' : 'pt-g-grade'}>
        <section className="pt-g-cartao pt-g-decisao">
          <div className="pt-g-cab">
            <span>Clínica da Família Felippe Cardoso</span>
            <em>esperando você</em>
          </div>
          <small>O agente propõe</small>
          <div className="pt-g-nivel">
            <strong>ALTO</strong>
            <div>
              <b>Adiar a abertura até 09:00</b>
              <span>Confiança moderada a alta</span>
            </div>
          </div>
          <h4>Por quê</h4>
          <ol>
            <li>Relato da própria equipe às 06:22: cerca de cinco disparos na rua de trás, “bem perto”.</li>
            <li>2 tiroteios a menos de 500 m entre 05:10 e 06:15, um com ação policial.</li>
            <li>Outra clínica, a 1,1 km, relatou disparos às 06:30. Pode ser o mesmo episódio.</li>
          </ol>
          <div className="pt-g-diverge">
            <b>O agente foi além da regra</b>
            <span>A regra indicaria MÉDIO. O agente propõe ALTO porque o relato é da própria equipe, de 18 minutos atrás, e o Fogo Cruzado chega com atraso.</span>
            <u>Ver o raciocínio completo</u>
          </div>
          <div className="pt-g-duas">
            <div>
              <h4>Já feito sozinho</h4>
              <p>✓ 3 visitas domiciliares remarcadas</p>
              <p>✓ Equipe orientada a não sair ao território</p>
              <p>✓ Reavaliação agendada para 09:00</p>
            </div>
            <div>
              <h4>Aguardando</h4>
              <p>Pergunta à equipe: “Os disparos continuam?”</p>
              <p className="pt-mudo">enviada às 06:35 · o nível é recalculado quando responderem</p>
            </div>
          </div>
          <div className="pt-botoes">
            <button className="pt-btn primario">Aprovar ALTO e enviar avisos</button>
            <button className="pt-btn">Mudar nível</button>
            <button className="pt-btn quieto">Descartar</button>
          </div>
        </section>

        <aside className="pt-g-lado">
          <section className="pt-g-cartao">
            <h3>Avisos prontos</h3>
            <p className="pt-mudo">Saem por SMS e e-mail quando você aprovar o nível. Nada foi enviado ainda.</p>
            {AVISOS_G.map((a) => (
              <article key={a.para} className="pt-g-aviso">
                <header>
                  <span><b>{a.para}</b> · {a.quantos}</span>
                  <button onClick={() => setEditando(editando === a.para ? null : a.para)}>{editando === a.para ? 'Pronto' : 'Editar'}</button>
                </header>
                <i>{a.canal}</i>
                {editando === a.para ? <textarea defaultValue={a.texto} rows={4} /> : <p>{a.texto}</p>}
              </article>
            ))}
          </section>
          <section className="pt-g-cartao pt-g-reav">
            <div>
              <h4>Próxima reavaliação</h4>
              <p>O agente reabre se a situação acalmar</p>
            </div>
            <strong>09:00</strong>
          </section>
        </aside>

        <section className="pt-g-cartao pt-g-mapa">
          <header>
            <h4>Onde fica</h4>
            <button onClick={() => setMapaAberto(!mapaAberto)}>{mapaAberto ? '⤡ Recolher mapa' : '⤢ Ampliar mapa'}</button>
          </header>
          <svg viewBox="0 0 200 200" preserveAspectRatio="xMidYMid slice" role="img" aria-label="Localização da clínica e das unidades vizinhas">
            <rect width="200" height="200" className="chao" />
            <path d="M-10 70 L80 60 L140 90 L210 80 M60 -10 L80 60 L70 140 L90 210 M140 90 L150 210 M-10 150 L70 140 L150 160 L210 150" className="rua" />
            <circle cx="46" cy="44" r="5" className="viz" />
            <circle cx="158" cy="62" r="5" className="viz" />
            <circle cx="132" cy="168" r="5" className="viz" />
            <circle cx="96" cy="108" r="9" className="aqui" />
            <circle cx="96" cy="108" r="3.5" className="miolo" />
          </svg>
          <small>● sua clínica · ● unidades vizinhas. Na tela real entra o mapa de verdade neste quadro.</small>
        </section>

        <section className="pt-g-cartao pt-g-linha">
          <header>
            <h3>Linha do tempo de hoje · raio de 1,5 km</h3>
            <span className="pt-mudo">O Fogo Cruzado chega com atraso: relatos da equipe podem aparecer antes</span>
          </header>
          <ol>
            {LINHA_G.map((e) => (
              <li key={e.hora} className={e.tipo}>
                <i />
                <time>{e.hora}</time>
                <b>{e.titulo}</b>
                <span>{e.fonte}</span>
              </li>
            ))}
          </ol>
          <footer><i className="fogo" /> Registro do Fogo Cruzado <i className="relato" /> Relato de equipe</footer>
        </section>
      </div>
    </div>
  )
}

const VARIANTES = [
  { chave: 'A', nome: 'Fila e detalhe', C: VarianteA },
  { chave: 'B', nome: 'Uma decisão por vez', C: VarianteB },
  { chave: 'C', nome: 'A página da minha clínica', C: VarianteC },
  { chave: 'D', nome: 'Simples · decidir', C: VarianteD },
  { chave: 'E', nome: 'Simples · tudo normal', C: VarianteE },
  { chave: 'F', nome: 'Simples · pergunta do agente', C: VarianteF },
  { chave: 'G', nome: 'Decisão, avisos e linha do tempo', C: VarianteG },
]

export function varianteDaUrl(): string | null {
  return new URLSearchParams(globalThis.location?.search ?? '').get('variant')
}

export function SalaPrototipo() {
  const [chave, setChave] = useState(() => (varianteDaUrl() ?? 'A').toUpperCase())
  const i = Math.max(0, VARIANTES.findIndex((v) => v.chave === chave))
  const mudar = (d: number) => {
    const nova = VARIANTES[(i + d + VARIANTES.length) % VARIANTES.length].chave
    const url = new URL(location.href)
    url.searchParams.set('variant', nova)
    history.replaceState(null, '', url)
    setChave(nova)
  }
  useEffect(() => {
    const f = (e: KeyboardEvent) => {
      const el = document.activeElement
      if (el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || (el as HTMLElement).isContentEditable)) return
      if (e.key === 'ArrowLeft') mudar(-1)
      if (e.key === 'ArrowRight') mudar(1)
    }
    window.addEventListener('keydown', f)
    return () => window.removeEventListener('keydown', f)
  })
  const V = VARIANTES[i]
  return (
    <>
      <V.C />
      <nav className="pt-troca" aria-label="Variações do protótipo">
        <button onClick={() => mudar(-1)} aria-label="Anterior">←</button>
        <span>Protótipo · {V.chave} ({V.nome})</span>
        <button onClick={() => mudar(1)} aria-label="Próxima">→</button>
      </nav>
    </>
  )
}
