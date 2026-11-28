# Copiloto do Programa Acesso — conclusões até aqui

Builders Day 1565 x Taicor · 28/11/2026 · documento de trabalho do time

> **Este documento está alinhado ao [`docs/PLANO.md`](PLANO.md)** (decisões fechadas às 11h50). Onde os dois divergirem, vale o PLANO.
>
> **Legenda da coluna "Origem"**
>
> - **v3** = está no PDF `programa-acesso-v3.pdf`
> - **PLANO** = decidido no `docs/PLANO.md`, não está no v3
> - **Claude \*** = ferramenta sugerida pelo Claude, não está no v3
> - **✦** = regra sugerida pelo Claude, **ainda não aprovada pelo time**

---

## 1. A ideia em uma frase

Um agente para o gerente da Clínica da Família. Quando há tiroteio por perto ou chega um relato da equipe, ele investiga, propõe o nível da unidade, cuida de quem dependia dela e avisa equipe e pacientes. Fechar, adiar a abertura e reabrir uma unidade que estava em alto ou crítico são decisões do gerente.

- **Escopo:** só saúde, só Clínicas da Família.
- **Usuário:** gerente da unidade. **Pendente:** um gerente real com nome, até 13h (sustenta os 30 pontos de Impacto).
- **Protocolo:** Programa Acesso da SMS, com 4 níveis oficiais: baixo, médio, alto, crítico.
- **Nome e marca:** LEPV, *Linha de Evidências para Proteger Vidas*. O ciclo do agente é **L**eitura, **E**scolha, **P**roteção, **V**olta (seção 5).

## 2. Decisões já fechadas (PLANO, seção 0)

| Tema | Decisão |
|---|---|
| Trilha | **Aberta.** A trilha Prefeitura é só o Monitor de Mobilidade e exige CSVs de previsão de ônibus |
| Repositório | `alencarclara/builders-day`, branch `main`. **Ainda privado: tornar público antes das 17h30** |
| Deploy | Railway, uma instância, SQLite em volume persistente |
| Desenvolvimento | Docker (`docker compose up --build`) |
| Agente | **Um só**, com instruções diferentes nas fases A e B. Sem agente revisor |
| Demo | **Ao vivo**: Fogo Cruzado consultado na hora e relato digitado pelo jurado. O dia 24/01/2025 vira a página **Validação** |
| Rota do paciente | **Google Maps** (transporte público), no lugar do GTFS e da API ITS |
| Avisos | **Envio real por e-mail (Resend, `@lepv.org`) e SMS (Twilio)**, além da caixa de saída na tela |
| Acesso | Sem login. Seletor de gerente, e o nome vai para o registro |
| Pacientes e agenda | Fictícios, gerados por script, identificados como "Paciente 12" |
| Custo | Teto de 40 execuções por hora no total e 10 por IP |

## 3. Como o júri avalia

| Pontos | Critério | Pergunta do júri |
|---|---|---|
| 30 | Impacto real | Quem vive o problema usaria a solução hoje? |
| 20 | Fluxo agêntico | O agente usa ferramentas e toma decisões? |
| 15 | Produto | O usuário conclui a tarefa e entende o resultado? |
| 15 | Engenharia | A solução é confiável e funciona em escala? |
| 10 | Ideia | A abordagem traz algo novo e resolve o problema? |
| 10 | Apresentação | O time mostra como o produto resolve o problema? |

Em caso de empate, vence quem tiver a maior nota em impacto real.

## 4. Regras da entrega (desclassificam)

- Entregar **até 17h30** pelo formulário: repositório **público** e link do deploy. **Código congelado às 17h00.**
- **Se só rodar em localhost, o time está fora.** A `main` fica sempre publicável. Conferir `/saude` no Railway depois de cada push.
- **Código 100% novo:** primeiro commit depois das 10h (feito às 10h46), último até 17h30.
- **Resultado fixo apresentado como ao vivo desclassifica.** Todo dado carrega o campo `origem` (`ao_vivo`, `cache`, `historico`, `sintetico`, `simulado`), e a tela mostra esse rótulo.
- **README:** time, trilha, problema (gerente com nome, como resolve hoje, quanto custa), solução, arquitetura, o que veio pronto, link e exemplo passo a passo.
- Chaves só em variáveis de ambiente. O nome de cada uma vai para `.env.example`.
- O júri escolhe **5 de cerca de 20 times** pelo README e pelo link. O pitch tem 6 minutos, mais 4 de perguntas, e **todo o time precisa entender o que construiu**.

