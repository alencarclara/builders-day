import { useEffect, useRef, useState } from 'react'

/**
 * Chuva, trovão e tiros ao longe sobre a foto da capa. Tudo em canvas e opacidade: nada mexe no
 * layout. Para quando a capa sai da tela e não roda com "reduzir movimento" ligado.
 */
export function EfeitosCapa() {
  const tela = useRef<HTMLCanvasElement>(null)
  const raiz = useRef<HTMLDivElement>(null)
  const [clarao, setClarao] = useState(0) // muda a chave e reinicia a animação do trovão
  const [rajada, setRajada] = useState<{ id: number; x: number; y: number }[]>([])

  useEffect(() => {
    if (globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
    const c = tela.current
    const ctx = c?.getContext('2d')
    if (!c || !ctx) return

    let visivel = true
    const obs = new IntersectionObserver(([e]) => (visivel = e.isIntersecting))
    if (raiz.current) obs.observe(raiz.current)

    const medir = () => {
      c.width = c.clientWidth * devicePixelRatio
      c.height = c.clientHeight * devicePixelRatio
    }
    medir()
    addEventListener('resize', medir)

    // chuva: riscos finos inclinados, velocidades diferentes dão profundidade
    const gotas = Array.from({ length: 140 }, () => ({
      x: Math.random(),
      y: Math.random(),
      v: 0.6 + Math.random() * 0.9,
      l: 10 + Math.random() * 18,
      a: 0.08 + Math.random() * 0.18,
    }))
    let quadro = 0
    let antes = performance.now()
    const passo = (agora: number) => {
      quadro = requestAnimationFrame(passo)
      const dt = Math.min(48, agora - antes) / 16
      antes = agora
      if (!visivel) return
      const w = c.width
      const h = c.height
      ctx.clearRect(0, 0, w, h)
      ctx.lineWidth = devicePixelRatio
      for (const g of gotas) {
        g.y += (g.v * dt * 14 * devicePixelRatio) / h
        g.x -= (g.v * dt * 3 * devicePixelRatio) / w
        if (g.y > 1) {
          g.y = -0.05
          g.x = Math.random() * 1.1
        }
        const x = g.x * w
        const y = g.y * h
        ctx.strokeStyle = `rgba(220,230,245,${g.a})`
        ctx.beginPath()
        ctx.moveTo(x, y)
        ctx.lineTo(x - g.l * 0.22 * devicePixelRatio, y + g.l * devicePixelRatio)
        ctx.stroke()
      }
    }
    quadro = requestAnimationFrame(passo)

    // trovão: um clarão a cada 7 a 14 s
    let t1 = 0
    const trovao = () => {
      if (visivel) setClarao((n) => n + 1)
      t1 = window.setTimeout(trovao, 7000 + Math.random() * 7000)
    }
    t1 = window.setTimeout(trovao, 2500)

    // tiros ao longe: rajada de 3 a 5 clarões na encosta, a cada 4 a 9 s
    let t2 = 0
    let n = 0
    const tiros = () => {
      if (visivel) {
        const base = { x: 60 + Math.random() * 10, y: 28 + Math.random() * 8 }
        const k = 3 + Math.floor(Math.random() * 3)
        for (let i = 0; i < k; i++) {
          window.setTimeout(() => {
            const id = ++n
            setRajada((r) => [...r.slice(-6), { id, x: base.x + Math.random() * 2, y: base.y + Math.random() * 1.5 }])
            window.setTimeout(() => setRajada((r) => r.filter((p) => p.id !== id)), 260)
          }, i * (90 + Math.random() * 120))
        }
      }
      t2 = window.setTimeout(tiros, 4000 + Math.random() * 5000)
    }
    t2 = window.setTimeout(tiros, 1200)

    return () => {
      cancelAnimationFrame(quadro)
      clearTimeout(t1)
      clearTimeout(t2)
      removeEventListener('resize', medir)
      obs.disconnect()
    }
  }, [])

  return (
    <div className="dc-efeitos" ref={raiz} aria-hidden>
      <canvas ref={tela} className="dc-chuva" />
      {clarao > 0 && <div key={clarao} className="dc-trovao" />}
      {rajada.map((p) => (
        <span key={p.id} className="dc-tiro" style={{ left: `${p.x}%`, top: `${p.y}%` }} />
      ))}
    </div>
  )
}
