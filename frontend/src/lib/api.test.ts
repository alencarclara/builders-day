import { describe, expect, it } from 'vitest'
import { apiUrl } from './api'

describe('apiUrl', () => {
  it('junta a base com o caminho sem barra dupla', () => {
    expect(apiUrl('/saude')).toMatch(/\/saude$/)
    expect(apiUrl('saude')).toMatch(/\/saude$/)
    expect(apiUrl('/saude')).not.toContain('//saude')
  })
})