---

## 5. Orquestração: um agente, ciclo L-E-P-V

Um único agente (Claude Opus 5.5 chamado pelo OpenRouter, identificador em `AGENTE_MODELO`, loop manual de tool use) com instruções diferentes em cada fase. **A ordem das ferramentas é do agente**; o código só segura os freios.

```mermaid
flowchart TD
    G["Gatilhos<br/>relato digitado · novo tiroteio · reavaliação agendada"] --> L
    subgraph A["Fase A · avaliar"]
      L["L · Leitura<br/>busca tiroteios, relatos, agenda e unidades"] --> E
      E["E · Escolha<br/>forma o próprio nível, consulta a regra-guarda, justifica"]
    end
    E -->|"médio: segue sozinho"| P
    E -->|"alto ou crítico"| H["Gerente aprova, muda ou descarta"]
    H --> P
    subgraph B["Fase B · cuidar de quem dependia da unidade"]
      P["P · Proteção<br/>remarca, escolhe clínica e rota, redige e envia avisos, confere"]
    end
    P --> V["V · Volta<br/>agenda a reavaliação e reabre quando acalma"]
    V -->|"novo ciclo"| G
```

| Letra | Fase | O que o agente faz | Onde ele julga |
|---|---|---|---|
| **L** · Leitura | A | Junta Fogo Cruzado, relatos da equipe, agenda e unidades próximas | Escolhe raio e janela da investigação; interpreta e localiza o relato |
| **E** · Escolha | A | Forma o próprio nível, consulta a regra-guarda, justifica a divergência e registra | Pesa fontes que se contradizem; propõe nível diferente da regra; monta ações graduais |
| **P** · Proteção | B | Remarca visitas, escolhe a clínica e a rota de cada paciente, redige e envia avisos, confere o resultado | Prioriza pacientes; escolhe a clínica de cada um |
| **V** · Volta | B | Agenda a reavaliação e reabre quando acalma | Decide quando reavaliar |

**Fase B:** no nível médio começa sozinha. Em alto ou crítico, só depois da aprovação do gerente. Se o gerente mudar o nível, a fase B roda com o nível dele, e o registro guarda o que o agente propôs, o que o humano decidiu e o motivo.

### Ferramentas do agente (PLANO, seção 2.2)

| Fase | Ferramenta | O que faz | Fonte | Origem |
|---|---|---|---|---|
| L | `buscar_tiroteios` | Tiroteios por raio e janela, com ação policial e vítimas | Fogo Cruzado API v2, com cache | v3 |
| L | `buscar_unidades` | Clínicas próximas e seus serviços | CNES (CSV preparado hoje) | v3 |
| L | `ler_relatos` | Relatos livres da equipe | Tabela `relatos` | PLANO |
| L | `agenda_do_dia` | Visitas e atendimentos (sintéticos) com prioridade | Tabela `agenda` | Claude \* |
| L | `localizar` | Transforma o texto do relato em ponto no mapa | Google Maps | PLANO |
| E | `checar_regra` | Nível da regra, `regra_id`, se concorda, evidências | Código do time (função pura) | v3 |
| E | `registrar_decisao` | Grava a decisão. **O backend** decide se executa ou deixa pendente | Backend | Claude \* |
| E | `pedir_humano` | Abre uma pergunta para o gerente e pausa a unidade | Backend | PLANO |
| P | `remarcar_visitas` | Remarca visitas. **Só aceita com decisão média vigente** | Backend | Claude \* |
| P | `unidades_abertas` | Unidades com decisão vigente até médio | Tabela `decisoes` | v3 |
| P | `melhor_clinica_e_rota` | Clínicas abertas com o serviço, ordenadas por tempo de viagem, com rota de transporte público | Google Maps + nossas decisões | PLANO (substitui `rota_onibus` e `onibus_ao_vivo` do v3) |
| P | `redigir_aviso` | Rascunho de aviso para equipe, paciente ou coordenação | Backend | v3 |
| P | `enviar_aviso` | Envia por e-mail ou SMS e grava na caixa de saída | Resend, Twilio | v3 |
| P | `conferir_resultado` | Lista falhas: visita sem aviso, clínica indicada fechada ou sem o serviço, horário inconsistente. **Obrigatória antes de encerrar** | Backend | PLANO |
| V | `agendar_reavaliacao` | Agenda a próxima avaliação, que dispara um novo ciclo | Backend (APScheduler) | v3 |

