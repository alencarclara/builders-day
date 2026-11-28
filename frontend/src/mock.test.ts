import { describe, expect, it } from 'vitest'
import type { EventoStream } from './api'
import { MockBackend } from './mock'

describe('backend de exemplo', () => {
  it('começa com uma decisão alta esperando o gerente e uma pergunta do agente', () => {
    const m = new MockBackend(0)
    const p = m.painel()
    expect(p.decisoes[0].status).toBe('pendente_aprovacao')
    expect(p.unidades.some((u) => u.pendente)).toBe(true)
    expect(m.pendencias()).toHaveLength(1)
  })

  it('relato grave gera decisão pendente; aprovar roda a fase B e gera aviso ao paciente', async () => {
    const m = new MockBackend(0)
    const { execucao_id } = m.relato('6664075', 'ouvimos tiros na rua de trás da unidade às 6h20')
    const eventos: EventoStream[] = []
    m.acompanhar(execucao_id, (e) => eventos.push(e))
    await m.aguardar(execucao_id)
    expect(eventos.some((e) => e.tipo === 'passo' && e.passo.ferramenta === 'registrar_decisao')).toBe(true)
    expect(eventos.at(-1)).toMatchObject({ tipo: 'fim', status: 'concluida' })
    const d = m.painel().decisoes.find((x) => x.unidade_id === '6664075')!
    expect(d.status).toBe('pendente_aprovacao')

    const r = m.aprovar(d.id, 'Ana')
    expect(r.execucao_id).toBeTruthy()
    await m.aguardar(r.execucao_id!)
    const av = m.avisos().filter((a) => a.execucao_id === r.execucao_id)
    expect(av.map((a) => a.publico).sort()).toEqual(['coordenacao', 'equipe', 'paciente'])
    const paciente = av.find((a) => a.publico === 'paciente')!
    expect(paciente.paciente).toMatch(/^Paciente \d+$/)
    // tiroteio nunca aparece na mensagem ao paciente
    expect(paciente.texto).not.toMatch(/tiro/i)
    expect(m.painel().decisoes.find((x) => x.id === d.id)).toMatchObject({ status: 'vigente', gerente: 'Ana' })
  })

  it('mudar exige motivo e o nível do gerente passa a valer', () => {
    const m = new MockBackend(0)
    const d = m.painel().decisoes[0]
    expect(() => m.mudar(d.id, 'medio', ' ', 'Ana')).toThrow(/motivo/)
    m.mudar(d.id, 'medio', 'equipe no local diz que acalmou', 'Ana')
    const depois = m.decisao(d.id)
    expect(depois.nivel).toBe('medio')
    expect(depois.nivel_agente).toBe('alto')
    expect(depois.eventos?.at(-1)).toMatchObject({ gerente: 'Ana', motivo: 'equipe no local diz que acalmou' })
  })

  it('relato ambíguo pausa com pedir_humano e a resposta retoma a mesma execução', async () => {
    const m = new MockBackend(0)
    const { execucao_id } = m.relato('9075143', 'barulho estranho')
    await m.aguardar(execucao_id)
    const pend = m.pendencias().find((p) => p.execucao_id === execucao_id)!
    expect(pend).toBeTruthy()
    const r = m.responder(pend.id, 'Ana', 'foi perto da entrada da unidade')
    expect(r.execucao_id).toBe(execucao_id)
    await m.aguardar(execucao_id)
    expect(m.painel().decisoes.some((d) => d.execucao_id === execucao_id)).toBe(true)
  })

  it('placar só tem agente depois de rodar e marca o dado como histórico', () => {
    const m = new MockBackend(0)
    expect(m.placar()).toMatchObject({ status: 'nunca_rodou', origem: 'historico' })
    m.replayIniciar()
    const p = m.placar()
    expect(p.status).toBe('concluido')
    expect(p.resumo.citadas).toBe(6)
    expect(p.unidades.every((u) => u.agente !== null)).toBe(true)
  })
})
