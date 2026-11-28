# Copiloto do Programa Acesso: regras e plano

Builders Day Rio (1565 × Taicor), 28/11/2026. Documento interno do time.
Fontes: [repo do evento](https://github.com/jucmaluco/builders-day-rio) (README raiz + `mobilidade/README.md`) e o PDF `programa-acesso-v3.pdf`.

---

## 0. Decisões

Atualizado às 11h de 28/11.

### 0.1 Fechadas

| Decisão | Valor |
|---|---|
| Trilha | **Aberta.** A trilha Prefeitura é só o Monitor de Mobilidade e exige CSVs de previsão de ônibus que o Copiloto não gera |
| Repositório | https://github.com/alencarclara/builders-day, branch `main`. Primeiro commit às 10h46 de hoje (regra das 10h cumprida). **Ainda privado: tornar público antes das 17h30** |
| Deploy | **Railway** |
| Desenvolvimento | **Em Docker.** Um `Dockerfile` único serve para desenvolver e para o Railway, que constrói a mesma imagem (seção 2.1) |
| Avisos | **Envio real por e-mail e SMS**, além da caixa de saída na tela. E-mail pelo Resend com o domínio **lepv.rio**; SMS pelo Twilio (seção 2.7) |
| Divisão | Plataforma (backend): **Clara**. Agente: **Milena**. Front e Railway: **Marcell** (seção 3) |

Consequências da Trilha Aberta (seção 1.2): precisamos de **um usuário com nome**, de como ele resolve hoje e de quanto isso custa. Na demo, **um jurado assume o papel do gerente e dá uma tarefa ao agente**.

### 0.2 Decisões de desenho (fechadas às 11h50)

Onde não houve resposta explícita na entrevista, vale a recomendação. Quem discordar de alguma muda aqui.

| Tema | Decisão |
|---|---|
| **Apresentação** | **Dados ao vivo.** A demo do pitch e a tela inicial do deploy usam o modo "Hoje, ao vivo", com a API do Fogo Cruzado consultada na hora |
| Dia 24/01/2025 | Vira a página **"Validação"**: o placar contra o gabarito da CNN, rotulado como dado histórico com relógio simulado. Não é o roteiro da demo; é a prova e a reserva |
| Risco do ao vivo | Na hora do pitch pode não haver tiroteio recente perto de nenhuma clínica. O relato digitado dispara o agente mesmo assim (relato sem confirmação é um caso de decisão). Se a API do Fogo Cruzado cair, a tela usa o cache e avisa |
| Fases do agente | **Duas.** Fase A, "avaliar": investiga e propõe o nível de cada clínica. Fase B, "cuidar de quem dependia da clínica": remarca, escolhe clínica e rota por paciente, redige e envia avisos, agenda a reavaliação, confere. No nível médio a fase B começa sozinha; em alto ou crítico, só depois da aprovação |
| Unidade de execução | Uma execução por gatilho, até 8 clínicas, com uma decisão gravada por clínica |
| Regra-guarda | **É proposta nossa, não da SMS** (oficiais são só os 4 níveis). Funciona como segunda opinião: o agente forma o nível dele primeiro, depois consulta a regra, e justifica qualquer divergência |
| Onde o agente julga | Interpretar e localizar o relato; pesar fontes que se contradizem; propor nível diferente da regra; priorizar pacientes e escolher a clínica de cada um; decidir quando reavaliar |
| Liberdade do agente | Escolhe raio e janela da investigação; monta ações graduais dentro do nível (por exemplo, suspender visitas só numa microárea, adiar 1h em vez de 3h); escolhe o horário da reavaliação; comenta os erros do placar e sugere ajuste na regra, sem aplicar |
| O que fica determinístico | Quem pode fechar e reabrir; `conferir_resultado` antes de encerrar; registro de cada passo; travas de envio |
| Reabertura | Baixar de alto ou crítico exige aprovação do gerente. De médio para baixo o agente faz sozinho |
| Gerente muda o nível | A fase B roda com o nível do gerente. O registro guarda o que o agente propôs, o que o humano decidiu e o motivo |
| Relato | O formulário já traz a clínica de quem escreve. A ferramenta `localizar` (Google Maps) transforma o texto em ponto no mapa. Lugar ambíguo vira `pedir_humano` |
| `pedir_humano` | A conversa do agente fica guardada no banco e a mesma execução continua quando o gerente responde |
| Agentes | Um só, com instruções diferentes nas fases A e B. Sem agente revisor |
| Relógio | Uma única fonte de "agora" no backend: hora real no modo ao vivo, hora simulada na Validação |
| Placar | Botão "rodar backtest" executa de verdade e grava o resultado com a hora; a tela mostra "executado às HH:MM" |
| Custo | Teto de 40 execuções por hora no total e 10 por endereço IP |
| Acesso | Sem login. Seletor de gerente, e o nome vai para o registro |
| Pacientes e agenda | Fictícios, gerados por script hoje, sem nomes de pessoas |
| Persistência | SQLite em volume do Railway, instância única; dados fixos dentro do repo |
| Serviços | Um só no Railway: o backend serve o front. Pastas `backend/` e `frontend/` |
| Git | Branch primeiro, merge na `main` depois (passo a passo no `AGENTS.md`). Commits pequenos, cada pessoa na sua pasta |
| Chaves | `.env` local, fora do git e da imagem; as mesmas variáveis no Railway. A chave do **OpenRouter** já está no Railway para testar; Fogo Cruzado está no `.env` |

### 0.3 Pendências do time (só vocês resolvem)

- [ ] **Gerente real com nome** e como decide hoje, até 13h. Sustenta os 30 pontos de Impacto
- [x] Front com o Marcell; backend dividido entre Clara (plataforma) e Milena (agente) (seção 3)
- [ ] **Quem faz os dados** (CNES, gabarito, pacientes fictícios)
- [ ] **Railway (Marcell):** projeto criado, ligado ao repo, com as variáveis e o volume
- [x] **Permissão de escrita** no repo para quem faz o backend (push funcionou às 11h55)
- [ ] Contas e chaves: **Google Cloud** (rotas), **Resend** (DNS do lepv.rio), **Twilio** (com ou sem crédito)
- [ ] **Repo público** antes das 17h30
- [x] Conferir se "adiou a abertura = alto" e "suspendeu visitas = médio" batem com o uso da SMS: batem. A matéria da CNN usa as palavras das definições de alto e médio do protocolo (PDF, p. 2); ver `data/gabarito_2025-01-24.csv`

---

## 1. Regras que temos que seguir

### 1.1 Regras gerais: qualquer uma delas desclassifica

| # | Regra | Como garantimos |
|---|---|---|
| 1 | Repositório criado e **primeiro commit depois das 10h de 28/11** | Criar o repo hoje. Nada de copiar código de projeto antigo; este `PLANO.md` e o PDF foram feitos hoje |
| 2 | Projeto inédito | Código novo. A ideia pode ter sido pensada antes, o código não |
| 3 | Time de até 4 pessoas, uma entrega por time | Confirmar os nomes no README |
| 4 | **Entrega até 17h30** (formulário com repo público + link do deploy) | Congelar o código às 17h00 (seção 5) |
| 5 | **Repositório público** no GitHub | Tornar público antes de enviar o formulário. Checar numa aba anônima |
| 6 | **Deploy obrigatório**, que um terceiro consegue testar sem ajuda. `localhost` desclassifica | Subir na nuvem já no primeiro marco (seção 5), não no fim |
| 7 | **Resultado fixo apresentado como se fosse ao vivo desclassifica** | O replay mostra na tela "REPLAY · 24/01/2025 · relógio simulado". O modo ao vivo chama o agente de verdade. Nunca há resposta do agente pré-gravada |
| 8 | IA liberada para escrever código | Declarar no README como a IA ajudou |
| 9 | Proibido scraping ou uso indevido de dado de terceiros | Fogo Cruzado só pela API oficial, com a nossa conta. CNES e GTFS são dados abertos. Nada de raspar a matéria da CNN: o gabarito é digitado à mão com a fonte citada |

### 1.2 Regras extras da Trilha Aberta

- A ideia pode ser anterior ao evento. **Código, prompts e dados tratados não podem.** O cache do Fogo Cruzado e o CSV de unidades são gerados hoje, por script que fica no repo.
- **O agente tem que estar no centro:** ele recebe uma tarefa real, usa ferramentas e dados, decide os próprios passos e entrega um resultado.
- **Usuário real, com nome**, mais como ele resolve hoje e quanto isso custa em tempo ou dinheiro. Essa é a base da nota de Impacto, que pesa 30 de 100. Precisamos de **um gerente de Clínica da Família (ou um ex-gerente, ou ACS) com nome** e de uma frase dele sobre como decide hoje. Sem isso o Impacto cai.
- Dados públicos, sintéticos ou próprios. Agenda de visitas e pacientes são **sintéticos**, e a tela tem que dizer isso.
- O README lista **o que veio pronto** (bibliotecas, dados, APIs, templates).
- **Na demo, o jurado assume o papel do usuário e dá uma tarefa ao agente.** Por isso precisa existir na tela um campo de **relato livre** ("ouvimos tiros na rua de trás da CF X") que dispara o agente ao vivo.

**O que conta como agêntico:** o agente lê documentos, consulta uma base, decide o próximo passo e tem o resultado conferido; agentes que revisam uns aos outros; pedido de confirmação humana em decisão arriscada, com registro; uso de ferramentas reais (API, banco de dados).
**O que NÃO conta:** chat sobre um prompt; uma única chamada que resume; uma sequência fixa de prompts; IA que só gera o texto da tela.
Consequência para nós: **a ordem das ferramentas não pode ser fixa no código.** O agente escolhe o que chamar. O código só impõe os freios (regra-guarda e aprovação humana).

### 1.3 README obrigatório (checklist)

- [ ] Nome do time e integrantes
- [ ] Trilha (Aberta)
- [ ] Problema: **quem** (gerente com nome), **como resolve hoje**, **quanto custa**
- [ ] Resumo da solução
- [ ] Arquitetura: os agentes, **onde o humano decide**, como a IA ajudou a construir
- [ ] O que veio pronto
- [ ] Deploy: link, mais um **exemplo passo a passo** (o que fazer, qual entrada usar, onde ver o resultado). Se tiver login, as credenciais vão por canal privado
- [ ] Vídeo de até 60 s (opcional)
- [ ] Limites declarados: gabarito de 1 dia e 6 unidades; dados de pacientes sintéticos; envio de avisos simulado

### 1.4 Rubrica (nota de 1 a 5 em cada critério)

**Nota final = Impacto×6 + Agêntico×4 + Produto×3 + Engenharia×3 + Ideia×2 + Apresentação×2** (máximo 100; empate é decidido pelo Impacto).

| Critério | Peso | O que dá nota 5 | O que fazemos para chegar lá |
|---|---|---|---|
| Impacto real | 30 | Pronto para usar, impacto imediato | Gerente com nome; vocabulário igual ao da SMS (4 níveis); o paciente não perde o atendimento |
| Fluxo agêntico | 20 | Ponta a ponta, decisões rastreáveis, sabe chamar o humano | Loop de ferramentas, regra-guarda, aprovação em alto/crítico, log de cada passo, reavaliação agendada |
| Produto | 15 | O usuário começa, conclui de primeira e sabe usar o resultado | Uma tela, três botões, avisos prontos para copiar |
| Engenharia | 15 | Pronto para produção, escalável, auditável, generalizável | Log auditável, cache se a API cair, testes da regra, roda para N unidades |
| Ideia | 10 | Genuinamente nova | Nenhuma ferramenta parecida encontrada |
| Apresentação | 10 | Demo ao vivo impressiona, honesta sobre o que está pronto hoje e o que vem depois | Replay com placar contra o gabarito e erros mostrados |

### 1.5 Agenda

10h início · **17h30 entrega** · 18h30 apresentação dos 5 finalistas (**6 minutos cravados** + perguntas) · 19h30 premiação.

### 1.6 Regras do próprio produto (do PDF, não negociáveis)

- **Nunca mapa de risco nem fala sobre bairro.** O produto fala de unidade e de equipe. Não exibir mapa público de tiroteios.
- Adiar a abertura ou fechar a unidade **sempre passa pelo gerente.** O agente só executa sozinho no nível médio (remarcar visitas, avisar a equipe).
- Nenhum dado pessoal real (LGPD). Pacientes e contatos são sintéticos.
- Não citar a ADPF 635 como base.

---

## 2. Arquitetura (backend + fluxo agêntico: a minha parte)

```
 Gatilhos                 Plataforma (FastAPI + SQLite)
 relato da equipe ────┐
 tiroteio novo ───────┼──► rotas e serviço ──► AGENTE, fase A "avaliar"
 reavaliação marcada ─┤                          buscar_tiroteios, buscar_unidades, ler_relatos,
 pedido do gerente ───┘                          localizar, checar_regra, registrar_decisao, pedir_humano
                                                              │
                                 ┌────────────────────────────┴───────────────────────────┐
                                 ▼                                                        ▼
                      vale na hora (baixo, médio)                 pendente: o gerente aprova, muda ou descarta
                                 └────────────────────────────┬───────────────────────────┘
                                                              ▼
                                  AGENTE, fase B "cuidar de quem dependia da unidade"
                                    agenda_do_dia, unidades_abertas, melhor_clinica_e_rota,
                                    horarios_livres, oferecer_remarcacao, agendar_reavaliacao, redigir_aviso,
                                    conferir_resultado, pedir_humano
                                                              │
                                                              ▼
                        caixa de saída (e-mail e SMS pela plataforma) · reavaliação na hora marcada

 Banco: unidades, tiroteios, relatos, agenda, execuções, passos, decisões e seus eventos, pendências, avisos
```

### 2.1 Stack

- **Python 3.12 + FastAPI + SQLite** (um arquivo só; dá para fazer deploy sem montar infraestrutura).
- **Modelos por tarefa** (`backend/app/agente/modelo.py`, decidido às 14h30). **Quem pensa o nível de risco, a fase A, roda na API da Anthropic** (`claude-opus-5-5`, chave `ANTHROPIC_API_KEY`). **As partes mais simples, a fase B e o comentário do placar, rodam em modelos de empresas chinesas pelo OpenRouter** (chave `OPENROUTER_API_KEY`): `z-ai/glm-5.3`, com `deepseek/deepseek-v4.1-flash` e `qwen/qwen3.8-flash` de reserva. Se o provedor de uma tarefa falhar ou não tiver chave, o outro assume: a fase A cai para `qwen/qwen4-max` no OpenRouter, e a fase B para `claude-sonnet-5-5` na Anthropic. Cada decisão grava o modelo que respondeu de fato. Tudo pode ser trocado por variável de ambiente (`AGENTE_PROVEDOR_<TAREFA>`, `AGENTE_MODELO_<TAREFA>`, `AGENTE_RESERVA_<TAREFA>`). **O deploy precisa das duas chaves.**
- **Google Maps para o roteamento.** As rotas e os tempos de viagem do paciente até a clínica aberta vêm da API do Google Maps (seção 2.6.1), com a chave `GOOGLE_MAPS_API_KEY`. O OpenRouter não participa disso.
- **Loop manual de tool use** (`while stop_reason == "tool_use"`) em vez do Tool Runner. Motivo: precisamos interceptar cada chamada para (a) gravar o passo no log, (b) barrar a execução de ação grave sem aprovação e (c) servir o cache quando a API cair. O Tool Runner tem ganchos para isso, mas o loop manual é mais transparente para mostrar à banca.
- O loop conversa num formato interno próprio e `modelo.py` traduz para cada provedor (Messages API da Anthropic; API de chat com `tools` do OpenRouter). O prompt fixo vai marcado para cache nos dois. Erro do modelo depois de esgotadas as reservas e resposta sem decisão levam a unidade para revisão manual.
- Deploy: **Railway**, uma instância só (o agendador de reavaliação exige processo único). O disco do contêiner é apagado a cada deploy, então o SQLite fica num **volume persistente**; os dados fixos (unidades, tiroteios de 24/01/2025, gabarito) ficam no repo e são carregados na subida. A chave `OPENROUTER_API_KEY` e o acesso ao Fogo Cruzado ficam nas variáveis do Railway, **nunca no repo**.

**Desenvolvimento em Docker**

- `Dockerfile` na raiz (Python 3.12 slim, dependências, `uvicorn`). É o mesmo que o Railway usa, então o que roda na máquina é o que vai para o deploy.
- `docker-compose.yml` só para desenvolvimento: monta o código como volume com recarga automática, monta `./data` no caminho do SQLite (o mesmo caminho do volume do Railway) e lê as chaves de um `.env`.
- `.env` fica **fora do git** (`.gitignore`) e fora da imagem (`.dockerignore`); o repo traz um `.env.example` só com os nomes das variáveis.
- A aplicação escuta na porta da variável `PORT`, que o Railway define.
- Comandos do dia: `docker compose up --build` para subir, `docker compose run --rm api pytest` para os testes, `docker compose run --rm api python scripts/preparar_dados.py` para os dados. O README usa esses mesmos comandos, o que cobre a exigência de ser reprodutível.

### 2.2 Ferramentas do agente

Conferido com o código às 13h35 (`backend/app/ferramentas/`). São 14 ferramentas, em duas fases.

**Fase A, "avaliar"**

| Ferramenta | Entrada | O que devolve | Fonte |
|---|---|---|---|
| `buscar_tiroteios` | unidade, raio (100 a 5000 m), janela (1 a 48 h) | tiroteios com id, distância, horário, ação policial, vítimas; registros sujos descartados e contados | Fogo Cruzado, API v2, com cache |
| `buscar_unidades` | unidade, raio | vizinhas com distância, serviços, nível vigente e `no_escopo` | CNES (`data/unidades.csv`) |
| `ler_relatos` | unidade, janela | relatos da equipe, marcados como testemunho de terceiros | banco |
| `localizar` | unidade, lugar citado no relato | ponto no mapa e distância até a unidade; sem resultado ou ambíguo, o agente pergunta ao gerente | plataforma (`localizar`; hoje devolve vazio) |
| `checar_regra` | unidade, nível proposto | nível da regra, `regra_id`, se concorda, evidências | regra-guarda (código do time) |
| `registrar_decisao` | unidade, nível, ações, justificativa, ids de tiroteios e relatos, divergência, minutos até reavaliar | id e status: `vigente` ou `pendente_aprovacao`. **Quem decide o status é o código** | banco |
| `pedir_humano` | unidade, motivo, pergunta | pausa a execução até o gerente responder; a mesma execução continua depois | banco |

**Fase B, "cuidar de quem dependia da unidade"** (só roda com a decisão valendo)

| Ferramenta | Entrada | O que devolve | Fonte |
|---|---|---|---|
| `agenda_do_dia` | — | visitas e atendimentos (fictícios), com prioridade e quem é afetado pelo nível atual | `data/agenda.csv` |
| `unidades_abertas` | serviço | unidades que podem receber o paciente agora | decisões do sistema + regra |
| `melhor_clinica_e_rota` | atendimento | até 3 opções entre as 5 abertas mais próximas, por tempo de viagem; sem rota, por distância em linha reta | plataforma (`rota`; hoje devolve vazio) |
| `horarios_livres` | atendimento, quantos | próximos horários livres da unidade | agenda fictícia (origem: sintetico) |
| `oferecer_remarcacao` | atendimento, horários, texto do SMS | oferta com link de uso único e aviso na caixa de saída | banco |
| `confirmar_remarcacao` (fase de resposta) | — | horário escolhido pelo paciente gravado na agenda | banco |
| `agendar_reavaliacao` | minutos (15 a 720) | horário da próxima avaliação | banco; a plataforma dispara na hora |
| `redigir_aviso` | público (equipe, coordenação, paciente), atendimento, unidade de destino, texto | aviso na caixa de saída. O envio real é da plataforma | banco |
| `conferir_resultado` | — | lista do que falta. **Obrigatória antes de encerrar** | código |
| `pedir_humano` | igual à fase A | | |

Ferramentas previstas em versões anteriores do plano que não existem: `enviar_aviso` (o envio é da plataforma, com as travas de custo e destinatário), `rota_onibus` e `onibus_ao_vivo` (viraram `melhor_clinica_e_rota`).

**Freios aplicados no código, não no prompt**

Ficam `pendente_aprovacao`, e nada vale até o gerente aprovar:
1. nível alto ou crítico;
2. reabertura de unidade que estava em alto ou crítico;
3. nível abaixo do indicado pela regra-guarda (regra D3+);
4. nível médio numa unidade apoiado só no relato de outra, sem tiroteio registrado.

O código recusa, devolvendo erro ao agente:
5. registrar decisão sem ter consultado a regra para aquela unidade;
6. divergir da regra sem justificativa;
7. citar como evidência um tiroteio ou relato que não apareceu em nenhuma consulta da execução;
8. registrar decisão para unidade fora da atenção primária (UPA, hospital, policlínica);
9. passar de 8 unidades decididas numa execução;
10. na fase B: agir antes de a decisão valer; encaminhar paciente a unidade fechada, sem o serviço ou com tiroteio recente perto; aviso que afirma que o caminho é seguro ou que leva telefone ou documento; aviso à equipe ou à coordenação sem o horário da reavaliação.

O loop garante:
11. a fase A não encerra sem decisão registrada ou pergunta aberta, e a fase B não encerra sem `conferir_resultado` passar sem falhas; depois de três cobranças, a execução vai para revisão manual;
12. teto de rodadas (15 na fase A, 25 na fase B), falha ou recusa do modelo: a unidade vai para revisão manual com o nível da regra;
13. todo passo é gravado antes de a resposta voltar ao modelo, com a origem do dado.

### 2.3 Regra-guarda (v1, proposta do time para a SMS calibrar)

| Id | Nível | Dispara quando |
|---|---|---|
| G1a | Crítico | tiroteio com ação policial a < 300 m nas últimas 2 h |
| G1b | Crítico | tiroteio com vítima a < 500 m nas últimas 3 h |
| G2 | Alto | tiroteio a < 900 m nas 3 h antes da abertura; depois da abertura, nas últimas 3 h |
| G3a | Médio | tiroteio a < 1 km nas últimas 6 h |
| G3b | Médio | relato da própria equipe nas últimas 6 h, sem confirmação |
| G4 | Baixo | nenhuma das anteriores |

- Função pura em `backend/app/regra/guarda.py`, limites em `regra.yaml`.
- **A v0 tinha o raio do alto em 500 m.** O backtest de 24/01/2025 mostrou tiroteios entre 570 e 840 m de unidades que adiaram a abertura, e o raio passou a 900 m. Com isso, as citadas no nível exato foram de 2 para 4 em 6, e os erros para baixo, de 4 para 1. É um ajuste feito sobre o próprio dia medido: um dia, seis unidades.
- O agente forma o nível dele antes e usa a regra como segunda opinião.

### 2.4 Registro auditável (o que vale ponto em Engenharia e no Fluxo agêntico)

- `passos_agente`: execucao_id, ordem, ferramenta, entrada, saída resumida, latência, se veio do cache.
- `decisoes`: unidade, nível do agente, nível da regra, divergência + justificativa, status, quem aprovou/mudou e quando, fontes.
- Endpoint `GET /execucoes/{id}` para a tela mostrar o "Por quê" e o rastro completo.

### 2.5 Contrato da API (para o front trabalhar em paralelo desde já)

```
POST /relatos                  {unidade_id, texto}        → {execucao_id}   # dispara o agente
POST /avaliacao/rodar          {unidade_ids?, hora_ref?}  → {execucao_id}
GET  /painel?hora_ref=         → unidades com nível vigente, status, pendências
GET  /decisoes/{id}            → decisão + por quê + avisos + passos
POST /decisoes/{id}/aprovar    {gerente}
POST /decisoes/{id}/mudar      {nivel, motivo}
POST /decisoes/{id}/descartar  {motivo}
GET  /pendencias               → perguntas do agente ao gerente (pedir_humano)
POST /pendencias/{id}/responder {gerente, resposta}       # retoma o agente
GET  /avisos                   → caixa de saída simulada
GET  /decisoes.csv             → exportação para auditoria
GET  /execucoes/{id}/stream    → SSE com os passos do agente ao vivo (o "agente pensando" da demo)
POST /replay/backtest                                     → roda o agente de verdade em 24/01/2025 (minutos, em fundo)
GET  /replay/placar            → acertos vs gabarito + lista de erros   # regra (calculada na hora) + último backtest do agente; rótulo REPLAY
GET  /saude                    → status das APIs externas (ao vivo / cache)
GET  /unidades?todas=          → Clínicas da Família carregadas (sem coordenadas)
GET  /execucoes/{id}           → status, passos, decisões e avisos de uma execução
POST /avaliacao/rodar          {unidade_id, gerente?, observacao?} → {execucao_id}   # pedido do gerente
GET  /unidades/{id}/agenda     → agenda do dia (fictícia) com a oferta de remarcação de cada paciente e a ligacao_agendada
POST /atendimentos/{id}/ligacao-agendada {hora: "HH:MM"} → {id, codigo, hora, status, pagina}   # simulação do Twilio
GET  /l/{codigo}              → página do celular que toca na hora (HTML)
GET  /l/{codigo}/estado       → {status, hora, agora, unidade, paciente, servico, ligacao_id}
POST /l/{codigo}/atender      → {ligacao_id, fala, audio_url?}   # só tocando; conta no limite
POST /l/{codigo}/cancelar     → {codigo, status: "cancelada"}
```

Para começar, combinar com o front um **mock JSON** com exatamente esses formatos.

**Mudança às 13h30 (plataforma):** não existe `POST /replay/iniciar`. Trocar o relógio do serviço inteiro faria um jurado testando o modo ao vivo ver hora de 2025. A regra e o backtest do agente rodam cada um com o próprio relógio simulado às 07:00 de 24/01/2025; o relógio do serviço fica sempre ao vivo.

### 2.6 Validação: placar de 24/01/2025 (a demo é ao vivo; isto é a prova)

1. Script `scripts/preparar_dados.py` (roda hoje, fica no repo): CFs do CNES na região → `unidades.csv`; tiroteios de 24/01/2025 do Fogo Cruzado → `tiroteios_2025-01-24.json`; gabarito digitado → `gabarito.csv` (com a fonte).
2. O replay avança um relógio simulado e roda **a regra e o agente** no horário de abertura de cada unidade.
3. Placar com duas colunas: **regra × gabarito** e **agente × gabarito**, mais as vizinhas "controle", que deveriam ficar em baixo. Mostrar os erros.
4. A tela diz o tempo todo que é replay, com relógio simulado e dado histórico (regra 7 de DQ).

### 2.6.1 Rota e clínica para o paciente (Google Maps)

- **O Google não sabe quais clínicas fechamos.** A lista de clínicas abertas vem das nossas decisões (`unidades_abertas`), filtrada pelo serviço. O Google só calcula o tempo de viagem e a rota até cada candidata.
- **O Google também não sabe dos tiroteios.** Antes de sugerir, o backend descarta clínicas em nível alto ou crítico e as que têm tiroteio recente perto do destino.
- A rota é calculada para o horário real de agora, mesmo no cenário de 24/01/2025, e a tela diz isso. O Google não devolve a rede de ônibus de uma data passada.
- Reserva: sem chave ou com erro do Google, a sugestão cai para a clínica aberta mais próxima em linha reta, sem rota, e a tela indica.
- Variável: `GOOGLE_MAPS_API_KEY`, restrita às APIs de rotas. Com limite de chamadas por execução.
- Substitui o GTFS da SMTR e a API de GPS dos ônibus do PDF. "O ônibus como sensor" continua como próximo passo.
- **Regra de encaminhamento (proposta do time, para a SMS calibrar; números em `regra.yaml`, seção `encaminhamento`).** Uma função (`backend/app/regra/encaminhamento.py`) usada na fase B, na ligação e em `GET /encaminhar`. Uma opção de rota cai quando o embarque, uma parada da viagem, o desembarque, a saída do paciente ou a unidade de destino fica a até 500 m de tiroteio das últimas 3 horas; tenta-se a próxima linha e depois a próxima unidade. Pela agenda: pré-natal é gestante (até 30 min de viagem e 500 m a pé), prioridade alta até 40 min e 500 m, os demais até 60 min. Gestante e prioridade alta não vão a outra unidade sem rota de ônibus. Sem opção que sirva, o agente oferece remarcação na própria unidade e, sem horário, pergunta ao gerente; `redigir_aviso` e `encaminhar_para_unidade` recusam o destino. O motivo aparece só para o gerente (passos do agente e API). Sem coordenada do paciente (e em `/encaminhar`, onde a origem é a unidade), a saída do paciente não entra na checagem: a rota parte da unidade, e o ponto da unidade fechada descartaria toda opção.

### 2.7 Avisos por e-mail e SMS

- O agente grava cada aviso com `redigir_aviso`, e ele entra na **caixa de saída**. O envio real por e-mail ou SMS é da plataforma, que confere se a decisão está valendo antes de mandar e registra o status de entrega.
- **E-mail: Resend**, remetente em `@lepv.rio` (por exemplo `avisos@lepv.rio`). Exige adicionar o domínio no Resend e criar os registros de DNS que ele indicar; quem tem acesso ao DNS do lepv.rio faz isso.
- **SMS: Twilio.** Sem crédito, só envia para números verificados à mão no painel e a mensagem leva um prefixo de conta de teste. Com crédito, envia para qualquer número.
- **Destinatário só por opção de quem testa:** campo "receber os avisos deste teste", com o próprio e-mail ou celular. Os pacientes são sintéticos e ficam só na caixa de saída.
- **Travas no código:** nada sai em nível alto ou crítico antes da aprovação do gerente; limite de envios por destinatário e por hora (o deploy é aberto).
- **Reserva:** sem chaves ou com o provedor fora do ar, o aviso fica na caixa de saída marcado como "não enviado" e a execução segue.
- Variáveis no Railway e no `.env`: `RESEND_API_KEY`, `EMAIL_FROM`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM`.
- O README precisa dizer o que o jurado recebe ao testar sozinho: e-mail sim (domínio verificado); SMS só se a conta do Twilio tiver crédito.

---

## 3. Quem faz o quê

| Frente | Dono | Pastas |
|---|---|---|
| **Plataforma (backend)** | Clara | `backend/app/api/`, `clients/`, `db/`, `clock.py`, `Dockerfile`, `docker-compose.yml`. Plano detalhado em [PLATAFORMA.md](PLATAFORMA.md) |
| **Agente (fluxo agêntico)** | Milena | `backend/app/agente/`, `ferramentas/`, `regra/` e os testes dessas pastas |
| Front | Marcell | `frontend/` |
| Railway (projeto, variáveis, volume) | Marcell | painel do Railway |
| Dados (CNES, gabarito, dados fictícios) | a definir | `scripts/`, `data/` |
| Usuário real, pitch, README, vídeo, contas (Google, Resend, Twilio) | a definir | `README.md` |

### 3.1 Plataforma: o que entrega

- Docker, deploy no Railway com volume, `/saude`.
- Banco: esquema e funções de acesso (unidades, tiroteios, relatos, agenda, execuções, passos, decisões, pendências, avisos).
- Clientes dos serviços externos, cada um com tempo limite, nova tentativa, cache e reserva: Fogo Cruzado, Google Maps, Resend, Twilio.
- Relógio único (real no ao vivo, simulado na Validação).
- Todas as rotas da seção 2.5: relatos, painel, decisões (aprovar, mudar, descartar), pendências, avisos, exportação CSV, transmissão dos passos ao vivo.
- Limites de custo por hora e por IP; envio real de e-mail e SMS depois da aprovação.

### 3.2 Agente: o que entrega

- Regra-guarda como função pura, `regra.yaml` e testes contra o gabarito.
- Loop do agente sobre a API do Claude, prompts das fases A e B.
- Definição de cada ferramenta (nome, descrição, esquema) e os **freios** dentro delas.
- `conferir_resultado`, `pedir_humano` e a retomada da execução.
- Backtest de 24/01/2025 e o cálculo do placar.

### 3.3 A costura entre as duas frentes

Combinar nos primeiros 20 minutos e escrever num único arquivo, `backend/app/contratos.py`, que as duas pessoas editam juntas e depois só mudam avisando:

1. **Esquema do banco:** tabelas e campos.
2. **O que a plataforma oferece ao agente:** funções que as ferramentas chamam, por exemplo `clients.fogo_cruzado.buscar(lat, lon, raio_m, desde, ate)`, `db.salvar_passo(...)`, `db.salvar_decisao(...)`, `clock.agora()`.
3. **O que o agente oferece à plataforma:** duas entradas, `agente.executar(gatilho) -> execucao_id` e `agente.retomar(pendencia_id, resposta)`, mais `regra.avaliar(...)` e `backtest.rodar()`.

Com isso, cada frente trabalha sem esperar a outra: o agente roda contra dados de teste em memória até os clientes reais ficarem prontos, e a plataforma devolve respostas de mentira nas rotas até o agente existir. A primeira junção das duas é o protótipo das 13h.

---

## 4. Plano por blocos (o horário de corte manda)

**Protótipo das 13h:** Docker + FastAPI no Railway · modo ao vivo com o Fogo Cruzado · clínicas carregadas · regra-guarda com teste · fase A do agente (investiga, propõe o nível, consulta a regra, justifica, registra os passos) · `POST /relatos` disparando o agente de verdade · aprovar, mudar, descartar · página simples de teste.
**Até 15h30 (P0 completo):** fase B · `conferir_resultado` e `pedir_humano` · caixa de saída · dado ruidoso · cache do Fogo Cruzado · limites de custo · README.
**Até 16h30 (P1):** e-mail e SMS reais · Google Maps (clínica e rota, `localizar`) · página Validação com o placar de 24/01/2025 · reavaliação agendada e reabertura com aprovação · exportação CSV.
**P2 (só se sobrar):** ações graduais mais ricas · sugestão de ajuste da regra · rota segura da equipe · gatilho automático a cada tiroteio novo.

| Até | Backend / agente (eu) | Resto do time |
|---|---|---|
| **12h15** | Estrutura, `Dockerfile`, compose, "hello" e `/saude` no Railway; contrato da API com dados de mentira | Railway ligado ao repo; CNES das clínicas; contatar o gerente |
| **13h00** | **Protótipo:** regra + testes, ferramentas de tiroteios e unidades ao vivo, fase A, relato, aprovação | `unidades.csv`, `gabarito.csv`; **nome do gerente**; front sobre o contrato |
| **14h30** | Fase B, `conferir_resultado`, `pedir_humano`, caixa de saída, registro e rastro completos | Tela do gerente ligada à API real; contas Google, Resend, Twilio |
| **15h30** | Dado ruidoso, cache, limites; e-mail e SMS; Google Maps | README v1; card de aviso ao paciente |
| **16h30** | Validação (placar), reavaliação e reabertura, exportação CSV | Ensaio do pitch, 1ª vez, **com dados ao vivo** |
| **17h00** | **Congelar o código.** Teste no deploy numa aba anônima, seguindo o passo a passo do README. **Repo público** | Ensaio 2; vídeo de 60 s |
| **17h30** | **Formulário enviado** (repo público + link do deploy) | |

---

## 5. Checklist antes de enviar (17h00–17h30)

- [ ] Repo **público**; o primeiro commit é de hoje, depois das 10h
- [ ] Nenhuma chave no histórico do git (`git log -p | grep -i key`)
- [ ] O deploy abre numa aba anônima e o exemplo do README funciona sem ninguém do time ajudar
- [ ] O relato livre dispara o agente **ao vivo** (não pode vir do cache de respostas)
- [ ] O replay aparece rotulado como replay, com relógio simulado
- [ ] README com todos os itens da seção 1.3, incluindo o gerente com nome e o que veio pronto
- [ ] Se a API do Fogo Cruzado cair, a tela mostra "dados em cache" e não quebra

---

## 6. Pré-nota de jurado (sobre o plano, não sobre o produto)

| Critério | Nota hoje | Por quê | O que sobe a nota |
|---|---|---|---|
| Impacto (×6) | 3 | O problema é real e usa o protocolo da SMS, mas o usuário não tem nome e a decisão é de risco (o júri vai ver como piloto) | Gerente com nome e citação; mostrar que o agente nunca fecha sozinho |
| Agêntico (×4) | 4 | Ferramentas reais, guarda, humano em decisão grave, reavaliação | Mostrar ao vivo o agente escolhendo a próxima ferramenta e se corrigindo após a guarda |
| Produto (×3) | 4 | Uma tela com o vocabulário do usuário | O jurado conclui a tarefa do relato sem explicação |
| Engenharia (×3) | 3 | Depende de cache, testes e log ficarem prontos | Testes da regra + log auditável + fallback demonstrado |
| Ideia (×2) | 4 | Ângulo original | — |
| Apresentação (×2) | 4 | Replay com placar e erros é forte | Cronometrar 6 min; abrir com o gerente, não com a tecnologia |

**Estimativa: 3×6 + 4×4 + 4×3 + 3×3 + 4×2 + 4×2 = 71/100.** O maior ganho está em **Impacto** (cada ponto vale 6): conseguir o gerente real com nome vale mais que qualquer feature P2.

---

## 7. Como chegar à nota 5 nos dois critérios do backend

Estes dois critérios somam 35 pontos e dependem quase só do backend e do agente.

### 7.1 Fluxo agêntico (peso 20)

Descritor da nota 5: *"Agentes executam a tarefa de ponta a ponta; cada decisão é rastreável; sabem quando chamar o humano."*

| Trecho do descritor | O que o júri precisa ver | O que construir | Prioridade |
|---|---|---|---|
| Ponta a ponta | Do relato até a reabertura sem ninguém empurrar o agente | Gatilho → investigação → decisão → ação → **reavaliação agendada que roda sozinha e reabre a unidade** | P0 (a reavaliação é P1) |
| Decide os próprios passos (abaixo disso é nota 2) | A ordem das ferramentas muda conforme o caso | Nenhuma sequência fixa no código. Na demo, dois relatos diferentes geram trilhas de ferramentas diferentes | P0 |
| Confere o próprio resultado (exigência da nota 4) | O agente pega um erro seu e corrige | Ferramenta `conferir_resultado`, obrigatória antes de encerrar: toda visita afetada tem aviso? a unidade indicada ao paciente está aberta e oferece o serviço? os horários dos avisos batem com a decisão? Se falhar, o agente corrige e confere de novo | P0 |
| Cada decisão é rastreável | Clicar numa decisão e ver de onde ela veio | Cada decisão guarda os **ids** dos tiroteios e relatos usados, o `regra_id`, a versão da regra, o modelo e a lista de passos. A tela mostra esse rastro | P0 |
| Sabe quando chamar o humano | O agente pede ajuda por julgamento, não só por regra fixa | Ferramenta `pedir_humano(motivo, pergunta)`, usada quando: as fontes se contradizem (relato sem confirmação no Fogo Cruzado), o dado está velho ou a API caiu, o relato não deixa claro qual é a unidade, ou ele diverge da regra-guarda. Soma-se à aprovação obrigatória em alto/crítico | P0 |

O ponto mais fraco do plano anterior era a autoverificação: sem `conferir_resultado` e `pedir_humano`, o teto realista é 4.

### 7.2 Engenharia (peso 15)

Descritor da nota 5: *"Pronto para produção; escalável, auditável, generalizável a outros casos."* A nota 4 já pede *"lida com dado ruidoso"*.

| Trecho do descritor | O que construir | Prioridade |
|---|---|---|
| Lida com dado ruidoso | Tiroteio duplicado ou sem coordenada é descartado com registro. Relato com erro de digitação ou sem nome de unidade vira pergunta ao humano. Registro do Fogo Cruzado que chega atrasado dispara reavaliação. GPS de ônibus vazio cai para o GTFS | P0 |
| Não quebra fora do ensaio (abaixo disso é nota 1 ou 2) | Timeout e nova tentativa em toda API externa; cache com aviso na tela; limite de iterações do loop; se o agente falhar, a unidade cai para "revisão manual" com o nível da regra | P0 |
| Auditável | Log só de acréscimo (nunca edita); exportação `GET /decisoes.csv`; cada decisão registra quem aprovou, quando, a versão da regra e o modelo | P0 |
| Escalável | O agente não roda para todas as unidades: a regra, que é barata, roda para todas, e o agente só entra onde a regra dá ≥ médio ou existe relato. Execuções em paralelo por unidade. Mesmo gatilho não gera decisão duplicada (idempotência). Custo e latência por execução gravados no log | P1 |
| Generalizável | Limites da regra em `regra.yaml` e cadastro de unidades separado do código: trocar o CSV de Clínicas por escolas da SME sem mexer no agente. Dizer isso no README e no pitch | P1 (basta o desenho) |
| Reprodutível (exigência da nota 3) | Um comando reconstrói os dados e roda o replay; testes da regra e o backtest rodam com `pytest` | P0 |
| Pronto para produção | Segredos em variáveis de ambiente, `/saude`, e uma seção "o que falta para produção" no README (WhatsApp real, integração com a agenda da unidade, LGPD) | P1 |

Para a banca, vale mais **demonstrar** um caso sujo do que listar: na demo, digitar um relato ambíguo e mostrar o agente perguntando qual é a unidade.

---

**Maiores riscos de desclassificação para nós:** (1) mostrar o replay sem rótulo de replay; (2) o deploy não funcionar para um terceiro; (3) inscrever na trilha Prefeitura sem os CSVs de previsão.
