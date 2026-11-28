# Telas da plataforma

Documento de trabalho do time · 28/11/2026. Segue o [PLANO.md](PLANO.md) (contrato da API na seção 2.5), o [REGRAS.md](REGRAS.md) e o diagrama **"Como o agente trabalha"** da Milena. Onde houver divergência, valem esses três.

O diagrama mostra o agente por dentro. Este documento mostra o que as pessoas **veem e tocam**. Cada etapa do diagrama tem um lugar na tela (seção 3).

## 1. Princípios

- **Mobile primeiro.** O gerente decide às 6h, no celular, antes de sair de casa. Tudo cabe numa coluna de cerca de 400 px.
- **O painel é a base, o resto aparece por cima.** Relato, trabalho do agente, pergunta e decisão abrem em **folhas que sobem do rodapé** (bottom sheets) ou num **mensageiro flutuante**, sem tirar o gerente do painel. Uma camada por vez.
- **Sem login.** Um seletor de gerente define a visão, e o nome escolhido vai para o registro.
- **Vocabulário da SMS:** unidade, equipe, nível (baixo, médio, alto, crítico).
- **Nenhum mapa de tiroteios e nenhum nome de bairro.** Tiroteio aparece só como evidência dentro de uma decisão.
- **Todo dado mostra hora e origem:** `ao vivo`, `cache`, `histórico`, `sintético` ou `simulado`. É o que separa produto de maquete, e cumpre a regra que desclassifica resultado fixo apresentado como ao vivo.
- **Alto, crítico, reabertura e "agente abaixo da regra" aparecem como "aguardando você"**, nunca como já feito (diagrama: "Gerente decide").
- **A regra-guarda é sempre "proposta do time para a SMS calibrar".**
- **Pacientes e agenda são sintéticos** ("Paciente 12"), e a tela diz isso.

## 2. Padrões de referência

Pegamos o **padrão** de cada app, nunca a marca, as cores ou os ícones delas.

| Referência | Padrão que usamos | Onde |
|---|---|---|
| Citymapper (notícias e alertas) | Feed de linhas curtas com hora, fonte e rótulo; faixa de alerta no topo | Painel ("O que aconteceu"), Meu atendimento |
| Noonlight | Um estado grande e uma ação principal enorme, impossível de errar | Cartão "Aguardando você" e botão de aprovar na Decisão |
| Life360 e Citymapper | Folha que sobe do rodapé sobre a tela de fundo, com alça para arrastar | Relato, Agente trabalhando, Decisão |
| Intercom | Mensageiro flutuante com balões, motivo da pergunta e respostas rápidas | Pergunta do agente |
| Moovit | Trajeto em etapas: caminhar, ônibus com número da linha, caminhar | Meu atendimento |

**Mapa no estilo Life360: não usamos.** Pins de lugares num mapa batem de frente com "nunca mapa de risco". O trajeto do usuário aparece em etapas, sem mapa.

## 3. Como o diagrama da Milena vira tela

| No diagrama | Na tela |
|---|---|
| **O que acorda o agente:** relato da equipe | Folha "Relato da equipe" (tela 3) |
| tiroteio novo | Linha no feed do Painel e o agente começa sozinho (P2: vigia) |
| reavaliação marcada | Contagem "nova avaliação às 9h" no Painel e na Caixa de saída |
| pedido do gerente | Botão **"Avaliar agora"** no Painel (`POST /avaliacao/rodar`) |
| **Fase A**, passos 1 a 4 (Investiga, Forma o nível, Consulta a regra-guarda, Registra) | Folha "Agente trabalhando" (tela 4), um passo por linha, com o **"Decidiu:"** de cada passo |
| **Faltou informação?** | Mensageiro "Pergunta do agente" (tela 5) |
| **Baixo ou médio:** vale na hora | O Painel mostra o nível novo e a fase B rodando |
| **Gerente decide:** alto ou crítico, reabrir, agente abaixo da regra | Folha "Decisão" (tela 6) |
| **Fase B**, passos 5 a 8 (Agenda, Cuida de cada paciente, Avisa, Confere) | Tela "Proteção em andamento" com a caixa de saída (tela 7) |
| **Volta**, passos 9 e 10 (Marca a reavaliação, Reavalia sozinho) | Linha "Volta" com o horário marcado (tela 7) e o cartão do Painel |
| **Freios:** rastro, origem, evidência real, se o agente falhar | Rastro abre de cada passo; rótulo de origem em tudo; estado "revisão manual · nível da regra" |

Os números de passo (1 a 10) são os **mesmos do diagrama**, na tela e no pitch.

## 4. Papéis