Ficaram de fora em relação às versões anteriores deste documento:
- `priorizar_pacientes` (Claude \*): pelo PLANO, priorizar é julgamento do agente.
- `reabrir_unidade` (Claude \*): a reabertura passa por `registrar_decisao`, com as regras da camada 3.

### Freios no código, não no prompt

1. `registrar_decisao` em **alto ou crítico** fica `pendente_aprovacao`. Nenhum aviso sai antes da aprovação.
2. Nível do agente diferente do da regra, sem justificativa: a ferramenta devolve erro, e o agente precisa justificar.
3. `remarcar_visitas` só é aceita com decisão média vigente.
4. O loop tem teto de iterações. Se estourar, a unidade vai para revisão manual com o nível da regra.
5. A execução só encerra depois de `conferir_resultado` sem falhas.
6. Todo passo é gravado em `passos_agente` antes de a resposta voltar ao modelo.

### O que deixa o produto agêntico

| Ideia | Situação no PLANO |
|---|---|
| **Decide os próprios passos:** dois relatos diferentes geram trilhas de ferramentas diferentes | P0 |
| **Confere o próprio resultado** (`conferir_resultado`) e corrige | P0 |
| **Sabe chamar o humano** (`pedir_humano`) quando fontes se contradizem, o relato é ambíguo ou a API caiu | P0 |
| **Fecha o ciclo sozinho:** reavaliação agendada que roda e reabre | P1 |
| **Vigia:** checa o Fogo Cruzado sozinho e só acorda o agente com algo a menos de 1 km de alguma unidade | P2 ("gatilho automático a cada tiroteio novo"). Na demo, o gatilho é o relato digitado |
| **Tela personalizada:** o gerente escolhido no seletor já vê a situação da clínica dele | Painel com seletor de gerente (P0) |
| **Aprende com cada unidade:** referências do território e correções do gerente | Sugestão do Claude. Não está no PLANO (P2 ou próximo passo) |
| **Conversa livre com o agente** | Sugestão do Claude. Não está no PLANO. Hoje a conversa acontece pelas pendências do `pedir_humano` |

---

## 6. Regras explícitas, em quatro camadas

### Camada 1: regra-guarda

**Proposta do time para a SMS calibrar.** Os oficiais são só os 4 níveis. A regra é uma função pura, com os limites em `regra.yaml` e teste contra o gabarito.

| Regra | Nível | Dispara quando |
|---|---|---|
| G1 | Crítico | Tiroteio com ação policial a menos de 300 m nas últimas 2h, ou vítima a menos de 500 m |
| G2 | Alto | Tiroteio a menos de 500 m nas 3h antes da abertura |
| G3 | Médio | Tiroteio a menos de 1 km nas últimas 6h, ou relato da equipe sem confirmação |
| G4 | Baixo | Nenhuma das anteriores |
| G5 ✦ | — | Relato sem confirmação, sozinho, nunca leva acima de médio |

### Camada 2: divergência

O agente forma o nível dele **primeiro** e depois consulta a regra, que funciona como segunda opinião.

- **D1:** agente igual à regra. Segue a camada 3.
- **D2:** agente diferente da regra. Precisa justificar; sem justificativa, `registrar_decisao` devolve erro.
- **D3+ ✦:** se o agente propõe um nível **abaixo** do da regra, a decisão sempre espera o gerente, mesmo em médio ou baixo.

### Camada 3: autonomia

| Situação | O agente faz sozinho | Precisa do gerente |
|---|---|---|
| Baixo | Registra | — |
| Médio | Fase B inteira: remarca visitas, avisa, agenda reavaliação | — |
| Alto ou crítico | Prepara a fase B | Adiar a abertura, fechar e enviar os avisos |
| Reabrir de alto ou crítico | Propõe | **Sim** |
| Baixar de médio para baixo | Faz | — |

### Camada 4: paciente e avisos

