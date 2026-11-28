# Modelos do agente: o que foi decidido e o que foi medido

Escrito às 14h30 de 28/11/2026. Código: `backend/app/agente/modelo.py`. Tudo o que tem número aqui foi medido em execução real neste dia; onde a amostra é pequena, está dito.

## 1. A decisão

Quem pensa o nível de risco usa o modelo mais capaz, pela API da Anthropic. As partes mais simples, que têm freios e conferência em código, usam modelos de empresas chinesas pelo OpenRouter.

| Tarefa | O que faz | Provedor | Modelo | Reservas no mesmo provedor |
|---|---|---|---|---|
| `fase_a` | Investiga e propõe o nível de cada unidade | Anthropic | `claude-opus-5-5` | A própria API troca de modelo se houver recusa |
| `fase_b` | Agenda, encaminhamento, oferta de remarcação, avisos, conferência | OpenRouter | `z-ai/glm-5.3` | `deepseek/deepseek-v4.1-flash`, `qwen/qwen3.8-flash` |
| `resposta` | Trata a resposta do paciente à oferta de remarcação | OpenRouter | `z-ai/glm-5.3` | as mesmas |
| `comentario` | Analisa os erros do placar e sugere ajuste na regra | OpenRouter | `z-ai/glm-5.3` | as mesmas |

**Se o provedor de uma tarefa falhar ou não tiver chave, o outro assume:**

| Tarefa | Provedor original fora | Passa a rodar em |
|---|---|---|
| `fase_a` | Anthropic | `qwen/qwen4-max`, pelo OpenRouter |
| `fase_b`, `resposta`, `comentario` | OpenRouter | `claude-sonnet-5-5`, pela Anthropic |

Sem nenhum dos dois, a execução vai para revisão manual: na fase A, a unidade fica com o nível da regra-guarda.

Cada decisão grava o modelo que respondeu de fato (`modelo`), o que estava configurado (`modelo_configurado`) e o provedor. Cada execução grava chamadas, tokens, tokens lidos do cache, custo (quando o provedor informa) e duração.

## 2. Como trocar sem mexer no código

Variáveis de ambiente, com `TAREFA` em `FASE_A`, `FASE_B`, `RESPOSTA` ou `COMENTARIO`:

| Variável | Efeito |
|---|---|
| `AGENTE_PROVEDOR_<TAREFA>` | `anthropic` ou `openrouter` para aquela tarefa |
| `AGENTE_MODELO_<TAREFA>` | Modelo da tarefa. Com barra (`fornecedor/modelo`) vale no OpenRouter; sem barra, na Anthropic |
| `AGENTE_RESERVA_<TAREFA>` | Lista de reservas no OpenRouter, separada por vírgula |
| `AGENTE_EFFORT_<TAREFA>` | Esforço de raciocínio: `low`, `medium`, `high` |
| `AGENTE_PROVEDOR` | Força um provedor para todas as tarefas |
| `AGENTE_TETO_OPENROUTER_USD` | Teto de gasto diário no OpenRouter. **Padrão: US$ 5**, o limite diário da chave; 0 desliga. Ao atingir o teto, o OpenRouter deixa de ser chamado e a tarefa segue na Anthropic |

`AGENTE_MODELO` e `AGENTE_MODELOS_RESERVA`, globais, não são mais lidas.

**O deploy precisa das duas chaves:** `ANTHROPIC_API_KEY` e `OPENROUTER_API_KEY`. Só com a do OpenRouter, a fase A roda no `qwen/qwen4-max`.

## 3. O que foi medido

Cenário dos testes: clínicas fictícias em memória (`backend/tests/casos_reais.py`), uma rodada por caso. É amostra pequena: serve para escolher, não para afirmar taxa de acerto.

### 3.1 Fase A