| Papel | O que faz | Onde |
|---|---|---|
| Gerente | Vê a unidade, aprova, muda ou descarta, responde o agente, pede avaliação | Painel e as folhas por cima dele |
| Equipe / ACS | Manda relato livre | Folha "Relato da equipe" |
| Jurado | Faz o papel do gerente e dá uma tarefa ao agente | Entrada guiada, depois as telas do gerente |
| Paciente (usuário do SUS) | Recebe o aviso e acompanha o atendimento | Tela 12, pelo link do aviso (✦ P2) |
| Coordenação da área | Vê várias unidades e o histórico | Painel com o seletor em "Coordenação" (P2) |

## 5. Telas

| # | Tela | Forma | API (PLANO 2.5) | Prioridade |
|---|---|---|---|---|
| 1 | Entrada | Tela cheia | `GET /saude` | P0 |
| 2 | Painel do gerente | Tela cheia (base) | `GET /painel`, `GET /pendencias`, `POST /avaliacao/rodar` | P0 |
| 3 | Relato da equipe | Folha que sobe | `POST /relatos` | P0 |
| 4 | Agente trabalhando | Folha que sobe | `GET /execucoes/{id}/stream` | P0 |
| 5 | Pergunta do agente | Mensageiro flutuante | `GET /pendencias`, `POST /pendencias/{id}/responder` | P0 |
| 6 | Decisão | Folha alta | `GET /decisoes/{id}`, `POST /decisoes/{id}/aprovar \| mudar \| descartar` | P0 |
| 7 | Proteção em andamento e caixa de saída | Tela cheia + aviso curto no topo | `GET /avisos`, `GET /execucoes/{id}/stream` | P0 |
| 8 | Validação | Tela cheia | `POST /replay/iniciar`, `GET /replay/placar` | P1 |
| 9 | Registro | Tela cheia | `GET /decisoes.csv`, `GET /decisoes/{id}` | P1 |
| 10 | Como funciona | Tela cheia, estática | — | P1 |
| 11 | Aviso ao paciente | E-mail ou SMS | sai de `redigir_aviso` | P1 |
| 12 | Meu atendimento ✦ | Página sem login | **rota nova, não está no PLANO:** `GET /atendimento/{codigo}` | P2 |

**Se faltar tempo**, o P0 cai para Entrada, Painel e a folha de Decisão, com o rastro do agente e a pergunta dentro dela.

### 1. Entrada
- Seletor de gerente e unidade, em lista de linhas.
- Status de `/saude`: "Fogo Cruzado ao vivo · 06:38" ou "dados em cache desde HH:MM".
- Guia em 3 passos para o jurado: entre como gerente, envie um relato, veja o agente trabalhar e decida.
- Campo opcional "receber os avisos deste teste" (e-mail). Só esse contato recebe envio real.
- Estados: API fora ("usando dados em cache"); limite de execuções ("limite desta hora atingido, tente às HH:MM").

### 2. Painel do gerente (a base)
De cima para baixo:
1. **Saudação e unidade:** "Bom dia, Ana · CF Exemplo · sábado, 28 nov".
2. **Cartão de estado, estilo Noonlight:** o nível vigente em letras grandes, na cor do nível. Se houver decisão pendente, vira "Aguardando você · Nível alto · Adiar a abertura até as 9h?" e abre a tela 6.
3. **Linha da Volta:** "Nova avaliação às 9h" (passo 9).
4. **"O que aconteceu", feed estilo Citymapper:** hora, quem (Equipe, Agente, Gerente) e o que, uma linha cada. Tiroteio não entra aqui como mapa nem distância; aparece como "Fogo Cruzado · registro novo perto da unidade" e o detalhe fica na Decisão.
5. **Outras unidades da área:** linhas com o nível em etiqueta.
6. **Duas ações fixas no rodapé:** "Relato da equipe" (abre a tela 3) e "Avaliar agora" (pedido do gerente).
7. **Bolha do agente** no canto, estilo Intercom, com um ponto quando há pergunta (abre a tela 5).

Estados: tudo calmo ("Nenhum registro perto das unidades nas últimas 6h"); agente rodando (o cartão mostra "Agente avaliando…" e abre a tela 4); revisão manual ("O agente não concluiu. Vale o nível da regra: médio").

### 3. Relato da equipe (folha)
- Sobe sobre o Painel escurecido, com alça.
- Unidade já preenchida, texto livre com exemplo real ("Ouvimos tiros na rua de trás da clínica"), botão **Enviar relato**.
- Ao enviar, a folha vira a tela 4 sem fechar.
- Erro: "Escreva o que a equipe viu ou ouviu."

