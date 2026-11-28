# Regras de desenvolvimento

Valem para toda pessoa e todo agente que escreve neste repositório. Decisões de produto, escopo, contrato da API e cronograma estão em [PLANO.md](PLANO.md); este arquivo diz **como** construir. Regras oficiais do evento: https://github.com/jucmaluco/builders-day-rio.

Entrega: **28/11/2026, 17h30**. Código congelado às **17h00**.

## 1. Portões do hackathon

Cada item abaixo desclassifica se for quebrado. Trate como teste que precisa passar a cada commit.

| Regra do evento | Como se cumpre no código |
|---|---|
| Código inédito, feito hoje | Todo arquivo nasce neste repo. Bibliotecas públicas entram pelo gerenciador de pacotes |
| README lista o que veio pronto | Ao adicionar biblioteca, API externa ou conjunto de dados, acrescente uma linha na seção "O que veio pronto" do `README.md` no mesmo commit |
| Resultado fixo nunca é apresentado como ao vivo | Todo dado que a API devolve carrega o campo `origem`: `ao_vivo`, `cache`, `historico`, `sintetico` ou `simulado`. A tela exibe esse rótulo. Toda resposta do agente vem de uma execução real, gravada com data e hora |
| Deploy testável por terceiro | A `main` está sempre publicável. Depois de cada push, confira `/saude` no Railway |
| Dados de terceiros só por via oficial | Fogo Cruzado pela API com a conta do time; CNES e demais por dados abertos. O download fica num script em `scripts/`, com a fonte no cabeçalho. O gabarito é digitado à mão, com a fonte citada |
| Repositório público | Segredos vivem só em variáveis de ambiente. Ao criar uma variável, acrescente o nome (sem valor) em `.env.example` |
| Trilha Aberta: dados públicos, sintéticos ou próprios | Pacientes, agenda e contatos são gerados por script e identificados como "Paciente 12". Envio real de aviso só para quem informou o próprio contato na tela |

## 2. Regras do produto

- O vocabulário é o da Secretaria: **unidade**, **equipe**, **nível** (baixo, médio, alto, crítico). Textos, nomes de campos e avisos falam de unidade e de equipe.
- A tela mostra a situação de cada unidade em lista ou cartão. Tiroteios aparecem como evidência dentro de uma decisão.
- Fechar, adiar a abertura e reabrir uma unidade que estava em alto ou crítico são decisões do gerente. O agente propõe.
- A regra-guarda é **proposta do time para a SMS calibrar**; escreva assim em telas, README e comentários.

## 3. Fluxo agêntico

O critério vale 20 pontos e pede: tarefa de ponta a ponta, cada decisão rastreável, saber chamar o humano.

- **O modelo escolhe os passos; o código segura os freios.** O loop entrega as ferramentas e o objetivo. A ordem das chamadas é do agente.
- **Freios vivem no backend, dentro das ferramentas:**
  - nível alto ou crítico, e reabertura a partir deles, ficam `pendente_aprovacao`;
  - divergência da regra-guarda sem justificativa devolve erro ao agente;
  - `oferecer_remarcacao` só é aceita com decisão vigente de nível médio para cima, para atendimento que o nível afeta, com horários vistos em `horarios_livres` na mesma execução, e uma oferta aberta por atendimento;
  - a resposta do paciente chega ao agente como valor de lista fechada (horário oferecido, outra clínica, não consigo), nunca como texto livre;
  - a execução só encerra depois de `conferir_resultado` sem falhas;
  - o loop tem teto de iterações; ao estourar, a unidade vai para revisão manual com o nível da regra.
