// Fotos do discovery, uma por passo. Só imagens com licença livre (CC BY, CC BY-SA ou domínio público),
// servidas de frontend/public/fotos sem alteração e com o crédito exigido pela licença.
export interface Foto {
  src: string
  alt: string
  credito: string
}

export const FOTOS: Record<string, Foto | undefined> = {
  parar: {
    src: '/fotos/clinica.jpg',
    alt: 'Interior de uma Clínica da Família no Rio de Janeiro',
    credito: 'Sebástian Freire / Flickr · CC BY-SA 2.0',
  },
  capa: {
    src: '/fotos/capa-penha.jpg',
    alt: 'Amanhecer de chuva numa rua da zona norte do Rio: uma Clínica da Família ainda fechada e uma profissional de saúde na porta, com a Igreja da Penha ao fundo',
    credito: 'Imagem ilustrativa gerada por IA (Canva)',
  },
  sozinha: {
    src: '/fotos/agente-saude.jpg',
    alt: 'Agente comunitária de saúde do SUS em visita domiciliar',
    credito: 'Paulo H. Carvalho / Agência Brasília · CC BY 2.0',
  },
  perde: {
    src: '/fotos/gestante.jpg',
    alt: 'Gestante em consulta de pré-natal com médica do SUS',
    credito: 'Passarinho / Prefeitura de Olinda · CC BY 2.0',
  },
}
