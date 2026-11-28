import { afterEach, describe, expect, it, vi } from 'vitest'
import { detalheDoErro, horaPadraoLigacao, ligacaoAtiva, ligacoes, nivelVigente, ROTULO_LIGACAO, semEsquema } from './api'

afterEach(() => {
  vi.unstubAllGlobals()
})

function responder(status: number, corpo: unknown) {
  return vi.fn(async () => new Response(JSON.stringify(corpo), { status, headers: { 'content-type': 'application/json' } }))
}

describe('ligação agendada: cliente da API', () => {
  it('agenda com POST e {hora}', async () => {
    const criada = { id: '1', codigo: 'abc12', hora: '2026-11-28T18:30:00-03:00', status: 'agendada', pagina: 'https://x.up.railway.app/l/abc12' }
    const f = responder(201, criada)
    vi.stubGlobal('fetch', f)
    expect(await ligacoes.agendar('at 7', '18:30')).toEqual(criada)
    expect(f).toHaveBeenCalledWith(
      '/atendimentos/at%207/ligacao-agendada',
      expect.objectContaining({ method: 'POST', body: JSON.stringify({ hora: '18:30' }) }),
    )
  })

  it('cancela pelo código', async () => {
    const f = responder(200, { status: 'cancelada' })
    vi.stubGlobal('fetch', f)
    await ligacoes.cancelar('abc12')
    expect(f).toHaveBeenCalledWith('/l/abc12/cancelar', expect.objectContaining({ method: 'POST' }))
  })

  it('mostra o detail em texto do 409', async () => {
    vi.stubGlobal('fetch', responder(409, { detail: 'Paciente já tem ligação agendada' }))
    await expect(ligacoes.agendar('1', '18:30')).rejects.toThrow('Paciente já tem ligação agendada')
  })

  it('junta a lista de validação do 422', async () => {
    vi.stubGlobal('fetch', responder(422, { detail: [{ loc: ['body', 'hora'], msg: 'hora já passou', type: 'value_error' }] }))
    await expect(ligacoes.agendar('1', '01:00')).rejects.toThrow('hora já passou')
  })

  it('sem detail, mensagem por status', () => {
    expect(detalheDoErro(null, 429)).toMatch(/Espere/)
    expect(detalheDoErro({ detail: [] }, 500)).toBe('Erro 500 ao falar com o servidor.')
    expect(detalheDoErro({ detail: ['a', { msg: 'b' }] }, 422)).toBe('a; b')
  })

  it('rede fora vira erro legível', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('fail'))))
    await expect(ligacoes.cancelar('x')).rejects.toThrow('Sem conexão')
  })
})

describe('ligação agendada: ajudantes', () => {
  it('hora padrão é agora + 2 min em Brasília', () => {
    expect(horaPadraoLigacao(new Date('2026-11-28T19:15:00Z'))).toBe('16:17')
    expect(horaPadraoLigacao(new Date('2026-11-29T02:59:00Z'))).toBe('00:01')
  })

  it('URL sem esquema', () => {
    expect(semEsquema('https://bd.up.railway.app/l/abc12')).toBe('bd.up.railway.app/l/abc12')
    expect(semEsquema('http://localhost:8000/l/x/')).toBe('localhost:8000/l/x')
  })

  it('rótulos e estado ativo', () => {
    expect(ROTULO_LIGACAO.tocando).toBe('chamando agora')
    expect(ligacaoAtiva('agendada')).toBe(true)
    expect(ligacaoAtiva('tocando')).toBe(true)
    expect(ligacaoAtiva('perdida')).toBe(false)
    expect(ligacaoAtiva(undefined)).toBe(false)
  })

  it('nível vigente vem da decisão vigente, não da pendente', () => {
    const decisoes = [
      { unidade_id: 'u1', status: 'pendente_aprovacao' as const, nivel: 'baixo' as const },
      { unidade_id: 'u1', status: 'vigente' as const, nivel: 'critico' as const },
    ]
    expect(nivelVigente('u1', decisoes)).toBe('critico')
    expect(nivelVigente('u2', decisoes, { nivel: 'alto', pendente: false })).toBe('alto')
    expect(nivelVigente('u2', decisoes, { nivel: 'alto', pendente: true })).toBeNull()
    expect(nivelVigente(undefined, decisoes)).toBeNull()
  })
})
