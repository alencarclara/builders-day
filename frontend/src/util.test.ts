import { describe, expect, it } from 'vitest'
import { distanciaM, filtrarPorClinica, horaLiteral, lerRota, nomeCurto } from './util'

describe('util', () => {
  it('limpa o nome do CNES', () => {
    expect(nomeCurto('SMS CF ZILDA ARNS AP 31')).toBe('Clínica da Família Zilda Arns')
    expect(nomeCurto('CF Zilda Arns')).toBe('Clínica da Família Zilda Arns')
  })

  it('lê a hora do relógio simulado sem converter fuso', () => {
    expect(horaLiteral('2025-01-24T06:12:00-03:00')).toBe('06:12')
  })

  it('rotas por hash', () => {
    expect(lerRota('#/validacao')).toBe('validacao')
    expect(lerRota('#/sala')).toBe('sala')
    expect(lerRota('')).toBe('manifesto')
    expect(lerRota('#/comando')).toBe('manifesto') // a aba Comando virou o passo 06 da página inicial
    expect(lerRota('#/manifesto')).toBe('manifesto')
  })

  it('distância em metros', () => {
    expect(Math.round(distanciaM({ lat: -22.85, lon: -43.27 }, { lat: -22.86, lon: -43.27 }))).toBe(1112)
  })

  it('filtra pela clínica do gerente e mostra tudo sem clínica', () => {
    const itens = [{ id: 1, unidade_id: 'a' }, { id: 2, unidade_id: 'b' }, { id: 3, unidade_id: 'a' }]
    expect(filtrarPorClinica(itens, 'a').map((i) => i.id)).toEqual([1, 3])
    expect(filtrarPorClinica(itens, '')).toHaveLength(3)
    expect(filtrarPorClinica(itens, 'z')).toEqual([])
  })
})
