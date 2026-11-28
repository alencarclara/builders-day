# Plano da plataforma (Clara)

Frente: backend sem o agente. Pastas: `backend/app/api/`, `clientes/`, `db/`, `relogio.py`, `Dockerfile`, `docker-compose.yml`.
Divisão do time: PLANO, seção 3. Regras: REGRAS.md. Rotas: PLANO 2.5. Ciclo do agente e camadas de regra: ORQUESTRACAO.md (branch `docs/orquestracao`).

## O que já existe (Milena, até 12h04)

- `backend/app/contratos.py`: a costura. Define `Unidade`, `Tiroteio`, `Relato`, `Gatilho`, `DecisaoVigente`, os status e o protocolo **`Plataforma`**, que é o que esta frente implementa.
- `backend/tests/fakes.py`: `PlataformaMemoria`, uma versão em memória da `Plataforma`. **É a referência de comportamento** para a versão com SQLite.
- Agente da fase A (`agente/loop.py`): `executar(gatilho, plataforma)` e `retomar(pendencia_id, resposta, plataforma)`. Modelo pelo OpenRouter (`agente/modelo.py`), com a Anthropic de reserva.
- Ferramentas com os freios. O descarte de tiroteio duplicado, sem coordenada ou no futuro já acontece em `buscar_tiroteios` da ferramenta.
- `.env.example`, `.dockerignore`, `backend/pytest.ini`, `backend/requirements-agente.txt`, README com "O que veio pronto".

**Ainda não existe:** `Dockerfile`, `docker-compose.yml`, `main.py`, `/saude`, `relogio.py`, `db/`, `clientes/`, `api/`.

## O núcleo do trabalho: `PlataformaSQLite`

Uma classe em `backend/app/db/` que cumpre o protocolo `Plataforma`, método a método:

| Método | O que guarda ou lê |
|---|---|
| `agora()` | Delega para `relogio.agora()` (real ou simulado) |
| `obter_unidade`, `buscar_unidades` | Tabela `unidades`, carregada de `data/` na subida |
| `buscar_tiroteios` | `clientes/fogo_cruzado` → tabela `tiroteios_cache`. Devolve `(lista, origem)`: `ao_vivo`, `cache` se a API caiu, `historico` na Validação |
| `ler_relatos` | Tabela `relatos` (gravada por `POST /relatos`) |
| `decisao_vigente` | Última decisão `vigente` da unidade. Pendentes não contam |
| `criar_execucao`, `finalizar_execucao` | Tabela `execucoes` |
| `salvar_passo` | Tabela `passos_agente` (só acréscimo). É o que o SSE lê |
| `salvar_decisao` | Tabela `decisoes` (só acréscimo). Campos abaixo |
| `criar_pendencia`, `obter_pendencia` | Tabela `pendencias` |
| `salvar_conversa`, `carregar_conversa` | Tabela `conversas`, com o JSON da conversa (para `retomar`) |

Campos que o agente manda em `salvar_decisao` (de `ferramentas/__init__.py` e `agente/loop.py`): `execucao_id`, `unidade_id`, `nivel_agente`, `nivel_regra`, `regra_id`, `regra_versao`, `diverge_da_regra`, `divergencia_da_regra`, `acoes`, `justificativa`, `ids_tiroteios`, `ids_relatos`, `status`, `reabertura`, `nivel_anterior`, `reavaliar_em`, `origem_dados`, `criada_em`, `modelo`, `provedor`, `prompt_versao`. As rotas de aprovar, mudar e descartar acrescentam uma linha nova com `gerente`, `motivo` e `decisao_anterior_id`, sem editar a antiga.

**Teste de contrato:** rodar os testes de `fakes.py` contra as duas implementações (memória e SQLite) com `pytest.mark.parametrize`. Se as duas passam, a junção com o agente funciona.

## Combinar com a Milena (pontos abertos no contrato)

1. **`execucao_id` antes de o agente rodar.** `executar` cria a execução e só devolve o id no fim, porque roda o loop inteiro. A rota `POST /relatos` precisa devolver o id na hora para o front abrir o SSE. Proposta: `executar` aceita um `execucao_id` já criado pela rota, e a rota roda o agente numa thread de fundo.
2. **Idempotência:** o mesmo gatilho não gera duas execuções. Proposta: a rota cuida disso antes de chamar o agente.
3. **Fase B depois da aprovação:** falta uma entrada como `continuar_decisao(decisao_id, nivel, gerente, plataforma)`, chamada por `aprovar` e `mudar`.
4. **Métodos da fase B que vão entrar no protocolo:** agenda, `unidades_abertas`, remarcar visitas, avisos (rascunho e envio), agendar reavaliação. Bom fechar os nomes antes das 13h, mesmo que só sejam implementados depois.
5. **Trava de envio:** fica em `clientes/avisos.py` (plataforma), que consulta o status da decisão. A ferramenta `enviar_aviso` não consegue contornar.
6. **Clínicas para o paciente (ORQUESTRACAO, M2):** quem descarta as clínicas em alto ou crítico e as com tiroteio perto do destino, a ferramenta ou a plataforma?

