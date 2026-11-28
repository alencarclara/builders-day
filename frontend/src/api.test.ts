import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, interpretarEvento, rotasMock } from './api'

function responder(status: number, corpo: unknown, tipo = 'application/json') {
  return vi.fn(
    async () =>
      new Response(typeof corpo === 'string' ? corpo : JSON.stringify(corpo), { status, headers: { 'content-type': tipo } }),
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('camada da API', () => {
  it('usa a rota real quando ela responde JSON', async () => {
    const painel = { agora: '2026-11-28T12:00:00Z', origem: 'ao_vivo', unidades: [], decisoes: [] }
    const f = responder(200, painel)
    vi.stubGlobal('fetch', f)
    expect(await api.painel()).toEqual(painel)
    expect(f).toHaveBeenCalledWith('/painel', expect.objectContaining({ method: 'GET' }))
  })

  it('cai no mock quando a rota responde 404 e avisa qual rota', async () => {
    vi.stubGlobal('fetch', responder(404, { detail: 'Not Found' }))
    const p = await api.painel()
    expect(p.origem).toBe('sintetico')
    expect(p.unidades.length).toBeGreaterThan(5)
    expect(p.unidades.every((u) => typeof u.lat === 'number')).toBe(true)
    expect(rotasMock()).toContain('/painel')
  })

  it('cai no mock quando o servidor devolve HTML (rota ausente servida pelo front)', async () => {
    vi.stubGlobal('fetch', responder(200, '<!doctype html>', 'text/html'))
    const lista = await api.pendencias()
    expect(Array.isArray(lista)).toBe(true)
  })

  it('ação (POST) que falha nunca vira sucesso de mentira no mock', async () => {
    vi.stubGlobal('fetch', responder(405, { detail: 'Method Not Allowed' }))
    await expect(api.relato('9075143', 'ouvimos tiros na rua da unidade agora')).rejects.toThrow()
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('rede fora')))
    await expect(api.aprovar('d1', 'Ana')).rejects.toThrow(/Sem conexão/)
  })

  it('erro de verdade do backend não vira mock', async () => {
    vi.stubGlobal('fetch', responder(500, 'boom', 'text/plain'))
    await expect(api.painel()).rejects.toThrow(/500/)
  })

  it('aceita lista pura ou embrulhada em /avisos', async () => {
    vi.stubGlobal('fetch', responder(200, { avisos: [{ id: 'a1' }] }))
    expect((await api.avisos()).map((a) => a.id)).toEqual(['a1'])
  })

  it('envia os campos combinados ao mudar o nível', async () => {
    const f = responder(200, { execucao_id: 'e1' })
    vi.stubGlobal('fetch', f)
    await api.mudar('d1', 'medio', 'equipe confirmou calma', 'Ana')
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/decisoes/d1/mudar')
    expect(JSON.parse(init.body as string)).toEqual({ nivel: 'medio', motivo: 'equipe confirmou calma', gerente: 'Ana' })
  })
})

describe('interpretarEvento (SSE)', () => {
  it('lê evento nomeado de passo', () => {
    const data = JSON.stringify({ ordem: 1, ferramenta: 'buscar_tiroteios', entrada: {}, saida: 'x', duracao_ms: 3, origem: 'cache', erro: false })
    expect(interpretarEvento('passo', data)).toMatchObject({ tipo: 'passo', passo: { ferramenta: 'buscar_tiroteios', origem: 'cache' } })
  })

  it('lê mensagem sem nome com campo tipo', () => {
    expect(interpretarEvento(null, JSON.stringify({ tipo: 'fim', status: 'concluida' }))).toEqual({
      tipo: 'fim',
      status: 'concluida',
      resumo: undefined,
    })
  })

  it('ignora o que não é JSON', () => {
    expect(interpretarEvento(null, 'nada')).toBeNull()
  })
})
