import { useEffect, useRef } from 'react'
import { ir } from '../util'
import { useTema } from './tema'

/** Manifesto: texto puro, guiado pela rolagem. Cada palavra acende quando entra na tela. */
const BLOCOS: { titulo: string; texto: string; grande?: boolean; nivel: 'baixo' | 'medio' | 'alto' | 'critico' }[] = [
  {
    titulo: 'o que é isto',
    nivel: 'baixo',
    texto: 'Linha de Evidências para Proteger Vidas. Um copiloto para a gerente da Clínica da Família. Ela decide. Ele investiga, propõe e cuida de quem ia ficar sem atendimento.',
    grande: true,
  },
  {
    titulo: 'o problema',
    nivel: 'critico',
    texto: 'De janeiro a outubro de 2025, unidades de saúde do Rio pararam 784 vezes por confronto armado. Cada vez, alguém decidiu sozinho, às seis da manhã, por telefone e WhatsApp.',
  },
  {
    titulo: 'o que já existe',
    nivel: 'medio',
    texto: 'A Secretaria tem um protocolo, o Programa Acesso, com quatro níveis: baixo, médio, alto e crítico. Falta quem junte os sinais antes de a unidade abrir.',
  },
  {
    titulo: 'o que o copiloto faz',
    nivel: 'alto',
    texto: 'Lê os tiroteios registrados e o relato da equipe. Consulta a regra. Forma uma opinião e explica cada passo. No médio, remarca as visitas sozinho. No alto e no crítico, espera a gerente.',
  },
  {
    titulo: 'quem não pode ficar para trás',
    nivel: 'baixo',
    texto: 'A gestante com pré-natal marcado recebe outra unidade aberta, a linha de ônibus e a hora em que ele passa. Fechar não pode significar perder o atendimento.',
    grande: true,
  },
  {
    titulo: 'o que ele nunca faz',
    nivel: 'critico',
    texto: 'Não fala de bairro perigoso. Não fecha uma unidade sem aprovação. Não esconde por que decidiu.',
  },
]

export function Manifesto() {
  const { tema, alternar } = useTema()
  const raiz = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const palavras = raiz.current?.querySelectorAll<HTMLElement>('.mf-p')
    if (!palavras) return
    if (globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      palavras.forEach((p) => p.classList.add('acesa'))
      return
    }
    const obs = new IntersectionObserver(
      (entradas) => {
        for (const e of entradas) if (e.isIntersecting) e.target.classList.add('acesa')
      },
      { rootMargin: '0px 0px -35% 0px' },
    )
    palavras.forEach((p) => obs.observe(p))
    return () => obs.disconnect()
  }, [])

  return (
    <div className="mf" data-tema={tema} ref={raiz}>
      <header className="mf-topo">
        <span className="mf-marca">
          LEPV <i>Rio</i>
          <b className="ponto" />
        </span>
        <nav>
          <button onClick={() => ir('comando')}>comando</button>
          <button className="mf-tema" onClick={alternar}>
            {tema === 'escuro' ? 'claro' : 'escuro'}
          </button>
        </nav>
      </header>

      <section className="mf-capa">
        <span className="mf-hora">06:12</span>
        <h1>
          A gerente tem <em>48 minutos</em> para decidir se a clínica abre.
        </h1>
        <ul className="mf-mono">
          <li>Penha, Rio de Janeiro. Um dia comum de operação.</li>
          <li>Não é uma ferramenta de segurança pública.</li>
          <li>É sobre manter a saúde funcionando quando o dia começa mal.</li>
        </ul>
        <span className="mf-rodape-capa">BUILDERS DAY RIO · 28 NOV 2026</span>
      </section>

      {BLOCOS.map((b, i) => (
        <section key={b.titulo} className={`mf-bloco ${b.nivel}${b.grande ? ' grande' : ''}`}>
          <h2>
            <span className="mf-num">{String(i + 1).padStart(2, '0')}</span> {b.titulo}
          </h2>
          <p>
            {b.texto.split(' ').map((w, i) => (
              <span key={i} className="mf-p">
                {w}{' '}
              </span>
            ))}
          </p>
        </section>
      ))}

      <section className="mf-fim">
        <p className="mf-mono">Fontes: O Globo (interrupções de unidades da SMS, jan a 15/out/2025); SMS Rio, Programa Acesso.</p>
        <button className="mf-cta" onClick={() => ir('comando')}>
          ver a LEPV Rio em ação →
        </button>
      </section>
    </div>
  )
}