### 4. Agente trabalhando (folha)
- Título com o gatilho: "Relato da equipe · 06:22".
- **Passos numerados como no diagrama**, agrupados por fase. Cada passo mostra o que fez, as ferramentas em etiquetas e **"Decidiu:"** em uma linha. Exemplo:
  - **1 Investiga** · `buscar_tiroteios` `ler_relatos` · Decidiu: raio de 1 km, últimas 3h.
  - **2 Forma o nível** · Decidiu: alto. Confia no Fogo Cruzado; o relato confirma.
  - **3 Consulta a regra-guarda** · `checar_regra` · Regra: alto (G2). Concorda.
  - **4 Registra a decisão** · `registrar_decisao` · Aguardando a gerente.
- Cada passo abre o rastro completo: entrada, saída, duração, origem.
- Botão no fim: "Ver a decisão".

### 5. Pergunta do agente (mensageiro)
- Flutua no canto inferior, sobre o Painel, estilo Intercom.
- Balão do relato original, balão do agente com a pergunta, etiqueta com o motivo ("relato ambíguo", "fontes se contradizem", "API fora do ar").
- Respostas rápidas em pílulas e campo livre. Responder retoma a mesma execução e abre a tela 4.

### 6. Decisão (folha alta)
- **Agente e regra lado a lado:** "Agente propõe: Alto" e "Regra-guarda: Alto · G2 · concorda". Se divergirem, a justificativa aparece em destaque. Se o agente propôs **menos** que a regra, a folha diz isso no topo (freio D3+).
- **O que fazer:** as ações propostas, em linguagem simples.
- **Por quê:** cada evidência com hora e origem. Nenhum mapa.
- **Avisos prontos:** público, canal e "sintético" quando for o caso.
- **Ação principal enorme, estilo Noonlight:** "Aprovar · adiar a abertura". Abaixo, "Mudar nível" e "Descartar".
- Depois de aprovar, a folha fecha e a tela 7 abre com um aviso curto no topo.

### 7. Proteção em andamento e caixa de saída
- **Aviso curto no topo** (some sozinho): "Aprovado por Ana às 06:41. O agente está cuidando dos pacientes."
- **Fase B, passos 5 a 8**, com o mesmo formato da tela 4: Agenda (3 atendimentos), Cuida de cada paciente (1 indicada para a CF Exemplo 2), Avisa (5 avisos), Confere (corrigiu 1 aviso sem horário).
- **Volta, passo 9:** "Nova avaliação às 9h. Se acalmar, o agente propõe reabrir."
- **Caixa de saída:** cada aviso com público, canal e status (`enviado`, `só na caixa · sintético`, `não enviado`). O aviso ao paciente abre "Ver como o paciente vê" (tela 12).

### 8. Validação
- Faixa fixa: **"REPLAY · 24/01/2025 · dados históricos · relógio simulado"**.
- Botão **Rodar backtest** ("executado às HH:MM"), placar regra × gabarito e agente × gabarito, vizinhas de controle, erros para baixo contados à parte, comentário do agente em cada erro.
- Limites: "um dia e seis unidades, tirados da imprensa (CNN Brasil, 24/01/2025)".

### 9. Registro
Decisões com nível do agente, nível da regra, decisão final, quem aprovou e quando, versões da regra e do prompt, modelo. **Exportar CSV.**

### 10. Como funciona
O diagrama da Milena em versão de tela: gatilhos, fases A e B, Volta, freios. Mais o que é sintético, o que é ao vivo e os limites.

### 11. Aviso ao paciente
> Olá. A Clínica da Família (exemplo) vai abrir mais tarde hoje por segurança. Seu atendimento pode ser feito na Clínica da Família (exemplo 2), a 1,8 km, que está atendendo. Rota de ônibus: [linha e ponto, pelo Google Maps]. Acompanhe: [link da tela 12 ✦]. Se preferir remarcar, fale com a sua equipe de saúde da família.

Já valem no código (`ferramentas/fase_b.py`): o aviso nunca diz que o caminho é seguro (M6) e não leva telefone, documento ou outro dado pessoal.

### 12. Meu atendimento ✦
> **Sugestão do Claude, P2.** Não está no PLANO. Se entrar, a rota nova vai para a seção 2.5 do PLANO no mesmo commit.

