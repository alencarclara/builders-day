# Plano da plataforma (Clara)

Frente: backend sem o agente. Pastas: `backend/app/api/`, `clients/`, `db/`, `clock.py`, `Dockerfile`, `docker-compose.yml`.
Divisão do time: PLANO, seção 3. Regras: REGRAS.md. Rotas: PLANO 2.5. Ciclo do agente e camadas de regra: ORQUESTRACAO.md (branch `docs/orquestracao`).

## O que já existe (atualizado às 12h25)

- `backend/app/contratos.py`: a costura. O protocolo **`Plataforma`** tem hoje 25 métodos: fase A (unidades, tiroteios, relatos, decisões, execuções, passos, `localizar`), fase B (`obter_decisao`, `tem_pendencia_grave`, agenda, `remarcar`, `rota`, avisos, `agendar_reavaliacao`) e pausa e retomada (pendências, conversa).
- `backend/tests/fakes.py`: `PlataformaMemoria`, a versão em memória. **É a referência de comportamento** para a versão com SQLite.
- Agente (Milena): `loop.executar(gatilho, p)`, `loop.executar_fase_b(decisao_id, p)` e `loop.retomar(pendencia_id, resposta, p)`. A docstring de `Plataforma` diz quando a plataforma chama cada um.
- Esqueleto da plataforma (Clara, na `main`): `Dockerfile`, `docker-compose.yml`, `main.py`, `/saude`, `clock.py`.

## Banco: `PlataformaSQLite` (`backend/app/db/`)

- Uma classe que cumpre o protocolo `Plataforma`, com `sqlite3` da biblioteca padrão.
- **Decisões só recebem acréscimos.** Aprovar, mudar, descartar e substituir viram linhas em `decisoes_eventos`; o status atual é o do último evento. O id da decisão não muda, e é ele que vai para `executar_fase_b`.
- **Teste de contrato:** os mesmos testes rodam contra `PlataformaMemoria` e `PlataformaSQLite`. Mais um teste roda o agente de verdade (com modelo falso) sobre o SQLite.
- `localizar` e `rota` devolvem `None` até existir `clients/maps.py`. O contrato já prevê isso: o agente usa linha reta.

## Fogo Cruzado (`backend/app/clients/fogo_cruzado.py`)

Da documentação da API v2 (api.fogocruzado.org.br/docs):
- Base `https://api-service.fogocruzado.org.br/api/v2`. Login em `POST /auth/login` com `email` e `password`; token JWT em `data.accessToken`, válido por `expiresIn` segundos; `POST /auth/refresh` renova.
- `GET /occurrences` filtra por estado (`idState`, que vem de `GET /states`), cidade e datas (`initialdate`, `finaldate`), com páginas (`page`, `take`). **Não filtra por raio:** a plataforma baixa as ocorrências do estado na janela, grava no cache e filtra a distância no banco.
- Latitude e longitude chegam como texto; vítimas são uma lista (`victims`), sem contagem pronta; ação policial em `policeAction`.
- **Conferir na primeira chamada real:** o fuso de `date` (a documentação diz Brasília, mas o exemplo vem com `Z`) e o tamanho máximo de `take`.

## Combinar com a Milena (pontos abertos)

1. **`execucao_id` antes de o agente rodar.** `executar` cria a execução e só devolve o id no fim. A rota `POST /relatos` precisa devolver o id na hora para o front abrir o SSE. Proposta: `executar` aceita um `execucao_id` já criado pela rota, e a rota roda o agente numa thread de fundo.
2. **Idempotência:** o mesmo gatilho não gera duas execuções. Proposta: a rota cuida disso antes de chamar o agente.
3. **Trava de envio:** `salvar_aviso` grava na caixa de saída; o envio real (e-mail, SMS) é da plataforma, que confere o status da decisão antes de mandar.
4. **Clínicas para o paciente (ORQUESTRACAO, M2):** quem descarta as clínicas em alto ou crítico e as com tiroteio perto do destino, a ferramenta ou a plataforma?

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
- [x] `backend/requirements-plataforma.txt` (fastapi, uvicorn) e `backend/requirements.txt` incluindo os dois; linhas novas em "O que veio pronto"
- [x] `backend/app/main.py` com FastAPI, servindo `frontend/` como estático
- [x] `GET /saude`: versão e status de cada serviço (`ao_vivo`, `cache`, `sem_chave`)
- [x] `clock.py`: `agora()` em UTC, modo real e modo simulado
- [x] `Dockerfile` (Python 3.12 slim, `uvicorn` na `PORT`, diretório de trabalho `backend/` por causa do `pytest.ini`) e `docker-compose.yml` com recarga e `./data` montado
- [x] `.env.example`: acrescentar `PORT` e `DATABASE_PATH`
- [x] `docker compose run --rm api pytest` passando, incluindo os testes da Milena
- [x] Push e aviso ao Marcell

### Até 13h00: protótipo
- [x] `db/`: esquema e `PlataformaSQLite`, uma conexão compartilhada com trava
- [x] Teste de contrato contra `PlataformaMemoria`, e o agente (fases A e B, pausa e retomada) rodando sobre o SQLite
- [ ] Carga de `data/` na subida (arquivos de exemplo até os dados reais chegarem)
- [x] `clients/fogo_cruzado.py`: login com `FOGO_CRUZADO_EMAIL` e `FOGO_CRUZADO_PASSWORD`, renovação do token, tempo limite, nova tentativa, cache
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
- [ ] `clients/avisos.py`: caixa de saída com a trava de envio e a reserva "não enviado"
- [ ] Testes dos clientes com respostas falsas (fora do ar, tempo limite, dado sujo)

### Até 16h30: P1
- [ ] E-mail pelo Resend
- [ ] `clients/maps.py`: geocodificação (`localizar`) e rota em transporte público, com limite por execução e reserva em linha reta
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
