// Fotos do discovery, uma por passo. Só imagens com licença livre (CC BY, CC BY-SA ou domínio público),
// servidas de frontend/public/fotos sem alteração e com o crédito exigido pela licença.
export interface Foto {
  src: string
  alt: string
  credito: string
}

export const FOTOS: Record<string, Foto | undefined> = {
  rede: {
    src: '/fotos/clinica.jpg',
    alt: 'Interior de uma Clínica da Família no Rio de Janeiro',
    credito: 'Sebástian Freire / Flickr · CC BY-SA 2.0',
  },
  sinal: {
    src: '/fotos/operacao.jpg',
    alt: 'Blindado em rua do Complexo do Alemão durante operação',
    credito: 'Agência Brasil / Wikimedia Commons · domínio público',
  },
  gerente: {
    src: '/fotos/agente-saude.jpg',
    alt: 'Agente comunitária de saúde do SUS em visita domiciliar',
    credito: 'Paulo H. Carvalho / Agência Brasília · CC BY 2.0',
  },
  paciente: {
    src: '/fotos/gestante.jpg',
    alt: 'Gestante em consulta de pré-natal com médica do SUS',
    credito: 'Passarinho / Prefeitura de Olinda · CC BY 2.0',
  },
}