- **Todo passo é gravado** em `passos_agente` antes de a resposta voltar ao modelo: ferramenta, entrada, saída resumida, duração, `origem`.
- **Toda decisão guarda de onde veio:** ids dos tiroteios e relatos usados, `regra_id`, versão da regra, modelo, versão do prompt, quem aprovou e quando.
- **Erro de ferramenta é mensagem para o agente:** devolva `is_error` com um texto que diga o que corrigir.
- **Prompts são arquivos** em `backend/app/agente/prompts/`, versionados no git. Datas e dados variáveis entram pela mensagem do usuário, depois do prompt fixo.
- **Modelo dos agentes:** a fase A, que pensa o nível de risco, roda na API da Anthropic (`ANTHROPIC_API_KEY`, `claude-opus-5-5`). A fase B e o comentário do placar rodam em modelos de empresas chinesas pelo OpenRouter (`OPENROUTER_API_KEY`). A escolha por tarefa, as reservas e a troca de provedor em caso de falha ficam em `backend/app/agente/modelo.py` e podem ser trocadas por variável de ambiente. `tool_choice` em `auto`, motivo de parada lido antes do conteúdo, e os resultados das ferramentas de uma mesma rodada voltam todos antes da próxima chamada ao modelo.
- **Roteamento:** rotas e tempos de viagem vêm da API do **Google Maps** (`GOOGLE_MAPS_API_KEY`), pelo módulo `clientes/maps`.

## 4. Backend

**Estrutura**

```
backend/app/
  api/          rotas FastAPI e modelos Pydantic de entrada e saída
  agente/       loop, prompts, fases A e B
  ferramentas/  uma função por ferramenta do agente
  regra/        regra-guarda pura + regra.yaml
  clients/      um módulo por serviço externo (fogo_cruzado, maps, resend, twilio, openrouter)
  db/           esquema e acesso ao SQLite
  clock.py      a única fonte de "agora"
backend/tests/
scripts/        preparação de dados
data/           arquivos fixos gerados pelos scripts
frontend/
docs/
```

**Práticas**

- **Hora:** leia sempre de `clock.agora()`. Grave em UTC; converta para `America/Sao_Paulo` na saída.
- **Regra-guarda:** função pura, com limites em `regra.yaml`. Toda mudança de limite vem com teste.
- **Serviços externos:** só pelos módulos de `clients/`. Cada chamada tem tempo limite, nova tentativa, cache e uma resposta de reserva marcada com `origem: cache`.
- **Dado ruidoso:** registro duplicado, sem coordenada ou com hora inválida é descartado com uma linha de log e a execução segue. Relato ambíguo vira `pedir_humano`.
- **Contrato da API:** a seção 2.5 do PLANO é a referência. Mudou uma rota ou um campo, atualize o PLANO no mesmo commit e avise quem faz o front.
- **Idempotência:** o mesmo gatilho gera uma única execução e uma única decisão por unidade.
- **Registro:** tabelas de decisões e passos só recebem acréscimos. Correção é uma linha nova que referencia a anterior.
- **Custo:** os limites de execuções por hora e por IP ficam no backend e valem para toda rota que chama o modelo ou envia aviso.
- **Nomes:** termos do domínio em português, sem acento, iguais aos do PLANO (`unidade`, `relato`, `decisao`, `aviso`, `nivel`).
- **Testes:** `pytest`. A regra e cada ferramenta têm teste. O loop do agente é testado com um cliente falso do modelo; chamadas reais ficam para o teste manual no deploy.

## 5. Rotina de trabalho

- Desenvolva em Docker: `docker compose up --build` sobe, `docker compose run --rm api pytest` testa.
- Siga a ordem do PLANO: protótipo, P0, P1, P2. Algo fora do bloco atual só entra depois de combinar com o time.
- Todo trabalho sobe numa branch (`<frente>/<assunto>`) e depois é integrado à `main` com merge; o passo a passo está no `AGENTS.md`. Commits pequenos, mensagem em português dizendo o que mudou. Antes de integrar: `main` trazida para a branch, conflitos resolvidos ali e testes passando.
- Cada pessoa trabalha na sua pasta (`backend/`, `frontend/`, `scripts/`, `docs/`).
- Ao concluir um item, marque-o nos checklists do PLANO.

## 6. Pronto significa

Uma tarefa está pronta quando: os testes passam no Docker, a rota funciona no deploy do Railway, o rastro da execução aparece no registro, e o README e o `.env.example` refletem o que mudou.
