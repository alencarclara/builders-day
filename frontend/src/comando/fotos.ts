// Fotos do discovery, uma por passo. Só imagens com licença livre (CC BY, CC BY-SA ou domínio público),
// servidas de frontend/public/fotos com o crédito exigido pela licença.
export interface Foto {
  src: string
  alt: string
  credito: string
}

export const FOTOS: Record<string, Foto | undefined> = {}