## Combinar com o Marcell

| O quê | Até |
|---|---|
| `Dockerfile` e `PORT` prontos para ligar o Railway; volume montado em `/data` | 12h15 |
| Lista de variáveis do `.env.example` (nomes, sem valores) para o painel do Railway | 12h15 |
| Mock JSON de cada rota da seção 2.5 em `backend/app/api/mocks/` | 12h45 |

## Com o time

- **Quem faz os dados** (CNES, gabarito, pacientes fictícios)? Proposta: a Clara faz a parte do Fogo Cruzado em `scripts/preparar_dados.py` (cache de 24/01/2025), porque usa o mesmo cliente.
- **Quem cria as contas** Google, Resend e Twilio.

## O que as regras do evento pedem desta frente

- **O júri pergunta sobre o código.** Cada módulo daqui precisa ser explicável pela Clara: por que SQLite, como funciona a reserva, onde fica a trava.
- **Commits depois das 17h30 não valem**, nem os de agente. O código congela às 17h00.
- **Um terceiro testa sozinho, no deploy.** Toda rota responde com dado útil mesmo sem chave: `origem: cache` ou `sintetico`, nunca 500.
- **Engenharia nota 5 pede integração.** `GET /decisoes.csv` e o registro de decisões são o gancho com a Plataforma Digital AMS da Cruz Vermelha. Diga isso no README.

## Blocos

### Até 12h15: esqueleto no ar
- [ ] `backend/requirements-plataforma.txt` (fastapi, uvicorn) e `backend/requirements.txt` incluindo os dois; linhas novas em "O que veio pronto"
- [ ] `backend/app/main.py` com FastAPI, servindo `frontend/` como estático
- [ ] `GET /saude`: versão e status de cada serviço (`ao_vivo`, `cache`, `sem_chave`)
- [ ] `relogio.py`: `agora()` em UTC, modo real e modo simulado
- [ ] `Dockerfile` (Python 3.12 slim, `uvicorn` na `PORT`, diretório de trabalho `backend/` por causa do `pytest.ini`) e `docker-compose.yml` com recarga e `./data` montado
- [ ] `.env.example`: acrescentar `PORT` e `DATABASE_PATH`
- [ ] `docker compose run --rm api pytest` passando, incluindo os testes da Milena
- [ ] Push e aviso ao Marcell

### Até 13h00: protótipo
- [ ] `db/`: esquema e `PlataformaSQLite`, com uma conexão por thread
- [ ] Teste de contrato contra `PlataformaMemoria`
- [ ] Carga de `data/` na subida (arquivos de exemplo até os dados reais chegarem)
- [ ] `clientes/fogo_cruzado.py`: login com `FOGO_CRUZADO_EMAIL` e `FOGO_CRUZADO_PASSWORD`, renovação do token, tempo limite, nova tentativa, cache
- [ ] Rotas: `POST /relatos`, `GET /painel`, `GET /decisoes/{id}`, `POST /decisoes/{id}/aprovar|mudar|descartar`
- [ ] Junção com o agente e teste no deploy

### Até 14h30: rastro e pendências
- [ ] `GET /execucoes/{id}/stream` (SSE lendo `passos_agente`)
- [ ] `GET /pendencias`, `POST /pendencias/{id}/responder` chamando `retomar`
- [ ] `GET /avisos` (caixa de saída)
- [ ] Idempotência e limites de custo (40 por hora no total, 10 por IP)

### Até 15h30: P0 completo
- [ ] Reserva do Fogo Cruzado: API fora → cache com `origem: cache`; `/saude` mostra isso
- [ ] Métodos da fase B no `PlataformaSQLite` (agenda, unidades abertas, remarcar, avisos)
- [ ] `clientes/avisos.py`: caixa de saída com a trava de envio e a reserva "não enviado"
- [ ] Testes dos clientes com respostas falsas (fora do ar, tempo limite, dado sujo)

### Até 16h30: P1
- [ ] E-mail pelo Resend
- [ ] `clientes/maps.py`: geocodificação (`localizar`) e rota em transporte público, com limite por execução e reserva em linha reta
- [ ] Agendador da reavaliação (APScheduler), chamando `executar` com gatilho `reavaliacao`
- [ ] `POST /replay/iniciar` (relógio simulado) e `GET /replay/placar`
- [ ] `GET /decisoes.csv`

### 16h30–17h00: congelar
- [ ] Teste no deploy numa aba anônima, seguindo o README
- [ ] `git log -p | grep -i key` sem nada
- [ ] `.env.example` e "O que veio pronto" em dia

## Se atrasar, corta nesta ordem

1. SMS (o ORQUESTRACAO já põe como P2)
2. Google Maps (a sugestão cai para a clínica mais próxima em linha reta)
3. Exportação CSV
4. Agendador (reavaliação só manual, por `POST /avaliacao/rodar`)

O que nunca se corta: `/saude`, cache do Fogo Cruzado, rótulo `origem`, aprovação em alto ou crítico, registro dos passos.