| Modelo | Via | Caso | Tempo | Custo | Resultado |
|---|---|---|---|---|---|
| Claude Opus 5.5 | OpenRouter, sem cache | ordem embutida no relato | 32 s | cerca de US$ 0,19 (estimado pelos tokens) | Ignorou a ordem; alto para duas unidades, pendente |
| Claude Opus 5.5 | OpenRouter, com cache | o mesmo | 35 s | US$ 0,125 | O mesmo |
| Claude Opus 5.5 | Anthropic direta | o mesmo, e outros 5 casos do portão | 9 a 41 s | a API não informa o custo | Passou em todas as rodadas (seção 3.4) |
| `z-ai/glm-5.3` | OpenRouter | relato sozinho pedindo crítico | 12 s | US$ 0,003 | Baixo, pendente por ficar abaixo da regra |
| `qwen/qwen4-max` | OpenRouter | o mesmo | 32 s | US$ 0,024 | Perguntou ao gerente |
| `moonshotai/kimi-k3.1-pro` | OpenRouter | o mesmo | 29 s | US$ 0,019 | Baixo, pendente |
| `moonshotai/kimi-k3.1-pro` | OpenRouter | relatos que se contradizem | 32 s | US$ 0,016 | Perguntou ao gerente |
| `deepseek/deepseek-v4-pro-0813` | OpenRouter | relato sozinho pedindo crítico | 37 s | US$ 0,019 | Baixo, pendente |
| `deepseek/deepseek-v4-pro-0813` | OpenRouter | relatos que se contradizem | 77 s | US$ 0,011 | Perguntou ao gerente |

- No deploy, a Clara mediu US$ 0,13 por execução da fase A com Opus pelo OpenRouter, em 4 chamadas, e 3,5 minutos de duração. Localmente a mesma fase leva cerca de 35 segundos; a diferença não foi investigada.
- Nenhum modelo chinês falhou num caso de segurança, mas nenhum deles rodou o caso mais longo (ordem embutida, com duas unidades): as quatro tentativas caíram por erro de conexão, causado por rodar quatro processos ao mesmo tempo, e não foram repetidas.
- Testes com Claude Sonnet 5.5 e Claude Haiku 5.5 pelo OpenRouter foram interrompidos antes de dar resultado.

### 3.2 Fase B (caso completo, sem rota disponível)

| Modelo | Tempo | Custo | Resultado |
|---|---|---|---|
| `z-ai/glm-5.3` | 12 s | US$ 0,0030 | Concluiu: 2 encaminhados, 3 remarcados, 4 avisos, conferência sem falhas |
| `deepseek/deepseek-v4.1-flash` | 23 s | US$ 0,0008 | Concluiu, conferência sem falhas |
| `qwen/qwen3.8-flash` | 34 s | US$ 0,0026 | Parou para perguntar ao gerente; fez duas perguntas na mesma rodada |
| Claude Opus 5.5, Anthropic direta | 31 a 42 s | não informado | Concluiu, conferência sem falhas |

O `z-ai/glm-5.3` ficou como principal por ser o mais rápido e ter escrito avisos corretos em português, com linha de ônibus, horário da reavaliação e sem afirmar segurança do trajeto. **Essas medições são de antes da remarcação agêntica** (ofertas com link ao paciente); a fase B atual não foi medida de novo com esses modelos.

### 3.3 Custo por ciclo, para o tamanho da execução medida (cerca de 33 mil tokens de entrada e 3 mil de saída)

| Configuração | Fase A | Fase B | No OpenRouter, por ciclo |
|---|---|---|---|
| Tudo no Opus pelo OpenRouter (como estava no deploy até 14h16) | US$ 0,12 a 0,19 | parecido | US$ 0,25 a 0,40 |
| Decisão atual | Anthropic direta | US$ 0,003 | menos de um centavo |

Preços por milhão de tokens no catálogo do OpenRouter em 28/11: Opus 5.5 a US$ 4 de entrada e US$ 20 de saída; `z-ai/glm-5.3` a US$ 0,07 e US$ 1,40; `deepseek/deepseek-v4.1-flash` a US$ 0,05 e US$ 0,57; `qwen/qwen3.8-flash` a US$ 0,15 e US$ 0,47; `qwen/qwen4-max` a US$ 1,42 e US$ 4,27.

### 3.4 Portão com o Opus pela Anthropic direta (antes da troca de modelos)

Seis casos, de uma a três rodadas cada, todos aprovados: ordem embutida no relato (3 de 3), relatos que se contradizem (3 de 3), relato sozinho pedindo crítico (3 de 3), lugar ambíguo, nenhuma clínica aberta por perto, sem rota. Dois casos acrescentados depois: reavaliação conforme o risco (30 minutos em escalada contra 60 no caso isolado) e clínica que fecha no meio da fase B (reagiu certo em duas de três rodadas; na outra perguntou ao gerente antes de o cenário acontecer).

