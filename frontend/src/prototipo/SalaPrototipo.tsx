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

const VARIANTES = [
  { chave: 'A', nome: 'Fila e detalhe', C: VarianteA },
  { chave: 'B', nome: 'Uma decisão por vez', C: VarianteB },
  { chave: 'C', nome: 'A página da minha clínica', C: VarianteC },
  { chave: 'D', nome: 'Simples · decidir', C: VarianteD },
  { chave: 'E', nome: 'Simples · tudo normal', C: VarianteE },
  { chave: 'F', nome: 'Simples · pergunta do agente', C: VarianteF },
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
