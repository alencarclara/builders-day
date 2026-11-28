import { useCallback, useEffect, useState } from 'react'

export type Tema = 'escuro' | 'claro'

function lerTema(): Tema {
  try {
    const t = localStorage.getItem('tema')
    if (t === 'claro' || t === 'escuro') return t
  } catch {
    /* navegação privada: segue o padrão */
  }
  return 'escuro'
}

/** Tema escuro ou claro, guardado no navegador e aplicado no <html> para valer em todas as telas. */
export function useTema() {
  const [tema, setTema] = useState<Tema>(lerTema)
  useEffect(() => {
    document.documentElement.dataset.tema = tema
    try {
      localStorage.setItem('tema', tema)
    } catch {
      /* sem armazenamento: o tema vale só nesta visita */
    }
  }, [tema])
  const alternar = useCallback(() => setTema((t) => (t === 'escuro' ? 'claro' : 'escuro')), [])
  return { tema, alternar }
}