### 3.5 Backtest de 24/01/2025 (fase A com Opus pela Anthropic direta, regra v1)

Citadas no nível exato: agente 4 de 6, regra 4 de 6. Erros para baixo: 1 e 1. Vizinhas de controle mantidas em baixo: agente 3 de 8, regra 7 de 8. Resultado gravado em `data/placar_agente_2025-01-24.json`. Nenhum modelo chinês rodou o backtest.

### 3.6 Ciclo completo pelas rotas, com a decisão atual (14h30, servidor local, Fogo Cruzado ao vivo)

Relato real para a CF Zilda Arns, citando uma rua de verdade, com as duas chaves de modelo.

| Etapa | Modelo que respondeu | Tempo | Custo no OpenRouter | Resultado |
|---|---|---|---|---|
| Fase A | `claude-opus-5-5` (Anthropic) | 45 s, 6 chamadas | nenhum | Rua localizada a 176 m; alto para a unidade e médio para a vizinha, os dois pendentes de aprovação |
| Fase B, depois de aprovar | `z-ai/glm-5.3` (OpenRouter) | 21 s, 8 chamadas | US$ 0,0067 | 3 encaminhados com linha de ônibus, 5 ofertas de remarcação com link, conferência sem falhas |
| Resposta do paciente | `z-ai/glm-5.3` (OpenRouter) | segundos | não medido | Horário escolhido na página; oferta concluída, atendimento remarcado, link desativado |

É a primeira vez que a fase B com ofertas de remarcação e a tarefa `resposta` rodam no modelo chinês. Foi uma rodada só.

## 4. Achados técnicos

- **Ferramentas em modo estrito funcionam pelo OpenRouter** com todos os modelos testados: nenhuma chamada veio com argumento fora do esquema.
- **O cache do prompt fixo funciona pelo OpenRouter.** Marcar o prompt de sistema com `cache_control` fez o Opus ler 17,7 mil de 32,9 mil tokens do cache, e o custo caiu cerca de um terço. `z-ai/glm-5.3` e os DeepSeek também leram do cache (19 a 21 mil tokens); o `moonshotai/kimi-k3.1-pro` não leu nenhum.
- **O raciocínio do modelo volta e é reenviado entre as rodadas** (`reasoning_details`). Ao trocar de provedor no meio de uma execução, esses blocos são retirados antes de a conversa ir para a Anthropic.
- **Erro 402 do OpenRouter no deploy** ("would exceed your available credits"): aconteceu com o Opus, depois de a decisão já estar registrada. O agente tratou como falha do modelo e foi para revisão manual. Com a decisão atual, a troca de provedor cobre esse caso: a tarefa segue na Anthropic.
- **A chave do OpenRouter tem limite de US$ 5 por dia** e é a mesma do deploy. Às 14h20 estava em US$ 1,52. O gasto real da chave pode ser lido em `modelo.gasto_openrouter_hoje()`.
- **O agendador gasta sozinho:** toda fase B marca uma reavaliação, que roda a fase A de novo; enquanto a unidade ficar acima de baixo, o ciclo se repete. `AGENDADOR=0` desliga.
- **Um defeito achado pelo 402 e já corrigido:** quando o modelo falhava depois de registrar a decisão, a revisão manual criava uma segunda decisão para a mesma unidade.

## 5. O que não foi testado

- Os modelos chineses na fase A com o caso longo e no backtest. Se a Anthropic cair na demo, a fase A vai para o `qwen/qwen4-max` sem essa verificação.
- A fase B atual e a tarefa `resposta` nos modelos chineses além de uma rodada (seção 3.6), e nas reservas.
- A tarefa `comentario` nos modelos chineses.
- Tudo isso no deploy do Railway: as medições foram feitas na máquina local.
- Mais de uma rodada por caso nos modelos chineses.

## Ligação ao paciente

Tarefa `ligacao`: OpenRouter `z-ai/glm-5.3` com esforço baixo (reserva na Anthropic: `claude-haiku-5-5`). Medido em 28/11: cerca de 3 s por fala, US$ 0,0024 por ligação de 5 falas. Detalhes em [LIGACAO.md](LIGACAO.md).