- Aberta pelo link único do aviso, sem login.
- **Faixa de situação no topo, estilo alerta do Citymapper:** "Sua unidade vai abrir mais tarde hoje".
- Unidade indicada, **trajeto em etapas estilo Moovit** (caminhe 4 min · ônibus 000, 15 min · caminhe 3 min), "rota calculada às HH:MM", horário da próxima avaliação.
- Quando a unidade reabre: "A unidade voltou a funcionar" (o aviso de volta já está no código).
- Não mostra tiroteio, mapa, bairro, motivo detalhado nem dados de outros usuários.
- Código aleatório e longo, link que expira, só leitura.
- **A combinar com a Milena:** o código proíbe telefone nos avisos. Esta página mostraria o telefone da equipe da unidade, que não é dado pessoal do usuário.

## 6. Regras para as folhas e os pop-ups

- **Uma camada por vez.** Folha sobre o Painel, nunca folha sobre folha. O mensageiro fecha quando uma folha abre.
- A folha tem **alça** e botão "Fechar" com rótulo. O fundo escurecido fecha a folha ao toque, menos na Decisão, para ninguém perder uma decisão por toque acidental.
- **Avisos curtos no topo** duram 4 segundos e nunca carregam uma decisão.
- **Nada importante só dentro de um pop-up:** o que o agente fez fica também no feed do Painel e no Registro.

## 7. Sem cara de IA

**Evitar:**
- gradiente roxo ou azul, vidro fosco, brilho;
- emoji e um ícone para cada item;
- tudo em cartão arredondado com sombra, ou cartão com faixa colorida na lateral;
- frases genéricas: "Bem-vindo", "Seu assistente inteligente", "Potencializado por IA";
- números inventados, gráficos decorativos, lorem ipsum;
- chat como tela principal (o agente trabalha, não fica conversando);
- tela inicial com mensagem bonita e um botão vazio.

**Fazer:**
- textos reais e curtos, na linguagem da SMS ("Adiar a abertura até as 9h?");
- cor só com significado: as 4 cores dos níveis e uma cor para o agente. O resto em preto, cinza e branco;
- hora e origem em tudo ("06:22 · Equipe · sem confirmação");
- uma decisão por tela, com uma ação principal grande;
- listas em linhas, não cartões, para unidades, feed e rastro;
- tipografia firme: títulos pesados, números em fonte monoespaçada;
- alvos de toque com pelo menos 44 px; testar no celular.

## 8. Fluxo do gerente (e do jurado na demo)

1. **Entrada:** escolhe um gerente e informa o próprio e-mail.
2. **Painel:** toca em "Relato da equipe".
3. **Folha do relato:** escreve e envia. A folha vira **Agente trabalhando** (passos 1 a 4).
4. Se o relato for ambíguo, o **mensageiro** pergunta; o jurado responde e o agente continua.
5. **Decisão:** vê agente e regra lado a lado e aprova.
6. **Proteção em andamento:** vê a fase B (passos 5 a 8), a Volta marcada e os avisos; recebe o e-mail.
7. Opcional: **Validação**, rodar o backtest.

## 9. Fluxo do usuário (paciente do SUS)

```mermaid
flowchart TD
    A["Decisão vale na unidade"] --> B{"Nível"}
    B -->|"médio: agente segue sozinho"| C["Visita remarcada"]
    B -->|"alto ou crítico: depois da aprovação"| D["Agente escolhe a unidade aberta e a rota"]
    C --> E["Aviso de remarcação"]
    D --> F["Aviso com unidade aberta, distância e rota"]
    E --> M["Meu atendimento ✦<br/>situação de agora"]
    F --> M
    M --> H{"O usuário"}
    H -->|"vai à outra unidade"| I["É atendido no mesmo dia"]
    H -->|"prefere remarcar"| J["Fala com a equipe"]
    I --> K["Volta: a unidade reabre"]
    J --> K
    K --> L["Aviso de que a unidade voltou a funcionar"]
```

- Os avisos saem antes de o usuário sair de casa, com gestante, curativo e vacina com prazo primeiro.
- Usuário sem contato: o aviso fica na caixa de saída como "sem contato", para a equipe ligar.
- Nenhuma unidade aberta com o serviço: o aviso diz só que o atendimento foi remarcado.
- Provedor fora do ar: o aviso fica "não enviado" e a execução segue.
- **Próximo passo:** responder pelo próprio aviso (REMARCAR) e envio pelo WhatsApp. Hoje a plataforma não recebe respostas, então o aviso não promete isso.

## 10. Pendências

- [ ] Marcell confirma as rotas da seção 2.5 com a Clara, incluindo `POST /avaliacao/rodar` para o "Avaliar agora".
- [ ] Decidir se a tela 12 (Meu atendimento ✦) entra como P2 e se ela pode mostrar o telefone da equipe.
- [ ] Escrever os textos de estado vazio e de erro no vocabulário da SMS.
- [ ] Testar o fluxo da demo numa aba anônima, no celular, antes das 17h00.
