import { describe, expect, it } from 'vitest'
import { fraseDeEspera, frasePasso } from './frases'

const passo = (ferramenta: string, entrada: Record<string, unknown>, saida: unknown, erro = false) => ({
  ferramenta,
  entrada,
  saida: typeof saida === 'string' ? saida : JSON.stringify(saida),
  erro,
})

describe('frases da trilha', () => {
  it('tiroteios: nenhum e alguns', () => {
    const e = { unidade_id: 'u1', raio_m: 1000, horas_atras: 6 }
    expect(frasePasso(passo('buscar_tiroteios', e, { total: 0, tiroteios: [] })).texto).toBe(
      'Procurei tiroteios a até 1,0 km nas últimas 6 horas: nenhum registrado.',
    )
    const f = frasePasso(
      passo('buscar_tiroteios', e, {
        tiroteios: [
          { id: 't1', distancia_m: 640, quando: '2025-01-24T05:40:00-03:00' },
          { id: 't2', distancia_m: 280, quando: '2025-01-24T06:10:00-03:00' },
        ],
      }),
    )
    expect(f.texto).toContain('2 registros')
    expect(f.detalhe).toBe('O mais próximo a 280 m da unidade, o mais recente às 06:10')
  })

  it('relatos mostram o trecho e a hora', () => {
    const f = frasePasso(
      passo('ler_relatos', { horas_atras: 6 }, { relatos: [{ id: 'r1', quando: '2026-11-28T15:31:00-03:00', texto: 'Ouvimos tiros na rua de trás' }] }),
    )
    expect(f.texto).toBe('Li os relatos da equipe nas últimas 6 horas: 1 relato.')
    expect(f.detalhe).toBe('“Ouvimos tiros na rua de trás” · 15:31')
  })

  it('regra: concorda e diverge', () => {
    expect(frasePasso(passo('checar_regra', { nivel_proposto: 'medio' }, { concorda: true, nivel_regra: 'medio', nivel_proposto: 'medio' })).texto).toContain(
      'ela também indica',
    )
    expect(frasePasso(passo('checar_regra', { nivel_proposto: 'medio' }, { concorda: false, nivel_regra: 'alto', nivel_proposto: 'medio' })).texto).toContain(
      'eu ia propor',
    )
  })

  it('decisão pendente pede a aprovação e usa o nome da unidade', () => {
    const f = frasePasso(
      passo('registrar_decisao', { unidade_id: 'u1', nivel: 'alto', justificativa: 'Tiroteio a 280 m.' }, { status: 'pendente_aprovacao' }),
      (id) => (id === 'u1' ? 'CF Zilda Arns' : undefined),
    )
    expect(f.texto).toBe('Propus nível alto para Clínica da Família Zilda Arns e espero a sua aprovação.')
    expect(f.detalhe).toBe('Tiroteio a 280 m.')
  })

  it('erro, saída ilegível e ferramenta desconhecida não quebram', () => {
    expect(frasePasso(passo('registrar_decisao', {}, 'Use checar_regra antes.', true)).detalhe).toBe('Use checar_regra antes.')
    expect(frasePasso(passo('buscar_tiroteios', { raio_m: 500 }, '{"tiroteios": [{"id"')).texto).toBe('Procurei tiroteios a até 500 m.')
    expect(frasePasso(passo('ferramenta_nova', {}, '{}')).texto).toBe('ferramenta nova.')
  })

  it('conferência final e espera', () => {
    expect(frasePasso(passo('conferir_resultado', {}, { ok: false, falhas: ['Falta o aviso para: equipe.', 'x'] })).texto).toContain('faltam 2 itens')
    expect(fraseDeEspera('rodando', 3)).toBe('Pensando no próximo passo…')
    expect(fraseDeEspera('concluida', 3)).toBe('')
  })
})