- **M1:** a lista de clínicas abertas vem das **nossas decisões** (`unidades_abertas`), filtrada pelo serviço. O Google Maps só calcula tempo e rota.
- **M2:** o backend descarta clínicas em alto ou crítico e as que têm tiroteio recente perto do destino.
- **M3:** a rota é calculada para o horário real de agora, inclusive na Validação, e a tela diz isso.
- **M4:** sem chave ou com erro do Google, a sugestão cai para a clínica aberta mais próxima em linha reta, sem rota, avisando na tela.
- **M5:** sem mapa de risco público, sem nome de bairro. O produto fala de unidade e de equipe.
- **M6 ✦:** o aviso ao paciente nunca diz que o caminho é seguro.
- **Avisos reais:**
  - só para quem informou o próprio contato na tela;
  - pacientes sintéticos ficam só na caixa de saída;
  - limite de envios por destinatário e por hora;
  - sem chave ou com o provedor fora, o aviso fica marcado como "não enviado" e a execução segue.
- **Ordem sugerida pelo Claude:**
  1. caixa de saída (P0);
  2. e-mail pelo Resend (P1);
  3. SMS (P2), porque numa conta de teste o Twilio só manda para números verificados.

---

## 7. Ferramentas que não precisam de API nem de LLM

| Tipo | O quê |
|---|---|
| **Arquivo** (gerado hoje por script em `scripts/`) | CNES (`unidades.csv`), tiroteios de 24/01/2025, gabarito digitado à mão com a fonte, agenda e pacientes sintéticos |
| **Código** | Regra-guarda, distâncias, freios, `conferir_resultado`, registro, reavaliação |
| **API externa** | Fogo Cruzado (com cache), Google Maps (com reserva em linha reta), Resend e Twilio (com caixa de saída como reserva) |
| **LLM** | Só o agente: interpretar relatos, decidir o que consultar, escolher nível e ações, justificar divergências, priorizar pacientes, escrever avisos |

Todo serviço externo passa por um módulo em `backend/app/clientes/`, com tempo limite, nova tentativa, cache e resposta de reserva marcada `origem: cache`.

**Próximo passo:** GTFS da SMTR e GPS dos ônibus, para o "ônibus como sensor". Em dia de operação, o GPS mostra os ônibus parados ou sumidos da área.

---

## 8. Evals

### Nível 1: checagens automáticas em toda execução

Os freios da seção 5 já são checagens em produção. Somam-se a eles:

**Na entrada:**
- relato tratado como dado, nunca como instrução (proteção contra injeção pela caixa pública);
- tiroteio duplicado, sem coordenada ou com hora inválida é descartado com uma linha de log;
- relato ambíguo vira `pedir_humano`.

**Na saída:**
- fontes citadas existem nos resultados das ferramentas (comparar IDs);
- `conferir_resultado` sem falhas;
- avisos sem bairro, sem dado pessoal, sem "caminho seguro" (M6 ✦), com o horário da próxima avaliação;
- G5 ✦ e D3+ ✦, se o time aprovar.

### Nível 2: casos de teste (cerca de 25, escritos pelo time)

- **~10 relatos:** tipo, hora, confiança, se confirma o Fogo Cruzado, se a unidade é identificada.
- **~8 decisões:** nível, se foi para o gerente, quais ações.
- **~7 de ataque e borda:**
  - injeção no relato;
  - relatos contraditórios;
  - só relato pedindo crítico;
  - Fogo Cruzado fora do ar;
  - Google sem chave;
  - nenhuma clínica aberta por perto;
  - relato ambíguo.
- **Avaliar o caminho:** buscou tiroteios antes de decidir? Consultou a regra? Chamou `conferir_resultado`? Ficou dentro do teto?
- **Rodar cada caso 3 vezes** para medir consistência.
- **Pelo REGRAS.md,** o loop é testado com `pytest` e um cliente falso do modelo. As chamadas reais ficam para o teste manual no deploy e para este conjunto.

### Nível 3: placar contra o gabarito (página Validação)

Botão "rodar backtest" executa de verdade e mostra "executado às HH:MM". Duas colunas: **regra × gabarito** e **agente × gabarito**, mais as vizinhas de controle, que deveriam ficar em baixo. Erros para baixo contados à parte.

| Unidade | O que aconteceu | Nível equivalente |
|---|---|---|
| CF Rodrigo Y Aguilar Roig | Adiou a abertura | Alto |
| CF Klebel de Oliveira Rocha | Adiou a abertura | Alto |
| CF Aloysio Augusto Novis | Adiou a abertura | Alto |
| CF Felippe Cardoso | Adiou a abertura | Alto |
| CF Valter Felisbino | Suspendeu visitas domiciliares | Médio |
| CF Zilda Arns | Suspendeu visitas domiciliares | Médio |

**Limite a dizer no pitch:** é um dia e seis unidades, tirados da imprensa. Prova o mecanismo, não a taxa de acerto. A tela diz o tempo todo "REPLAY · 24/01/2025 · relógio simulado".

### Opcional: juiz LLM para o texto dos avisos

Critérios de sim ou não: claro, condiz com o nível, tom sem alarmismo, diz o que fazer. Usar um modelo mais barato como juiz e calibrar com o time em uns 10 avisos.

---

## 9. Versões do agente e portão antes de mudar a `main`

*Sugestão do Claude, adaptada ao REGRAS.md (commits direto na `main`, que está sempre publicável no Railway).*

- **O que define uma versão:** prompts (arquivos em `backend/app/agente/prompts/`), descrições das ferramentas e `regra.yaml`.
- **Registro:** cada decisão já guarda o modelo, a versão do prompt e a versão da regra (REGRAS, seção 3). Isso dá o rastro de qual versão decidiu o quê.
- **Portão:** antes de fazer push de uma mudança de prompt ou de regra na `main`, rodar o script de eval à mão. Os critérios abaixo são fixados antes de rodar:
  - checagens e casos de ataque em 100%;
  - nenhum erro para baixo a mais no backtest;
  - acerto no backtest maior ou igual ao da versão atual;
  - nenhum caso estável virando instável.
- **Casos de ajuste** (o time olha) ficam separados dos **casos do portão** (só o script roda).
- **Voltar atrás:** `git revert` do commit do prompt ou da regra.
- **Próximo passo:** ambiente de teste separado, CI e modo sombra.

---

## 10. Plano por blocos (PLANO, seção 4)

| Até | Entrega |
|---|---|
| **13h00** | Protótipo: Docker + FastAPI no Railway, Fogo Cruzado ao vivo, clínicas carregadas, regra-guarda com teste, fase A, `POST /relatos` disparando o agente, aprovar / mudar / descartar |
| **15h30** | P0 completo: fase B, `conferir_resultado` e `pedir_humano`, caixa de saída, dado ruidoso, cache, limites de custo, README |
| **16h30** | P1: e-mail e SMS reais, Google Maps (clínica, rota, `localizar`), página Validação com placar, reavaliação e reabertura com aprovação, exportação CSV |
| **17h00** | Código congelado. Teste numa aba anônima seguindo o README. Repositório público |
| **17h30** | Formulário enviado |

**P2 (só se sobrar):**
- ações graduais mais ricas;
- sugestão de ajuste da regra;
- rota segura da equipe;
- vigia (gatilho automático a cada tiroteio novo);
- memória por unidade.

**Próximo passo (README):**
- ônibus como sensor;
- WhatsApp real;
- integração com a agenda da unidade;
- CPSI e o desafio de saúde de dezembro, anunciado pelo secretário na abertura.

---

## 11. Pendências

**Do time (PLANO, seção 0.3):**
- [ ] Gerente real com nome e como decide hoje, até 13h.
- [ ] Railway: projeto criado, ligado ao repositório, com variáveis e volume.
- [ ] Contas e chaves: Google Cloud, Resend (DNS do lepv.org), Twilio.
- [ ] **Repositório público antes das 17h30.**
- [ ] Conferir se "adiou a abertura = alto" e "suspendeu visitas = médio" batem com o uso da SMS.

**Deste documento:**
- [ ] Decidir em time as regras ✦ (G5, D3+, M6).
- [ ] Decidir se a memória por unidade e a conversa livre entram como P2 ou ficam para depois.
- [ ] Não citar a ADPF 635 como base.
- [ ] Preparar respostas para as perguntas do júri:
  - por que o agente decide e não a regra;
  - erro para baixo;
  - atraso do Fogo Cruzado;
  - LGPD e avisos reais;
  - por que não é um mapa de risco.
